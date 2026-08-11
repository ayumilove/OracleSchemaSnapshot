"""GUI 包：PyQt6 桌面界面入口。"""

from __future__ import annotations

import sys
import traceback


def _install_except_hook() -> None:
    """未捕获异常弹窗显示后再退出，避免程序无声闪退。"""

    def _hook(exc_type, exc_value, exc_tb) -> None:
        text = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        try:
            from PyQt6.QtWidgets import QMessageBox

            QMessageBox.critical(None, "程序错误", f"发生未处理的异常:\n\n{text[:2000]}")
        except Exception:  # 弹窗失败也不能吞掉异常信息
            print(text, file=sys.stderr)
        sys.__excepthook__(exc_type, exc_value, exc_tb)

    sys.excepthook = _hook


def run_gui() -> None:
    """启动图形界面主窗口（阻塞至窗口关闭）。"""
    from PyQt6.QtWidgets import QApplication

    from dbsnapshot.gui.main_window import MainWindow
    from dbsnapshot.gui.theme import apply_theme

    _install_except_hook()
    app = QApplication(sys.argv)
    app.setApplicationName("Oracle Schema Snapshot Tool")
    app.setOrganizationName("DBSnapshot")
    apply_theme(app)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())
