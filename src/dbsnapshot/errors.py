"""统一异常类型定义。"""

from __future__ import annotations


class DBSnapshotError(Exception):
    """所有业务异常的基类。"""


class ConnectionError_(DBSnapshotError):
    """数据库连接失败（参数错误、网络不通、认证失败等）。"""


class CollectorError(DBSnapshotError):
    """元数据采集失败（视图无权限、SQL 执行失败等）。"""


class SnapshotError(DBSnapshotError):
    """快照文件读写失败（格式不合法、文件损坏等）。"""


class DiffError(DBSnapshotError):
    """差异对比失败（快照格式版本不兼容等）。"""


class SqlGenError(DBSnapshotError):
    """SQL 生成失败。"""
