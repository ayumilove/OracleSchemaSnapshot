"""升级脚本组装：差异报告 → upgrade_YYYYMMDD.sql。

安全规则：
    - 默认只生成 ADD / MODIFY 语句
    - DROP 类操作默认不生成，需 include_drop=True 且输出到独立警告段落
    - 破坏性修改（缩短长度 / 类型变更 / 收紧非空）附注释风险提示
"""

from __future__ import annotations

from datetime import datetime

from dbsnapshot import __version__
from dbsnapshot.diff.models import (
    OBJECT_TYPE_ORDER,
    TYPE_LABEL,
    ChangeAction,
    DiffReport,
    ObjectChange,
)
from dbsnapshot.errors import SqlGenError
from dbsnapshot.models.schema import Column, Constraint, Index, PlsqlObject, Sequence, Table, View
from dbsnapshot.sqlgen import ddl
from dbsnapshot.sqlgen.plsql_gen import plsql_create_sql, plsql_drop_sql

_PLSQL_TYPES = {"FUNCTION", "PROCEDURE", "PACKAGE", "PACKAGE BODY", "TRIGGER"}


def _column_warnings(change: ObjectChange) -> list[str]:
    """破坏性字段修改风险提示。"""
    warnings: list[str] = []
    detail = change.detail
    if "data_type" in detail:
        warnings.append(
            f"-- !! 风险: {change.name} 类型由 {detail['data_type']['from']} "
            f"变更为 {detail['data_type']['to']}，请人工确认存量数据兼容性")
    length_change = detail.get("length")
    if length_change and (
        length_change["to"] is not None
        and length_change["from"] is not None
        and length_change["to"] < length_change["from"]
    ):
        warnings.append(
            f"-- !! 风险: {change.name} 长度由 {length_change['from']} 缩短为 "
            f"{length_change['to']}，可能导致数据截断，执行前请核查")
    nullable_change = detail.get("nullable")
    if nullable_change and nullable_change["from"] and not nullable_change["to"]:
        warnings.append(
            f"-- !! 风险: {change.name} 由可空改为非空，若存在 NULL 数据将执行失败")
    return warnings


def _new_table_extras(index_changes: list[ObjectChange],
                      constraint_changes: list[ObjectChange],
                      owner: str | None = None) -> list[str]:
    """新建表的附属索引与约束（Toad 风格：跟随 CREATE TABLE 成套输出）。

    顺序：PK/UK 先建唯一索引再 USING INDEX 挂约束 → 其余索引 → FK/CHECK。
    """
    stmts: list[str] = []
    indexes = [c.source_obj for c in index_changes if isinstance(c.source_obj, Index)]
    cons_list = [c.source_obj for c in constraint_changes if isinstance(c.source_obj, Constraint)]

    def find_backing(cons: Constraint) -> Index | None:
        if cons.type not in ("P", "U"):
            return None
        return next((i for i in indexes
                     if i.uniqueness == "UNIQUE" and i.column_names() == cons.columns
                     and not i.name.startswith("SYS_")), None)

    def q(name: str) -> str:
        return f"{owner}.{name}" if owner else name

    used_indexes: set[str] = set()
    for cons in cons_list:
        if cons.type not in ("P", "U"):
            continue
        backing = find_backing(cons)
        if backing is not None:
            used_indexes.add(backing.name)
            stmts.append(ddl.create_index_sql(backing, owner))
            body = "PRIMARY KEY" if cons.type == "P" else "UNIQUE"
            stmts.append(
                f"ALTER TABLE {q(cons.table_name)} ADD (\n"
                f"  CONSTRAINT {cons.name}\n"
                f"  {body}\n"
                f"  ({', '.join(cons.columns)})\n"
                f"  USING INDEX {q(backing.name)}\n"
                f"  ENABLE VALIDATE);")
        else:
            stmts.append(ddl.add_constraint_sql(cons, owner))

    for idx in indexes:
        if idx.name not in used_indexes:
            stmts.append(ddl.create_index_sql(idx, owner))

    for cons in cons_list:
        if cons.type in ("P", "U") or ddl.not_null_check_column(cons):
            continue  # 非空约束已在列定义中声明 NOT NULL
        stmts.append(ddl.add_constraint_sql(cons, owner))
    return stmts


