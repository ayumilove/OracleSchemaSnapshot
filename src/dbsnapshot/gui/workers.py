"""后台工作线程：采集快照 / 对比差异，避免阻塞界面。"""

from __future__ import annotations

from PyQt6.QtCore import QThread, pyqtSignal

from dbsnapshot.collector.connection import OracleConnConfig, connect, test_connection
from dbsnapshot.collector.engine import collect_schema
from dbsnapshot.diff.engine import compare_schemas
from dbsnapshot.models.schema import SchemaModel
from dbsnapshot.models.snapshot import SnapshotData
from dbsnapshot.snapshot.reader import read_snapshot
from dbsnapshot.snapshot.writer import write_snapshot

# 对比端：("file", 路径) 或 ("db", OracleConnConfig)
Side = tuple[str, object]


class TestConnWorker(QThread):
    """测试数据库连接。"""

    ok = pyqtSignal(str)
    failed = pyqtSignal(str)

    def __init__(self, config: OracleConnConfig) -> None:
        super().__init__()
        self.config = config

    def run(self) -> None:
        try:
            version = test_connection(self.config)
            self.ok.emit(version)
        except Exception as e:  # 线程内需捕获全部异常
            self.failed.emit(str(e))


class SnapshotWorker(QThread):
    """连接数据库、采集元数据并写出快照。"""

    log = pyqtSignal(str)
    done = pyqtSignal(str)
    failed = pyqtSignal(str)

    def __init__(self, config: OracleConnConfig, output_dir: str, pack: bool) -> None:
        super().__init__()
        self.config = config
        self.output_dir = output_dir
        self.pack = pack

    def run(self) -> None:
        try:
            self.log.emit(f"连接 {self.config.host}:{self.config.port}/"
                          f"{self.config.service_name} ...")
            with connect(self.config) as conn:
                self.log.emit(f"连接成功（{conn.version}），开始采集 "
                              f"{self.config.target_schema} ...")
                model = collect_schema(conn, self.config.target_schema)
                data = SnapshotData.from_model(
                    model, db_version=conn.version,
                    host=self.config.host, service_name=self.config.service_name)
            self.log.emit(f"采集完成: {model.summary()}，写入快照文件...")
            path = write_snapshot(data, self.output_dir, pack=self.pack)
            self.done.emit(str(path))
        except Exception as e:  # 线程内需捕获全部异常
            self.failed.emit(str(e))


class CompareWorker(QThread):
    """加载两侧（快照文件或在线数据库）并对比。"""

    log = pyqtSignal(str)
    done = pyqtSignal(object)  # DiffReport
    failed = pyqtSignal(str)

    def __init__(self, source: Side, target: Side) -> None:
        super().__init__()
        self.source = source
        self.target = target

    def _load(self, side: Side, label: str) -> tuple[SchemaModel, str]:
        kind, value = side
        if kind == "file":
            self.log.emit(f"[{label}] 读取快照: {value}")
            data = read_snapshot(str(value))
            return data.model, str(value)
        config: OracleConnConfig = value  # type: ignore[assignment]
        self.log.emit(f"[{label}] 连接数据库 {config.host}:{config.port} ...")
        with connect(config) as conn:
            model = collect_schema(conn, config.target_schema)
        ref = f"db:{config.host}:{config.port}/{config.service_name}"
        self.log.emit(f"[{label}] 采集完成: {model.summary()}")
        return model, ref

    def run(self) -> None:
        try:
            source_model, source_label = self._load(self.source, "期望状态")
            target_model, target_label = self._load(self.target, "当前状态")
            self.log.emit("对比中...")
            report = compare_schemas(source_model, target_model, source_label, target_label)
            self.done.emit(report)
        except Exception as e:  # 线程内需捕获全部异常
            self.failed.emit(str(e))


class UpdateCheckWorker(QThread):
    """查询 GitHub 最新 Release。"""

    done = pyqtSignal(object)  # UpdateInfo 或 None
    failed = pyqtSignal(str)

    def run(self) -> None:
        try:
            from dbsnapshot import updater

            self.done.emit(updater.check_update())
        except Exception as e:  # 线程内需捕获全部异常
            self.failed.emit(str(e))


class UpdateDownloadWorker(QThread):
    """下载 Release 更新包。"""

    progress = pyqtSignal(int, int)
    done = pyqtSignal(str)
    failed = pyqtSignal(str)

    def __init__(self, info) -> None:
        super().__init__()
        self.info = info

    def run(self) -> None:
        try:
            from dbsnapshot import updater

            path = updater.download_asset(
                self.info, progress=lambda d, t: self.progress.emit(d, t))
            self.done.emit(str(path))
        except Exception as e:  # 线程内需捕获全部异常
            self.failed.emit(str(e))
