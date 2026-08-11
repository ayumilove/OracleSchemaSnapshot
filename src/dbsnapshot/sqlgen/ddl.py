"""DDL 语句生成：表、字段、索引、约束、序列、视图。

所有函数支持可选 owner 前缀（Toad 风格：SCHEMA.对象名）。
"""

from __future__ import annotations

import re

from dbsnapshot.models.schema import Column, Constraint, Index, Sequence, Table, View

# NOT NULL 型 CHECK 约束的列名提取：\"COL\" IS NOT NULL
_NOT_NULL_COL_RE = re.compile(r'^"?([\w#$]+)"?\s+IS\s+NOT\s+NULL$', re.IGNORECASE)


def not_null_check_column(cons: Constraint) -> str | None:
    """若约束为 NOT NULL 型 CHECK，返回列名；否则返回 None。"""
    if cons.type != "C" or not cons.search_condition:
        return None
    m = _NOT_NULL_COL_RE.match(cons.search_condition.strip())
    return m.group(1) if m else None


def _q(name: str, owner: str | None) -> str:
    """对象名加属主前缀。"""
    return f"{owner}.{name}" if owner else name


def create_table_sql(table: Table, owner: str | None = None,
                     include_tablespace: bool = False) -> str:
    cols = ",\n".join(f"  {c.column_ddl()}" for c in table.columns)
    sql = f"CREATE TABLE {_q(table.name, owner)}\n(\n{cols}\n)"
    if include_tablespace and table.tablespace:
        sql += f"\nTABLESPACE {table.tablespace}"
    return sql + ";"


def drop_table_sql(name: str, owner: str | None = None) -> str:
    return f"DROP TABLE {_q(name, owner)} CASCADE CONSTRAINTS;"


def comment_on_table_sql(table_name: str, comment: str | None,
                         owner: str | None = None) -> str:
    text = (comment or "").replace("'", "''")
    return f"COMMENT ON TABLE {_q(table_name, owner)} IS '{text}';"


def comment_on_column_sql(table_name: str, col: Column, owner: str | None = None) -> str:
    text = (col.comment or "").replace("'", "''")
    return f"COMMENT ON COLUMN {_q(table_name, owner)}.{col.name} IS '{text}';"


def add_column_sql(table_name: str, col: Column, owner: str | None = None) -> str:
    return f"ALTER TABLE {_q(table_name, owner)} ADD {col.column_ddl()};"


def modify_column_sql(table_name: str, col: Column, nullable_changed: bool = False,
                      owner: str | None = None) -> str:
    """生成 MODIFY 语句。nullable_changed=True 时显式输出 NULL/NOT NULL。"""
    parts = [col.name, col.type_ddl()]
    if col.default_value:
        parts.append(f"DEFAULT {col.default_value}")
    if not col.nullable:
        parts.append("NOT NULL")
    elif nullable_changed:
        parts.append("NULL")
    return f"ALTER TABLE {_q(table_name, owner)} MODIFY {' '.join(p for p in parts if p)};"


def drop_column_sql(table_name: str, col_name: str, owner: str | None = None) -> str:
    return f"ALTER TABLE {_q(table_name, owner)} DROP COLUMN {col_name};"


def create_index_sql(index: Index, owner: str | None = None) -> str:
    unique = "UNIQUE " if index.uniqueness == "UNIQUE" else ""
    bitmap = "BITMAP " if index.index_type == "BITMAP" else ""
    cols = ", ".join(
        f"{c.name} {c.descend}" if c.descend == "DESC" else c.name
        for c in sorted(index.columns, key=lambda x: x.position)
    )
    return (f"CREATE {unique}{bitmap}INDEX {_q(index.name, owner)} "
            f"ON {_q(index.table_name, owner)}({cols});")


def drop_index_sql(name: str, owner: str | None = None) -> str:
    return f"DROP INDEX {_q(name, owner)};"


def add_constraint_sql(cons: Constraint, owner: str | None = None) -> str:
    cols = ", ".join(cons.columns)
    if cons.type == "P":
        body = f"PRIMARY KEY ({cols})"
    elif cons.type == "U":
        body = f"UNIQUE ({cols})"
    elif cons.type == "R":
        ref_cols = ", ".join(cons.ref_columns)
        body = (f"FOREIGN KEY ({cols}) "
                f"REFERENCES {_q(cons.ref_table or '', owner)} ({ref_cols})")
    elif cons.type == "C":
        body = f"CHECK ({cons.search_condition})"
    else:
        raise ValueError(f"不支持的约束类型: {cons.type}")
    return (f"ALTER TABLE {_q(cons.table_name, owner)} "
            f"ADD CONSTRAINT {cons.name} {body};")


def drop_constraint_sql(table_name: str, cons_name: str, owner: str | None = None) -> str:
    return f"ALTER TABLE {_q(table_name, owner)} DROP CONSTRAINT {cons_name};"


def create_sequence_sql(seq: Sequence, owner: str | None = None) -> str:
    parts = [f"CREATE SEQUENCE {_q(seq.name, owner)}"]
    parts.append(f"MINVALUE {seq.min_value}")
    parts.append(f"MAXVALUE {seq.max_value}")
    parts.append(f"INCREMENT BY {seq.increment_by}")
    if seq.cache_size > 0:
        parts.append(f"CACHE {seq.cache_size}")
    else:
        parts.append("NOCACHE")
    parts.append("CYCLE" if seq.cycle else "NOCYCLE")
    return " ".join(parts) + ";"


def alter_sequence_sql(seq: Sequence, owner: str | None = None) -> str:
    parts = [f"ALTER SEQUENCE {_q(seq.name, owner)}"]
    parts.append(f"MINVALUE {seq.min_value}")
    parts.append(f"MAXVALUE {seq.max_value}")
    parts.append(f"INCREMENT BY {seq.increment_by}")
    parts.append(f"CACHE {seq.cache_size}" if seq.cache_size > 0 else "NOCACHE")
    parts.append("CYCLE" if seq.cycle else "NOCYCLE")
    return " ".join(parts) + ";"


def drop_sequence_sql(name: str, owner: str | None = None) -> str:
    return f"DROP SEQUENCE {_q(name, owner)};"


def create_view_sql(view: View, owner: str | None = None) -> str:
    text = view.text.strip().rstrip(";")
    return f"CREATE OR REPLACE VIEW {_q(view.name, owner)} AS\n{text};"