def _statements_for(change: ObjectChange,
                    extras: list[str] | None = None,
                    owner: str | None = None,
                    include_tablespace: bool = False) -> tuple[list[str], list[str]]:
    """单条差异 → (安全语句列表, DROP 类危险语句列表)。extras 为新建表附属语句。"""
    safe: list[str] = []
    dangerous: list[str] = []
    otype, action = change.object_type, change.action

    if otype == "TABLE":
        if action == ChangeAction.ADD and isinstance(change.source_obj, Table):
            table = change.source_obj
            safe.append(ddl.create_table_sql(table, owner, include_tablespace))
            if table.comment:
                safe.append(ddl.comment_on_table_sql(table.name, table.comment, owner))
            for col in table.columns:
                if col.comment:
                    safe.append(ddl.comment_on_column_sql(table.name, col, owner))
            if extras:
                safe.append("")
                safe.extend(extras)
        elif action == ChangeAction.MODIFY and isinstance(change.source_obj, Table):
            safe.append(ddl.comment_on_table_sql(
                change.source_obj.name, change.source_obj.comment, owner))
        elif action == ChangeAction.DROP:
            dangerous.append(ddl.drop_table_sql(change.name, owner))

    elif otype == "COLUMN":
        table_name = change.name.split(".")[0]
        if action == ChangeAction.ADD and isinstance(change.source_obj, Column):
            safe.append(ddl.add_column_sql(table_name, change.source_obj, owner))
        elif action == ChangeAction.MODIFY and isinstance(change.source_obj, Column):
            safe.extend(_column_warnings(change))
            nullable_changed = "nullable" in change.detail
            safe.append(ddl.modify_column_sql(
                table_name, change.source_obj, nullable_changed=nullable_changed,
                owner=owner))
        elif action == ChangeAction.DROP:
            dangerous.append(ddl.drop_column_sql(table_name, change.name.split(".")[1], owner))

    elif otype == "INDEX":
        if action == ChangeAction.ADD and isinstance(change.source_obj, Index):
            safe.append(ddl.create_index_sql(change.source_obj, owner))
        elif action == ChangeAction.MODIFY and isinstance(change.source_obj, Index):
            safe.append(f"-- 索引定义变化，先删后建: {change.name}")
            dangerous.append(ddl.drop_index_sql(change.name, owner))
            safe.append(ddl.create_index_sql(change.source_obj, owner))
        elif action == ChangeAction.DROP:
            dangerous.append(ddl.drop_index_sql(change.name, owner))

    elif otype == "CONSTRAINT":
        if action == ChangeAction.ADD and isinstance(change.source_obj, Constraint):
            notnull_col = ddl.not_null_check_column(change.source_obj)
            if notnull_col:
                # NOT NULL 是列属性：重复 ADD CHECK 会报 ORA-01442，改用 MODIFY 列
                safe.append("-- 非空约束，转为列属性修改")
                safe.append(ddl.modify_column_sql(
                    change.source_obj.table_name,
                    Column(name=notnull_col, data_type="", nullable=False),
                    nullable_changed=True, owner=owner))
            else:
                safe.append(ddl.add_constraint_sql(change.source_obj, owner))
        elif action == ChangeAction.MODIFY and isinstance(change.source_obj, Constraint):
            if set(change.detail) <= {"name"}:
                # 仅名称不同（如两侧均为 SYS_Cxxxxx）：逻辑约束已存在，无需操作
                safe.append(
                    f"-- 逻辑约束已存在，仅名称不同（目标库: "
                    f"{change.detail['name']['from']}），无需修改；"
                    f"如需改名，12.2+ 可用 ALTER TABLE "
                    f"{change.source_obj.table_name} RENAME CONSTRAINT "
                    f"{change.detail['name']['from']} TO {change.detail['name']['to']}")
            else:
                dangerous.append(ddl.drop_constraint_sql(
                    change.source_obj.table_name, change.name, owner))
                safe.append(ddl.add_constraint_sql(change.source_obj, owner))
        elif action == ChangeAction.DROP and isinstance(change.target_obj, Constraint):
            dangerous.append(ddl.drop_constraint_sql(
                change.target_obj.table_name, change.name, owner))

    elif otype == "SEQUENCE":
        if action == ChangeAction.ADD and isinstance(change.source_obj, Sequence):
            safe.append(ddl.create_sequence_sql(change.source_obj, owner))
        elif action == ChangeAction.MODIFY and isinstance(change.source_obj, Sequence):
            safe.append(ddl.alter_sequence_sql(change.source_obj, owner))
        elif action == ChangeAction.DROP:
            dangerous.append(ddl.drop_sequence_sql(change.name, owner))

    elif otype == "VIEW":
        if action in (ChangeAction.ADD, ChangeAction.MODIFY) and isinstance(
                change.source_obj, View):
            safe.append(ddl.create_view_sql(change.source_obj, owner))
        elif action == ChangeAction.DROP:
            view_name = f"{owner}.{change.name}" if owner else change.name
            dangerous.append(f"DROP VIEW {view_name};")

    elif otype in _PLSQL_TYPES:
        if action in (ChangeAction.ADD, ChangeAction.MODIFY) and isinstance(
                change.source_obj, PlsqlObject):
            safe.append(plsql_create_sql(change.source_obj, owner))
        elif action == ChangeAction.DROP and isinstance(change.target_obj, PlsqlObject):
            dangerous.append(plsql_drop_sql(change.target_obj, owner))

    else:
        raise SqlGenError(f"未知的差异对象类型: {otype}")

    return safe, dangerous


