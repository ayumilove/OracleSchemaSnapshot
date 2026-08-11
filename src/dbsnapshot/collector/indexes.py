"""INDEX 采集（DBA_INDEXES / DBA_IND_COLUMNS）。

过滤规则：
    - BIN$ 前缀：回收站对象
    - SYS_IL 前缀：LOB 列自动创建的内部索引（无用户列，不可同步）
"""

from __future__ import annotations

from dbsnapshot.collector.base import QueryContext, bin_filter
from dbsnapshot.log import get_logger
from dbsnapshot.models.schema import Index, IndexColumn

logger = get_logger(__name__)


def collect_indexes(ctx: QueryContext) -> list[Index]:
    oc = ctx.owner_condition

    index_rows = ctx.query(f"""
        SELECT INDEX_NAME, TABLE_NAME, UNIQUENESS, INDEX_TYPE
        FROM {ctx.view("INDEXES")}
        WHERE {oc} AND {bin_filter("INDEX_NAME")}
          AND INDEX_NAME NOT LIKE 'SYS_IL%'
        ORDER BY INDEX_NAME
    """)

    # 注意：DBA_IND_COLUMNS 无 OWNER 列（11g 至 19c 均为 INDEX_OWNER）
    col_rows = ctx.query(f"""
        SELECT INDEX_NAME, COLUMN_NAME, COLUMN_POSITION, DESCEND
        FROM {ctx.view("IND_COLUMNS")}
        WHERE INDEX_OWNER = :owner
        ORDER BY INDEX_NAME, COLUMN_POSITION
    """)
    cols_by_index: dict[str, list[IndexColumn]] = {}
    for r in col_rows:
        cols_by_index.setdefault(r[0], []).append(
            IndexColumn(name=r[1], position=r[2], descend="DESC" if r[3] == "DESC" else "ASC")
        )

    indexes = [
        Index(name=r[0], table_name=r[1], uniqueness=r[2], index_type=r[3],
              columns=cols_by_index.get(r[0], []))
        for r in index_rows
    ]
    logger.info("采集索引 %d 个", len(indexes))
    return indexes
