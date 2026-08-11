"""采集器公共基础：视图权限探测与 OWNER 过滤。

权限降级策略：优先 DBA_* 视图，无权限时降级 ALL_*，再降级 USER_*。
"""

from __future__ import annotations

import oracledb

from dbsnapshot.errors import CollectorError
from dbsnapshot.log import get_logger

logger = get_logger(__name__)


def bin_filter(column: str) -> str:
    """回收站对象过滤条件：BIN$ 前缀为 DROP 后残留在回收站中的对象，不应采集。"""
    return f"{column} NOT LIKE 'BIN$%'"


class QueryContext:
    """封装连接、目标 Schema 与可用的字典视图前缀。"""

    def __init__(self, conn: oracledb.Connection, schema: str) -> None:
        self.conn = conn
        self.schema = schema.upper()
        self.connected_user = self._query_one("SELECT USER FROM DUAL")
        self.prefix = self._resolve_prefix()
        if self.prefix == "USER" and self.schema != self.connected_user.upper():
            raise CollectorError(
                f"当前用户无 DBA/ALL 视图权限，USER_* 视图只能采集连接用户自身 "
                f"({self.connected_user})，无法采集 Schema {self.schema}"
            )
        logger.info("字典视图前缀: %s_*（连接用户: %s，目标 Schema: %s）",
                    self.prefix, self.connected_user, self.schema)

    def _query_one(self, sql: str) -> str:
        with self.conn.cursor() as cur:
            cur.execute(sql)
            row = cur.fetchone()
            return row[0]

    def _resolve_prefix(self) -> str:
        for prefix in ("DBA", "ALL"):
            try:
                self._query_one(f"SELECT 1 FROM {prefix}_TABLES WHERE ROWNUM = 1")
                return prefix
            except oracledb.DatabaseError:
                continue
        return "USER"

    def view(self, name: str) -> str:
        """返回完整视图名，如 view("TABLES") -> "DBA_TABLES"。"""
        return f"{self.prefix}_{name}"

    @property
    def owner_condition(self) -> str:
        """SQL WHERE 片段。USER_* 视图无 OWNER 列。"""
        return "OWNER = :owner" if self.prefix != "USER" else "1 = 1"

    @property
    def owner_params(self) -> dict:
        return {"owner": self.schema} if self.prefix != "USER" else {}

    def query(self, sql: str, params: dict | None = None) -> list[tuple]:
        """执行查询并返回全部行。自动合并 OWNER 参数。"""
        merged = {**self.owner_params, **(params or {})}
        try:
            with self.conn.cursor() as cur:
                cur.execute(sql, merged)
                return cur.fetchall()
        except oracledb.Error as e:
            raise CollectorError(f"采集 SQL 执行失败: {e}\nSQL: {sql}") from e
