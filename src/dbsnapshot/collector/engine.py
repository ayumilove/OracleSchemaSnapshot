"""采集引擎：调度各采集器，输出完整 SchemaModel。"""

from __future__ import annotations

import oracledb

from dbsnapshot.collector.base import QueryContext
from dbsnapshot.collector.constraints import collect_constraints
from dbsnapshot.collector.indexes import collect_indexes
from dbsnapshot.collector.plsql import collect_plsql
from dbsnapshot.collector.sequences_views import collect_sequences, collect_views
from dbsnapshot.collector.tables import collect_tables
from dbsnapshot.log import get_logger
from dbsnapshot.models.schema import SchemaModel

logger = get_logger(__name__)


def collect_schema(conn: oracledb.Connection, schema: str) -> SchemaModel:
    """采集指定 Schema 的全部结构元数据。"""
    ctx = QueryContext(conn, schema)
    model = SchemaModel(
        schema=ctx.schema,
        tables=collect_tables(ctx),
        indexes=collect_indexes(ctx),
        constraints=collect_constraints(ctx),
        sequences=collect_sequences(ctx),
        views=collect_views(ctx),
        plsql=collect_plsql(ctx),
    )
    logger.info("Schema %s 采集完成: %s", ctx.schema, model.summary())
    return model
