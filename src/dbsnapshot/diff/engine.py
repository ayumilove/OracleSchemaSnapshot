"""差异对比引擎：SchemaModel VS SchemaModel。"""

from __future__ import annotations

import re

from dbsnapshot.diff.models import ChangeAction, DiffReport, ObjectChange
from dbsnapshot.log import get_logger
from dbsnapshot.models.schema import (
    Constraint,
    Index,
    SchemaModel,
    Sequence,
    Table,
    View,
)

logger = get_logger(__name__)

# COLUMN 对比的属性集（comment 不参与结构对比）
_COLUMN_FIELDS = ("data_type", "length", "precision", "scale", "nullable", "default_value")


def normalize_plsql_source(source: str) -> str:
    """PL/SQL 源码规范化：去行尾空白、删除空行、去首尾空行。

    避免因空格/空行差异造成误报。
    """
    lines = [line.rstrip() for line in source.replace("\r\n", "\n").split("\n")]
    normalized = [line for line in lines if line != ""]
    return "\n".join(normalized)


def _normalize_default(value: str | None) -> str | None:
    """默认值规范化：压缩空白后比较。"""
    if value is None:
        return None
    return re.sub(r"\s+", " ", value.strip())


def _compare_columns(source_table: Table, target_table: Table) -> list[ObjectChange]:
    changes: list[ObjectChange] = []
    table = source_table.name
    src_cols = {c.name: c for c in source_table.columns}
    tgt_cols = {c.name: c for c in target_table.columns}

    for name, col in src_cols.items():
        if name not in tgt_cols:
            changes.append(ObjectChange(
                "COLUMN", f"{table}.{name}", ChangeAction.ADD,
                source_obj=col, target_obj=source_table,
            ))
            continue
        tgt_col = tgt_cols[name]
        detail: dict[str, dict] = {}
        for f in _COLUMN_FIELDS:
            sv, tv = getattr(col, f), getattr(tgt_col, f)
            if f == "default_value":
                sv, tv = _normalize_default(sv), _normalize_default(tv)
            if sv != tv:
                detail[f] = {"from": tv, "to": sv}
        if detail:
            changes.append(ObjectChange(
                "COLUMN", f"{table}.{name}", ChangeAction.MODIFY,
                detail=detail, source_obj=col, target_obj=tgt_col,
            ))

    for name, col in tgt_cols.items():
        if name not in src_cols:
            changes.append(ObjectChange(
                "COLUMN", f"{table}.{name}", ChangeAction.DROP,
                source_obj=source_table, target_obj=col,
            ))
    return changes


def _compare_tables(source: SchemaModel, target: SchemaModel) -> list[ObjectChange]:
    changes: list[ObjectChange] = []
    src = {t.name: t for t in source.tables}
    tgt = {t.name: t for t in target.tables}

    for name, table in src.items():
        if name not in tgt:
            changes.append(ObjectChange("TABLE", name, ChangeAction.ADD, source_obj=table))
            continue
        tgt_table = tgt[name]
        # 表级属性仅对比注释（表空间差异不生成 DDL，仅提示）
        if (table.comment or "") != (tgt_table.comment or ""):
            changes.append(ObjectChange(
                "TABLE", name, ChangeAction.MODIFY,
                detail={"comment": {"from": tgt_table.comment, "to": table.comment}},
                source_obj=table, target_obj=tgt_table,
            ))
        changes.extend(_compare_columns(table, tgt_table))

    for name, table in tgt.items():
        if name not in src:
            changes.append(ObjectChange("TABLE", name, ChangeAction.DROP, target_obj=table))
    return changes


def _compare_by_name(
    source_objs: list, target_objs: list, object_type: str, diff_fn
) -> list[ObjectChange]:
    """通用按名称对比：diff_fn(src_obj, tgt_obj) -> detail dict（空表示无差异）。"""
    changes: list[ObjectChange] = []
    src = {o.name: o for o in source_objs}
    tgt = {o.name: o for o in target_objs}
    for name, obj in src.items():
        if name not in tgt:
            changes.append(ObjectChange(object_type, name, ChangeAction.ADD, source_obj=obj))
        else:
            detail = diff_fn(obj, tgt[name])
            if detail:
                changes.append(ObjectChange(
                    object_type, name, ChangeAction.MODIFY,
                    detail=detail, source_obj=obj, target_obj=tgt[name],
                ))
    for name, obj in tgt.items():
        if name not in src:
            changes.append(ObjectChange(object_type, name, ChangeAction.DROP, target_obj=obj))
    return changes


def _diff_index(s: Index, t: Index) -> dict:
    detail: dict = {}
    if s.uniqueness != t.uniqueness:
        detail["uniqueness"] = {"from": t.uniqueness, "to": s.uniqueness}
    if s.index_type != t.index_type:
        detail["index_type"] = {"from": t.index_type, "to": s.index_type}
    if s.column_names() != t.column_names():
        detail["columns"] = {"from": t.column_names(), "to": s.column_names()}
    return detail


def _diff_sequence(s: Sequence, t: Sequence) -> dict:
    detail: dict = {}
    for f in ("min_value", "max_value", "increment_by", "cache_size", "cycle"):
        if getattr(s, f) != getattr(t, f):
            detail[f] = {"from": getattr(t, f), "to": getattr(s, f)}
    return detail


def _diff_view(s: View, t: View) -> dict:
    if re.sub(r"\s+", " ", s.text) != re.sub(r"\s+", " ", t.text):
        return {"text": {"from": t.text, "to": s.text}}
    return {}


# NOT NULL 型 CHECK 约束：\"COL\" IS NOT NULL，已由列 nullable 属性对比覆盖
_NOT_NULL_CHECK_RE = re.compile(
    r'^"?[\w#$]+"?\s+IS\s+NOT\s+NULL$', re.IGNORECASE)


