"""页签三：升级 SQL 预览与导出。"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PyQt6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from dbsnapshot.diff.models import DiffReport
from dbsnapshot.gui import theme
from dbsnapshot.gui.sql_highlighter import SqlHighlighter
from dbsnapshot.sqlgen.script import generate_upgrade_script


class SqlPage(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.report: DiffReport | None = None

        self.include_drop_check = QCheckBox("包含 DROP 类破坏性语句（默认不包含）")
        # 破坏性选项红色强调：风险提示高于一切
        self.include_drop_check.setStyleSheet(f"color: {theme.DANGER}; font-weight: bold;")
        self.include_drop_check.toggled.connect(self._refresh)

        self.include_tablespace_check = QCheckBox(
            "建表带 TABLESPACE 子句（默认不带，避免目标库无同名表空间）")
        self.include_tablespace_check.toggled.connect(self._refresh)

        self.refresh_btn = QPushButton("重新生成")
        self.refresh_btn.clicked.connect(self._refresh)

        option_row = QHBoxLayout()
        option_row.addWidget(self.include_drop_check)
        option_row.addWidget(self.include_tablespace_check)
        option_row.addWidget(self.refresh_btn)
        option_row.addStretch(1)

        self.preview = QTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setFont(theme.mono_font())
        self.preview.setPlaceholderText("请先在「差异对比」页签完成一次对比")
        self._highlighter = SqlHighlighter(self.preview.document())

        self.output_edit = QLineEdit("./output")
        browse_btn = QPushButton("浏览...")
        browse_btn.clicked.connect(self._browse)
        self.export_btn = QPushButton("导出 upgrade_日期.sql")
        self.export_btn.setProperty("role", "primary")
        self.export_btn.clicked.connect(self._export)
        export_row = QHBoxLayout()
        export_row.addWidget(QLabel("导出目录:"))
        export_row.addWidget(self.output_edit, 1)
        export_row.addWidget(browse_btn)
        export_row.addWidget(self.export_btn)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 12)
        layout.setSpacing(10)
        layout.addLayout(option_row)
        layout.addWidget(self.preview, 1)
        layout.addLayout(export_row)

    def set_report(self, report: DiffReport) -> None:
        self.report = report
        self._refresh()

    def _refresh(self) -> None:
        if self.report is None:
            return
        script = generate_upgrade_script(
            self.report,
            include_drop=self.include_drop_check.isChecked(),
            include_tablespace=self.include_tablespace_check.isChecked())
        self.preview.setPlainText(script)

    def _browse(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "选择导出目录", self.output_edit.text())
        if path:
            self.output_edit.setText(path)

    def _export(self) -> None:
        if self.report is None:
            QMessageBox.warning(self, "无差异报告", "请先在「差异对比」页签完成一次对比")
            return
        out_dir = Path(self.output_edit.text().strip() or "./output")
        out_dir.mkdir(parents=True, exist_ok=True)
        out_file = out_dir / f"upgrade_{datetime.now():%Y%m%d}.sql"
        out_file.write_text(self.preview.toPlainText(), encoding="utf-8")
        QMessageBox.information(self, "导出完成", f"升级脚本已导出:\n{out_file}")
