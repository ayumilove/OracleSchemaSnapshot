"""Oracle 连接管理：Thin / Thick 模式切换。

Thin 模式为纯 Python 实现，支持 Oracle 12.1+；
连接 Oracle 11g 需使用 Thick 模式并加载 Oracle Instant Client。
"""

from __future__ import annotations

from dataclasses import dataclass

import oracledb

from dbsnapshot.errors import ConnectionError_
from dbsnapshot.log import get_logger

logger = get_logger(__name__)

_thick_initialized = False


@dataclass
class OracleConnConfig:
    host: str
    port: int = 1521
    service_name: str = "ORCL"
    user: str = ""
    password: str = ""
    schema: str | None = None  # 目标 Schema，默认等于连接用户
    thick: bool = False  # True 使用 Thick 模式（11g 必须）
    client_lib_dir: str | None = None  # Instant Client 目录（Thick 模式可选）

    @property
    def target_schema(self) -> str:
        return (self.schema or self.user).upper()

    @property
    def dsn(self) -> str:
        return oracledb.makedsn(self.host, self.port, service_name=self.service_name)

    def to_dict(self, include_password: bool = False) -> dict:
        d = {
            "host": self.host,
            "port": self.port,
            "service_name": self.service_name,
            "user": self.user,
            "schema": self.schema,
            "thick": self.thick,
            "client_lib_dir": self.client_lib_dir,
        }
        if include_password:
            d["password"] = self.password
        return d

    @classmethod
    def from_dict(cls, d: dict) -> OracleConnConfig:
        return cls(
            host=d["host"],
            port=int(d.get("port", 1521)),
            service_name=d.get("service_name", "ORCL"),
            user=d.get("user", ""),
            password=d.get("password", ""),
            schema=d.get("schema"),
            thick=bool(d.get("thick", False)),
            client_lib_dir=d.get("client_lib_dir"),
        )


def _init_thick(lib_dir: str | None) -> None:
    global _thick_initialized
    if _thick_initialized:
        return
    oracledb.init_oracle_client(lib_dir=lib_dir)
    _thick_initialized = True
    logger.info("已初始化 Oracle Thick 模式 (Instant Client: %s)", lib_dir or "系统路径")


def connect(config: OracleConnConfig) -> oracledb.Connection:
    """建立数据库连接。失败时抛出 ConnectionError_。"""
    if config.thick:
        try:
            _init_thick(config.client_lib_dir)
        except Exception as e:
            raise ConnectionError_(
                f"Thick 模式初始化失败（请确认 Instant Client 路径正确）: {e}"
            ) from e
    mode = "Thick" if config.thick else "Thin"
    logger.info("连接 Oracle [%s] %s:%s/%s 用户=%s Schema=%s",
                mode, config.host, config.port, config.service_name,
                config.user, config.target_schema)
    try:
        conn = oracledb.connect(user=config.user, password=config.password, dsn=config.dsn)
    except oracledb.Error as e:
        raise ConnectionError_(f"连接失败 {config.host}:{config.port}/{config.service_name}: {e}") from e
    logger.info("连接成功，数据库版本: %s", conn.version)
    return conn


def test_connection(config: OracleConnConfig) -> str:
    """测试连接，返回数据库版本号。"""
    with connect(config) as conn:
        return conn.version
