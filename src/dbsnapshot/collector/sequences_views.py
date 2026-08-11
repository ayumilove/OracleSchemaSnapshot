"""SEQUENCE / VIEW 采集（DBA_SEQUENCES / DBA_VIEWS）。"""

from __future__ import annotations

from dbsnapshot.collector.base import QueryContext, bin_filter
from dbsnapshot.log import get_logger
from dbsnapshot.models.schema import Sequence, View

logger = get_logger(__name__)


def collect_sequences(ctx: QueryContext) -> list[Sequence]:
    # 注意：DBA_SEQUENCES 无 OWNER 列，属主列为 SEQUENCE_OWNER
    rows = ctx.query(f"""
        SELECT SEQUENCE_NAME, MIN_VALUE, MAX_VALUE, INCREMENT_BY, CACHE_SIZE, CYCLE_FLAG
        FROM {ctx.view("SEQUENCES")}
        WHERE SEQUENCE_OWNER = :owner AND {bin_filter("SEQUENCE_NAME")}
        ORDER BY SEQUENCE_NAME
    """)
    sequences = [
        Sequence(
            name=r[0],
            min_value=int(r[1]),
            max_value=int(r[2]),
            increment_by=int(r[3]),
            cache_size=int(r[4]),
            cycle=(r[5] == "Y"),
        )
        for r in rows
    ]
    logger.info("采集序列 %d 个", len(sequences))
    return sequences


def collect_views(ctx: QueryContext) -> list[View]:
    # TEXT 为 LONG 类型，直接读取为字符串
    rows = ctx.query(f"""
        SELECT VIEW_NAME, TEXT
        FROM {ctx.view("VIEWS")}
        WHERE {ctx.owner_condition} AND {bin_filter("VIEW_NAME")}
        ORDER BY VIEW_NAME
    """)
    views = [View(name=r[0], text=r[1].strip() if r[1] else "") for r in rows]
    logger.info("采集视图 %d 个", len(views))
    return views
