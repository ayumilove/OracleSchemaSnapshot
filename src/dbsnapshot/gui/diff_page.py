"""页签二：差异对比（快照 VS 快照 / 快照 VS 数据库）。"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QTextBrowser,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from dbsnapshot.collector.connection import OracleConnConfig
from dbsnapshot.diff.excel_export import export_report_excel
from dbsnapshot.diff.models import OBJECT_TYPE_ORDER, DiffReport
from dbsnapshot.gui import theme
from dbsnapshot.gui.connection_widget import ConnectionFormWidget
from dbsnapshot.gui.workers import CompareWorker, Side

_ACTION_LABEL = {"add": "新增", "modify": "修改", "drop": "删除"}
_ACTION_COLOR = {
    "add": theme.qcolor(theme.SUCCESS),
    "modify": theme.qcolor(theme.WARNING),
    "drop": theme.qcolor(theme.DANGER),
}


def _format_detail(detail: dict) -> str:
    """格式化差异详情：兼容 {from,to} 字典与纯文本两种格式。"""
    parts = []
    for key, value in detail.items():
        if isinstance(value, dict) and "from" in value and "to" in value:
            parts.append(f"{key}: {value['from']} → {value['to']}")
        else:
            parts.append(f"{key}: {value}")
    return ", ".join(parts)


class _ConnDialog(QWidget):
    """以弹窗形式收集数据库连接配置。"""

    @staticmethod
    def get_config(parent: QWidget) -> OracleConnConfig | None:
        from PyQt6.QtWidgets import QDialog, QDialogButtonBox

        dialog = QDialog(parent)
        dialog.setWindowTitle("数据库连接")
        dialog.resize(420, 460)
        form = ConnectionFormWidget("连接信息")
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        layout = QVBoxLayout(dialog)
        layout.addWidget(form)
        layout.addWidget(buttons)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        if dialog.exec():
            error = form.validate()
            if error:
                QMessageBox.warning(parent, "参数不完整", error)
                return None
            return form.get_config()
        return None


class SideSelector(QGroupBox):
    """对比端选择：快照文件/目录 或 数据库连接。"""

    def __init__(self, title: str, parent: QWidget | None = None) -> None:
        super().__init__(title, parent)
        self.db_config: OracleConnConfig | None = None

        self.mode_combo = QComboBox()
        self.mode_combo.addItems(["快照文件 / 目录", "数据库连接"])

        # 快照文件选择
        self.path_edit = QLineEdit()
        self.path_edit.setPlaceholderText("选择快照目录或 .snapshot 文件")
        browse_btn = QPushButton("浏览...")
        browse_btn.clicked.connect(self._browse)
        file_row = QHBoxLayout()
        file_row.addWidget(self.path_edit, 1)
        file_row.addWidget(browse_btn)
        file_widget = QWidget()
        file_widget.setLayout(file_row)

        # 数据库连接选择
        self.conn_btn = QPushButton("设置连接...")
        self.conn_btn.clicked.connect(self._pick_conn)
        self.conn_label = QLabel("（未设置）")
        db_row = QHBoxLayout()
        db_row.addWidget(self.conn_btn)
        db_row.addWidget(self.conn_label, 1)
        db_widget = QWidget()
        db_widget.setLayout(db_row)

        self.stack = QStackedWidget()
        self.stack.addWidget(file_widget)
        self.stack.addWidget(db_widget)
        self.mode_combo.currentIndexChanged.connect(self.stack.setCurrentIndex)

        layout = QVBoxLayout(self)
        layout.addWidget(self.mode_combo)
        layout.addWidget(self.stack)

    def _browse(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "选择快照文件", "", "快照文件 (*.snapshot);;所有文件 (*.*)")
        if not path:
            directory = QFileDialog.getExistingDirectory(self, "或选择快照目录")
            if directory:
                self.path_edit.setText(directory)
            return
        self.path_edit.setText(path)

    def _pick_conn(self) -> None:
        config = _ConnDialog.get_config(self)
        if config:
            self.db_config = config
            self.conn_label.setText(
                f"{config.user}@{config.host}:{config.port}/{config.service_name}"
                f"  Schema={config.target_schema}")

    def get_side(self) -> Side | None:
        """返回 ("file", 路径) 或 ("db", 配置)；无效返回 None。"""
        if self.mode_combo.currentIndex() == 0:
            path = self.path_edit.text().strip()
            if not path:
                return None
            return ("file", path)
        if self.db_config is None:
            return None
        return ("db", self.db_config)


class DiffPage(QWidget):
    report_ready = pyqtSignal(object)  # DiffReport

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._worker: CompareWorker | None = None
        self.report: DiffReport | None = None

        self.source_selector = SideSelector("期望状态（Source，如标准版）")
        self.target_selector = SideSelector("当前状态（Target，如客户库）")

        sides_row = QHBoxLayout()
        sides_row.addWidget(self.source_selector, 1)
        sides_row.addWidget(self.target_selector, 1)

        self.run_btn = QPushButton("开始对比")
        self.run_btn.setProperty("role", "primary")
        self.run_btn.clicked.connect(self.start)

        self.export_excel_btn = QPushButton("导出 Excel")
        self.export_excel_btn.clicked.connect(self._export_excel)

        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["操作", "对象类型", "对象名", "详情"])
        self.tree.setColumnWidth(0, 60)
        self.tree.setColumnWidth(1, 110)
        self.tree.setColumnWidth(2, 260)
        self.tree.setAlternatingRowColors(True)
        self.tree.setUniformRowHeights(True)

        self.log_view = QTextBrowser()
        self.log_view.setMaximumHeight(90)
        self.log_view.setFont(theme.mono_font())

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 12)
        layout.setSpacing(10)
        layout.addLayout(sides_row)
        run_row = QHBoxLayout()
        run_row.addWidget(self.run_btn)
        run_row.addWidget(self.export_excel_btn)
        run_row.addStretch(1)
        layout.addLayout(run_row)
        layout.addWidget(theme.section_label("差异明细"), 0)
        layout.addWidget(self.tree, 1)
        layout.addWidget(theme.section_label("执行日志"))
        layout.addWidget(self.log_view)

    def _log(self, text: str) -> None:
        self.log_view.append(text)

    def start(self) -> None:
        source = self.source_selector.get_side()
        target = self.target_selector.get_side()
        if source is None:
            QMessageBox.warning(self, "参数不完整", "请选择期望状态（快照或数据库连接）")
            return
        if target is None:
            QMessageBox.warning(self, "参数不完整", "请选择当前状态（快照或数据库连接）")
            return

        self.run_btn.setEnabled(False)
        self.tree.clear()
        self._log("开始对比...")
        self._worker = CompareWorker(source, target)
        self._worker.log.connect(self._log)
        self._worker.done.connect(self._on_done)
        self._worker.failed.connect(self._on_failed)
        self._worker.start()

    def _on_done(self, report: DiffReport) -> None:
        self.run_btn.setEnabled(True)
        self.report = report
        self._fill_tree(report)
        summary = report.summary()
        self._log(
            f"✅ 对比完成: 新增 {summary['add']}，修改 {summary['modify']}，"
            f"删除 {summary['drop']}")
        self.report_ready.emit(report)

    def _on_failed(self, message: str) -> None:
        self.run_btn.setEnabled(True)
        self._log(f"❌ 失败: {message}")
        QMessageBox.critical(self, "对比失败", message)

    def _export_excel(self) -> None:
        if self.report is None:
            QMessageBox.warning(self, "无差异报告", "请先完成一次对比再导出")
            return
        default = f"diff_{datetime.now():%Y%m%d}.xlsx"
        path, _ = QFileDialog.getSaveFileName(
            self, "导出差异明细", default, "Excel 文件 (*.xlsx)")
        if not path:
            return
        if not path.lower().endswith(".xlsx"):
            path += ".xlsx"
        try:
            export_report_excel(self.report, Path(path))
        except OSError as e:
            QMessageBox.critical(self, "导出失败", f"写入文件失败: {e}")
            return
        self._log(f"✅ Excel 已导出: {path}")
        QMessageBox.information(self, "导出完成", f"差异报告已导出:\n{path}")

    def _fill_tree(self, report: DiffReport) -> None:
        self.tree.clear()
        for otype in OBJECT_TYPE_ORDER:
            changes = report.by_type(otype)
            if not changes:
                continue
            group = QTreeWidgetItem(self.tree, [f"{otype} ({len(changes)})", "", "", ""])
            group.setExpanded(True)
            bold = group.font(0)
            bold.setBold(True)
            group.setFont(0, bold)
            for change in changes:
                detail = _format_detail(change.detail)
                item = QTreeWidgetItem(group, [
                    _ACTION_LABEL[change.action.value], change.object_type,
                    change.name, detail])
                color = _ACTION_COLOR[change.action.value]
                for col in range(4):
                    item.setForeground(col, color)
        self.tree.expandAll()
