"""TABLE / COLUMN 采集（DBA_TABLES / DBA_TAB_COLUMNS / 注释视图）。"""

from __future__ import annotations

from dbsnapshot.collector.base import QueryContext, bin_filter
from dbsnapshot.log import get_logger
from dbsnapshot.models.schema import Column, Table

logger = get_logger(__name__)


def collect_tables(ctx: QueryContext) -> list[Table]:
    oc = ctx.owner_condition
    # JOIN 查询中 OWNER 列需限定表别名，避免歧义
    t_oc = "t.OWNER = :owner" if ctx.prefix != "USER" else "1 = 1"

    # 表 + 表注释
    table_rows = ctx.query(f"""
        SELECT t.TABLE_NAME, t.TABLESPACE_NAME, c.COMMENTS
        FROM {ctx.view("TABLES")} t
        LEFT JOIN {ctx.view("TAB_COMMENTS")} c
               ON c.TABLE_NAME = t.TABLE_NAME AND {c_owner_join(ctx)}
        WHERE {t_oc} AND {bin_filter("t.TABLE_NAME")}
        ORDER BY t.TABLE_NAME
    """)

    # 字段注释：(table, column) -> comment
    comment_rows = ctx.query(f"""
        SELECT TABLE_NAME, COLUMN_NAME, COMMENTS
        FROM {ctx.view("COL_COMMENTS")}
        WHERE {oc}
    """)
    col_comments = {(r[0], r[1]): r[2] for r in comment_rows}

    # 字段定义（DATA_DEFAULT 为 LONG 类型，直接读取为字符串）
    column_rows = ctx.query(f"""
        SELECT TABLE_NAME, COLUMN_NAME, DATA_TYPE, DATA_LENGTH, CHAR_LENGTH,
               DATA_PRECISION, DATA_SCALE, NULLABLE, DATA_DEFAULT
        FROM {ctx.view("TAB_COLUMNS")}
        WHERE {oc}
        ORDER BY TABLE_NAME, COLUMN_ID
    """)
    columns_by_table: dict[str, list[Column]] = {}
    for r in column_rows:
        table_name, col_name, data_type = r[0], r[1], r[2]
        data_length, char_length = r[3], r[4]
        length = char_length if data_type.upper() in (
            "VARCHAR2", "NVARCHAR2", "CHAR", "NCHAR"
        ) else data_length
        default_value = r[8]
        if default_value is not None:
            default_value = default_value.strip() or None
        col = Column(
            name=col_name,
            data_type=data_type,
            length=length,
            precision=r[5],
            scale=r[6],
            nullable=(r[7] == "Y"),
            default_value=default_value,
            comment=col_comments.get((table_name, col_name)),
        )
        columns_by_table.setdefault(table_name, []).append(col)

    tables = [
        Table(name=r[0], tablespace=r[1], comment=r[2],
              columns=columns_by_table.get(r[0], []))
        for r in table_rows
    ]
    logger.info("采集表 %d 个，字段 %d 个", len(tables), sum(len(t.columns) for t in tables))
    return tables


def c_owner_join(ctx: QueryContext) -> str:
    """TAB_COMMENTS 与 TABLES 的 OWNER 关联条件（USER_* 视图无 OWNER 列）。"""
    return "c.OWNER = t.OWNER" if ctx.prefix != "USER" else "1 = 1"
