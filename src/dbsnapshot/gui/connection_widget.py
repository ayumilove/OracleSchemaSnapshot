"""可复用的 Oracle 连接表单组件（含测试连接）。"""

from __future__ import annotations

from PyQt6.QtWidgets import (
    QCheckBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from dbsnapshot.collector.connection import OracleConnConfig
from dbsnapshot.gui import theme
from dbsnapshot.gui.workers import TestConnWorker


class ConnectionFormWidget(QGroupBox):
    """连接信息表单：host / port / service / user / password / schema / thick。"""

    def __init__(self, title: str = "Oracle 连接", parent: QWidget | None = None) -> None:
        super().__init__(title, parent)
        self._worker: TestConnWorker | None = None

        self.host_edit = QLineEdit()
        self.host_edit.setPlaceholderText("如 192.168.1.100")
        self.port_spin = QSpinBox()
        self.port_spin.setRange(1, 65535)
        self.port_spin.setValue(1521)
        self.service_edit = QLineEdit("ORCL")
        self.user_edit = QLineEdit()
        self.password_edit = QLineEdit()
        self.password_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.schema_edit = QLineEdit()
        self.schema_edit.setPlaceholderText("留空则等于连接用户")
        self.thick_check = QCheckBox("Thick 模式（连接 Oracle 11g 必须）")
        self.client_dir_edit = QLineEdit()
        self.client_dir_edit.setPlaceholderText("Instant Client 目录（Thick 模式可选）")
        self.client_dir_edit.setEnabled(False)
        self.thick_check.toggled.connect(self.client_dir_edit.setEnabled)

        self.test_btn = QPushButton("测试连接")
        self.test_btn.clicked.connect(self._test_connection)
        self.status_label = QLabel("")

        form = QFormLayout()
        form.addRow("服务器:", self.host_edit)
        form.addRow("端口:", self.port_spin)
        form.addRow("Service Name:", self.service_edit)
        form.addRow("用户名:", self.user_edit)
        form.addRow("密码:", self.password_edit)
        form.addRow("Schema:", self.schema_edit)
        form.addRow("", self.thick_check)
        form.addRow("Client 目录:", self.client_dir_edit)

        btn_row = QHBoxLayout()
        btn_row.addWidget(self.test_btn)
        btn_row.addWidget(self.status_label, 1)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addLayout(btn_row)

    def get_config(self) -> OracleConnConfig:
        return OracleConnConfig(
            host=self.host_edit.text().strip(),
            port=self.port_spin.value(),
            service_name=self.service_edit.text().strip() or "ORCL",
            user=self.user_edit.text().strip(),
            password=self.password_edit.text(),
            schema=self.schema_edit.text().strip() or None,
            thick=self.thick_check.isChecked(),
            client_lib_dir=self.client_dir_edit.text().strip() or None,
        )

    def set_config(self, config: OracleConnConfig) -> None:
        self.host_edit.setText(config.host)
        self.port_spin.setValue(config.port)
        self.service_edit.setText(config.service_name)
        self.user_edit.setText(config.user)
        self.password_edit.setText(config.password)
        self.schema_edit.setText(config.schema or "")
        self.thick_check.setChecked(config.thick)
        self.client_dir_edit.setText(config.client_lib_dir or "")

    def validate(self) -> str | None:
        """返回错误信息；通过校验返回 None。"""
        config = self.get_config()
        if not config.host:
            return "请填写服务器地址"
        if not config.user:
            return "请填写用户名"
        if not config.password:
            return "请填写密码"
        return None

    def _test_connection(self) -> None:
        error = self.validate()
        if error:
            QMessageBox.warning(self, "参数不完整", error)
            return
        self.test_btn.setEnabled(False)
        self.status_label.setText("连接测试中...")
        self._worker = TestConnWorker(self.get_config())
        self._worker.ok.connect(self._on_test_ok)
        self._worker.failed.connect(self._on_test_failed)
        self._worker.start()

    def _on_test_ok(self, version: str) -> None:
        self.test_btn.setEnabled(True)
        self.status_label.setText(f"连接成功，数据库版本 {version}")
        self.status_label.setStyleSheet(f"color: {theme.SUCCESS};")

    def _on_test_failed(self, message: str) -> None:
        self.test_btn.setEnabled(True)
        self.status_label.setText("连接失败")
        self.status_label.setStyleSheet(f"color: {theme.DANGER};")
        QMessageBox.critical(self, "连接失败", message)
