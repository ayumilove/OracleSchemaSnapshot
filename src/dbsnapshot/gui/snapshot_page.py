"""页签一：生成快照。"""

from __future__ import annotations

from PyQt6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from dbsnapshot.gui import theme
from dbsnapshot.gui.connection_widget import ConnectionFormWidget
from dbsnapshot.gui.workers import SnapshotWorker


class SnapshotPage(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._worker: SnapshotWorker | None = None
        self.last_snapshot_path: str | None = None

        self.conn_form = ConnectionFormWidget("Oracle 连接")

        self.output_edit = QLineEdit("./snapshots")
        browse_btn = QPushButton("浏览...")
        browse_btn.clicked.connect(self._browse_output)
        output_row = QHBoxLayout()
        output_row.addWidget(QLabel("输出目录:"))
        output_row.addWidget(self.output_edit, 1)
        output_row.addWidget(browse_btn)

        self.pack_check = QCheckBox("打包为 .snapshot 单文件（便于携带）")

        self.run_btn = QPushButton("生成快照")
        self.run_btn.setProperty("role", "primary")
        self.run_btn.clicked.connect(self.start)

        self.log_view = QTextBrowser()
        self.log_view.setOpenExternalLinks(False)
        self.log_view.setFont(theme.mono_font())
        self.log_view.setPlaceholderText("采集进度与结果将显示在这里")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 12)
        layout.setSpacing(10)
        layout.addWidget(self.conn_form)
        layout.addLayout(output_row)
        layout.addWidget(self.pack_check)
        run_row = QHBoxLayout()
        run_row.addWidget(self.run_btn)
        run_row.addStretch(1)
        layout.addLayout(run_row)
        layout.addWidget(theme.section_label("执行日志"))
        layout.addWidget(self.log_view, 1)

    def _browse_output(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "选择快照输出目录",
                                                self.output_edit.text())
        if path:
            self.output_edit.setText(path)

    def _log(self, text: str) -> None:
        self.log_view.append(text)

    def start(self) -> None:
        error = self.conn_form.validate()
        if error:
            QMessageBox.warning(self, "参数不完整", error)
            return
        if not self.output_edit.text().strip():
            QMessageBox.warning(self, "参数不完整", "请填写输出目录")
            return

        self.run_btn.setEnabled(False)
        self._log("开始生成快照...")
        self._worker = SnapshotWorker(
            self.conn_form.get_config(), self.output_edit.text().strip(),
            self.pack_check.isChecked())
        self._worker.log.connect(self._log)
        self._worker.done.connect(self._on_done)
        self._worker.failed.connect(self._on_failed)
        self._worker.start()

    def _on_done(self, path: str) -> None:
        self.run_btn.setEnabled(True)
        self.last_snapshot_path = path
        self._log(f"✅ 快照生成完成: {path}")
        QMessageBox.information(self, "完成", f"快照已生成:\n{path}")

    def _on_failed(self, message: str) -> None:
        self.run_btn.setEnabled(True)
        self._log(f"❌ 失败: {message}")
        QMessageBox.critical(self, "生成快照失败", message)
