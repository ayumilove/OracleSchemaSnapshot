"""元数据采集包。"""

from dbsnapshot.collector.connection import OracleConnConfig, connect, test_connection
from dbsnapshot.collector.engine import collect_schema

__all__ = ["OracleConnConfig", "collect_schema", "connect", "test_connection"]