def _is_not_null_check(cons: Constraint) -> bool:
    return cons.type == "C" and bool(
        cons.search_condition and _NOT_NULL_CHECK_RE.match(cons.search_condition.strip()))


def _constraint_signature(cons: Constraint) -> tuple:
    """约束逻辑签名：与名称无关，用于跨库匹配同一逻辑约束。

    SYS_Cxxxxx 系统生成名在不同库中必然不同，按名对比会产生大量误报。
    """
    if cons.type == "P":
        return (cons.table_name, "P")  # 每张表仅一个主键
    if cons.type == "U":
        return (cons.table_name, "U", tuple(cons.columns))
    if cons.type == "R":
        return (cons.table_name, "R", tuple(cons.columns),
                cons.ref_table, tuple(cons.ref_columns))
    condition = re.sub(r"\s+", " ", (cons.search_condition or "").strip().upper())
    return (cons.table_name, "C", condition)


def _index_comparable(index: Index, constraints: list[Constraint],
                      other_tables: set[str]) -> bool:
    """索引是否参与独立对比。

    排除两类：
    - 无列索引（LOB 内部索引残留）
    - 双方均存在的表上，PK/UK 约束的附属唯一索引（同表同列组）：
      随约束创建/删除，系统生成名（SYS_Cxxxxx）跨库必然不同，约束对比已覆盖
    - 表仅存在于单侧时索引保留：整表新增时需其生成 USING INDEX 成套 DDL，
      整表删除时由脚本组装层随 CASCADE 处理
    """
    if not index.columns:
        return False
    if index.uniqueness != "UNIQUE":
        return True
    if index.table_name not in other_tables:
        return True
    cols = index.column_names()
    return not any(
        c.type in ("P", "U") and c.table_name == index.table_name and c.columns == cols
        for c in constraints
    )


def _compare_constraints(source: SchemaModel, target: SchemaModel) -> list[ObjectChange]:
    """按逻辑签名匹配约束；仅名称不同视为重命名提示。

    - NOT NULL 型 CHECK 约束直接跳过（列对比已覆盖）
    - 签名相同但名称不同：MODIFY detail={"name": {from, to}}，不生成破坏性 SQL
    """
    changes: list[ObjectChange] = []
    src = [c for c in source.constraints if not _is_not_null_check(c)]
    tgt = [c for c in target.constraints if not _is_not_null_check(c)]

    tgt_by_sig: dict[tuple, list[Constraint]] = {}
    for c in tgt:
        tgt_by_sig.setdefault(_constraint_signature(c), []).append(c)

    matched_tids: set[int] = set()
    for c in src:
        candidates = tgt_by_sig.get(_constraint_signature(c), [])
        matched = next((t for t in candidates if id(t) not in matched_tids), None)
        if matched is not None:
            matched_tids.add(id(matched))
            if c.name != matched.name:
                changes.append(ObjectChange(
                    "CONSTRAINT", f"{c.table_name}.{c.name}", ChangeAction.MODIFY,
                    detail={"name": {"from": matched.name, "to": c.name}},
                    source_obj=c, target_obj=matched,
                ))
        else:
            changes.append(ObjectChange(
                "CONSTRAINT", f"{c.table_name}.{c.name}", ChangeAction.ADD, source_obj=c))

    for c in tgt:
        if id(c) not in matched_tids:
            changes.append(ObjectChange(
                "CONSTRAINT", f"{c.table_name}.{c.name}", ChangeAction.DROP, target_obj=c))
    return changes


def compare_schemas(
    source: SchemaModel, target: SchemaModel,
    source_label: str = "source", target_label: str = "target",
) -> DiffReport:
    """对比两个 Schema 模型，输出差异报告。"""
    changes: list[ObjectChange] = []
    changes.extend(_compare_tables(source, target))
    src_tables = {t.name for t in source.tables}
    tgt_tables = {t.name for t in target.tables}
    src_idx = [i for i in source.indexes
               if _index_comparable(i, source.constraints, tgt_tables)]
    tgt_idx = [i for i in target.indexes
               if _index_comparable(i, target.constraints, src_tables)]
    changes.extend(_compare_by_name(src_idx, tgt_idx, "INDEX", _diff_index))
    changes.extend(_compare_constraints(source, target))
    changes.extend(_compare_by_name(source.sequences, target.sequences, "SEQUENCE", _diff_sequence))
    changes.extend(_compare_by_name(source.views, target.views, "VIEW", _diff_view))

    # PL/SQL 按 (名称, 类型) 对比，源码规范化后比较
    src_plsql = {(p.name, p.type): p for p in source.plsql}
    tgt_plsql = {(p.name, p.type): p for p in target.plsql}
    for (name, ptype), obj in src_plsql.items():
        if (name, ptype) not in tgt_plsql:
            changes.append(ObjectChange(ptype, name, ChangeAction.ADD, source_obj=obj))
        elif normalize_plsql_source(obj.source) != normalize_plsql_source(
                tgt_plsql[(name, ptype)].source):
            changes.append(ObjectChange(
                ptype, name, ChangeAction.MODIFY,
                detail={"source": "changed"}, source_obj=obj,
                target_obj=tgt_plsql[(name, ptype)],
            ))
    for (name, ptype), obj in tgt_plsql.items():
        if (name, ptype) not in src_plsql:
            changes.append(ObjectChange(ptype, name, ChangeAction.DROP, target_obj=obj))

    report = DiffReport(source_label=source_label, target_label=target_label, changes=changes,
                        source_schema=source.schema, target_schema=target.schema)
    logger.info("对比完成 %s VS %s: %s", source_label, target_label, report.summary())
    return report
