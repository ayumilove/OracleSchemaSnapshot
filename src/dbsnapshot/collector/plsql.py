"""PL/SQL 对象采集（DBA_SOURCE / DBA_OBJECTS）。

采集 FUNCTION / PROCEDURE / PACKAGE / PACKAGE BODY / TRIGGER 完整源码。
"""

from __future__ import annotations

from dbsnapshot.collector.base import QueryContext, bin_filter
from dbsnapshot.log import get_logger
from dbsnapshot.models.schema import PlsqlObject

logger = get_logger(__name__)

_PLSQL_TYPES = ("FUNCTION", "PROCEDURE", "PACKAGE", "PACKAGE BODY", "TRIGGER")


def collect_plsql(ctx: QueryContext) -> list[PlsqlObject]:
    oc = ctx.owner_condition
    type_list = ", ".join(f"'{t}'" for t in _PLSQL_TYPES)

    # 编译状态
    obj_rows = ctx.query(f"""
        SELECT OBJECT_NAME, OBJECT_TYPE, STATUS
        FROM {ctx.view("OBJECTS")}
        WHERE {oc} AND OBJECT_TYPE IN ({type_list}) AND {bin_filter("OBJECT_NAME")}
    """)
    status_map = {(r[0], r[1]): r[2] for r in obj_rows}

    # 源码按 LINE 拼接
    src_rows = ctx.query(f"""
        SELECT NAME, TYPE, LINE, TEXT
        FROM {ctx.view("SOURCE")}
        WHERE {oc} AND TYPE IN ({type_list}) AND {bin_filter("NAME")}
        ORDER BY NAME, TYPE, LINE
    """)
    source_map: dict[tuple[str, str], list[str]] = {}
    for r in src_rows:
        source_map.setdefault((r[0], r[1]), []).append(r[3])

    objects = [
        PlsqlObject(
            name=name,
            type=otype,
            source="".join(source_map.get((name, otype), [])),
            status=status_map.get((name, otype), "VALID"),
        )
        for (name, otype) in sorted(status_map.keys())
    ]
    logger.info("采集 PL/SQL 对象 %d 个", len(objects))
    return objects