def generate_upgrade_script(report: DiffReport, include_drop: bool = False,
                            include_tablespace: bool = False) -> str:
    """由差异报告生成升级 SQL 脚本文本。

    include_tablespace：建表是否带 TABLESPACE 子句（默认不带，
    避免目标库无同名表空间导致 ORA-00959）。
    """
    sep = "-" * 60
    # 两侧 Schema 同名时才加属主前缀（异名时加源库前缀会生成错误 SQL）
    owner = None
    if report.source_schema and report.source_schema == report.target_schema:
        owner = report.source_schema
    lines: list[str] = [
        sep,
        "-- Oracle Schema Upgrade Script",
        f"-- Source(期望状态): {report.source_label}  Schema={report.source_schema or '-'}",
        f"-- Target(当前状态): {report.target_label}  Schema={report.target_schema or '-'}",
        f"-- Generated: {datetime.now().isoformat(timespec='seconds')} by dbsnapshot {__version__}",
        sep,
        "",
    ]

    # 新建/删除的表：其索引与约束随 CREATE/DROP TABLE 处理，不再单独分节输出
    new_tables: set[str] = set()
    dropped_tables: set[str] = set()
    for change in report.changes:
        if change.object_type != "TABLE":
            continue
        if change.action == ChangeAction.ADD and isinstance(change.source_obj, Table):
            new_tables.add(change.source_obj.name)
        elif change.action == ChangeAction.DROP:
            dropped_tables.add(change.name)

    extras_index: dict[str, list[ObjectChange]] = {}
    extras_cons: dict[str, list[ObjectChange]] = {}
    for change in report.changes:
        obj = change.source_obj
        if change.action != ChangeAction.ADD:
            continue
        if (change.object_type == "INDEX" and isinstance(obj, Index)
                and obj.table_name in new_tables):
            extras_index.setdefault(obj.table_name, []).append(change)
        elif (change.object_type == "CONSTRAINT" and isinstance(obj, Constraint)
                and obj.table_name in new_tables):
            extras_cons.setdefault(obj.table_name, []).append(change)

    def _belongs_to(table_name: str) -> bool:
        return table_name in new_tables or table_name in dropped_tables

    all_dangerous: list[str] = []
    heavy = "=" * 60
    for otype in OBJECT_TYPE_ORDER:
        changes = report.by_type(otype)
        if not changes:
            continue
        # 分节内容预渲染：附属对象全部随表输出后分节可能为空，此时不输出标题
        section: list[str] = []
        rendered = 0
        for change in changes:
            # 属于新建表的附属对象已在 TABLE 分节成套输出；
            # 属于待删表的对象随 CASCADE CONSTRAINTS 一并删除
            if otype == "CONSTRAINT":
                obj = change.source_obj or change.target_obj
                if isinstance(obj, Constraint) and _belongs_to(obj.table_name):
                    continue
            elif otype == "INDEX":
                obj = change.source_obj or change.target_obj
                if isinstance(obj, Index) and _belongs_to(obj.table_name):
                    continue

            action_tag = {"add": "新增", "modify": "修改", "drop": "删除"}[change.action.value]
            section.append(f"-- [{action_tag}] {change.name}")
            rendered += 1
            extras = None
            if (otype == "TABLE" and change.action == ChangeAction.ADD
                    and isinstance(change.source_obj, Table)):
                extras = _new_table_extras(
                    extras_index.get(change.source_obj.name, []),
                    extras_cons.get(change.source_obj.name, []), owner)
            safe, dangerous = _statements_for(change, extras, owner, include_tablespace)
            section.extend(safe)
            section.append("")
            all_dangerous.extend(dangerous)
        if section:
            label = TYPE_LABEL.get(otype, otype)
            lines.append(f"-- {heavy}")
            lines.append(f"-- [{otype}] {label}（{rendered} 项）")
            lines.append(f"-- {heavy}")
            lines.extend(section)
            lines.append("")

    if all_dangerous:
        lines.append(f"{sep}\n-- [警告] 以下为 DROP / 重建类破坏性操作\n{sep}")
        if include_drop:
            lines.append("-- !! 已启用 --include-drop，执行前请逐条人工确认 !!")
            lines.extend(all_dangerous)
        else:
            lines.append("-- 默认未生成，如需执行请加 --include-drop 参数后重新生成：")
            lines.extend(f"-- {stmt.replace(chr(10), chr(10) + '-- ')}" for stmt in all_dangerous)
        lines.append("")

    if not report.changes:
        lines.append("-- 无差异，无需升级。")

    return "\n".join(lines) + "\n"
