"""PL/SQL 对象 CREATE OR REPLACE 语句生成。

DBA_SOURCE 采集的源码不含 CREATE 头，此处补齐为可执行语句。
"""

from __future__ import annotations

import re

from dbsnapshot.models.schema import PlsqlObject

_PLSQL_DROP_KEYWORD = {
    "FUNCTION": "FUNCTION",
    "PROCEDURE": "PROCEDURE",
    "PACKAGE": "PACKAGE",
    "PACKAGE BODY": "PACKAGE BODY",
    "TRIGGER": "TRIGGER",
}


def plsql_create_sql(obj: PlsqlObject, owner: str | None = None) -> str:
    """生成 CREATE OR REPLACE 语句，以 / 结尾（sqlplus 风格）。"""
    src = obj.source.strip()
    if not src:
        return f"-- 警告: {obj.type} {obj.name} 源码为空，无法生成"
    if not src.upper().startswith("CREATE"):
        src = f"CREATE OR REPLACE {src}"
    if owner:
        # 首次出现对象名的位置即头部声明，加属主前缀
        src = re.sub(rf"\b{re.escape(obj.name)}\b", f"{owner}.{obj.name}", src, count=1)
    return f"{src}\n/"


def plsql_drop_sql(obj: PlsqlObject, owner: str | None = None) -> str:
    keyword = _PLSQL_DROP_KEYWORD.get(obj.type, obj.type)
    name = f"{owner}.{obj.name}" if owner else obj.name
    return f"DROP {keyword} {name};"
