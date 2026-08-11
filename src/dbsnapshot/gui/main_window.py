"""主窗口：三个页签（生成快照 / 差异对比 / 升级 SQL）。"""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QLabel,
    QMainWindow,
    QMessageBox,
    QProgressDialog,
    QTabWidget,
)

from dbsnapshot import __version__, updater
from dbsnapshot.gui.diff_page import DiffPage
from dbsnapshot.gui.snapshot_page import SnapshotPage
from dbsnapshot.gui.sql_page import SqlPage
from dbsnapshot.gui.workers import UpdateCheckWorker, UpdateDownloadWorker


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(f"Oracle Schema Snapshot Tool v{__version__}")
        self.resize(1100, 760)
        self.setMinimumSize(940, 640)

        self.snapshot_page = SnapshotPage()
        self.diff_page = DiffPage()
        self.sql_page = SqlPage()
        self.diff_page.report_ready.connect(self.sql_page.set_report)

        tabs = QTabWidget()
        tabs.addTab(self.snapshot_page, "生成快照")
        tabs.addTab(self.diff_page, "差异对比")
        tabs.addTab(self.sql_page, "升级 SQL")
        self.setCentralWidget(tabs)

        bar = self.statusBar()
        bar.showMessage("就绪：先在「生成快照」采集两侧库结构，再到「差异对比」生成升级脚本")
        version_label = QLabel(f"v{__version__}")
        version_label.setProperty("role", "muted")
        bar.addPermanentWidget(version_label)

        help_menu = self.menuBar().addMenu("帮助")
        help_menu.addAction("检查更新...").triggered.connect(self._check_update)
        help_menu.addAction("关于").triggered.connect(self._about)

    def _about(self) -> None:
        QMessageBox.about(
            self, "关于",
            f"Oracle Schema Snapshot Tool v{__version__}\n\n"
            "Oracle 数据库结构快照与差异同步工具\n"
            "开源地址: github.com/ayumilove/OracleSchemaSnapshot\n"
            "License: MIT")

    def _check_update(self) -> None:
        self.statusBar().showMessage("正在检查更新...")
        self._update_check_worker = UpdateCheckWorker()
        self._update_check_worker.done.connect(self._on_update_checked)
        self._update_check_worker.failed.connect(self._on_update_failed)
        self._update_check_worker.start()

    def _on_update_failed(self, message: str) -> None:
        self.statusBar().showMessage("就绪")
        QMessageBox.warning(self, "检查更新", message)

    def _on_update_checked(self, info) -> None:
        self.statusBar().showMessage("就绪")
        if info is None:
            QMessageBox.information(self, "检查更新", f"已是最新版本（v{__version__}）")
            return
        answer = QMessageBox.question(
            self, "发现新版本",
            f"发现新版本 v{info.version}（当前 v{__version__}）\n\n"
            f"{info.notes[:300]}\n\n现在下载并更新吗？")
        if answer != QMessageBox.StandardButton.Yes:
            return
        self._progress = QProgressDialog("正在下载更新包...", None, 0, 100, self)
        self._progress.setWindowTitle("下载更新")
        self._progress.setWindowModality(Qt.WindowModality.WindowModal)
        self._progress.show()
        self._update_download_worker = UpdateDownloadWorker(info)
        self._update_download_worker.progress.connect(self._on_download_progress)
        self._update_download_worker.done.connect(self._on_download_done)
        self._update_download_worker.failed.connect(self._on_update_failed)
        self._update_download_worker.start()

    def _on_download_progress(self, done: int, total: int) -> None:
        if total > 0:
            self._progress.setValue(done * 100 // total)

    def _on_download_done(self, path: str) -> None:
        self._progress.close()
        try:
            updater.apply_update(Path(path))
        except updater.UpdateError as e:
            QMessageBox.critical(self, "更新失败", str(e))
            return
        QMessageBox.information(
            self, "更新", "更新包已就绪，关闭程序后将自动替换并重新启动。")
        self.close()
