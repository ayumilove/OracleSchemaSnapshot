"""商务风格主题：统一颜色令牌与全局 QSS。

设计语言：经典数据库工具（Toad / Navicat 一脉）的浅色商务风。
冷调蓝灰中性色 + 单一商务蓝主色；语义色固定：
绿=新增/成功、琥珀=修改/警告、红=删除/破坏性风险。
"""

from __future__ import annotations

import tempfile
from pathlib import Path
from string import Template

from PyQt6.QtGui import QColor, QFont
from PyQt6.QtWidgets import QApplication, QLabel

# ---- 颜色令牌（中性色向品牌蓝灰微染色，不使用纯黑纯白）----
WINDOW_BG = "#ECEFF4"      # 窗口底色
PANEL_BG = "#FFFFFF"       # 面板/输入区
PANEL_ALT = "#F5F7FA"      # 次级面板/表头/斑马纹
BORDER = "#D8DFE8"         # 弱边框
BORDER_STRONG = "#B7C2D0"  # 输入控件边框
TEXT = "#233042"           # 正文
TEXT_MUTED = "#5D6B7F"     # 次级文字
ACCENT = "#1D5AA8"         # 商务蓝主色
ACCENT_HOVER = "#2B6CC0"
ACCENT_PRESSED = "#174A8C"
ACCENT_SOFT = "#E9F1FB"    # 选中/悬停浅底
SUCCESS = "#1B7F3D"        # 新增/成功
WARNING = "#B45309"        # 修改/警告
DANGER = "#C0261F"         # 删除/破坏性

UI_FONT = "Microsoft YaHei UI"
MONO_FONT = "Consolas"


def qcolor(token: str) -> QColor:
    return QColor(token)


def ui_font(size: int = 9) -> QFont:
    return QFont(UI_FONT, size)


def mono_font(size: int = 10) -> QFont:
    return QFont(MONO_FONT, size)


def section_label(text: str) -> QLabel:
    """小节标题标签（加粗、略大）。"""
    label = QLabel(text)
    label.setProperty("role", "section")
    return label


def muted_label(text: str) -> QLabel:
    label = QLabel(text)
    label.setProperty("role", "muted")
    return label


_CHECK_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16">'
    '<path d="M3 8.5 L6.5 12 L13 4.5" stroke="#FDFEFF" stroke-width="2.4" '
    'fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg>'
)


def _asset_url(name: str, content: str) -> str:
    """主题资源写入临时目录，供 QSS url() 引用（打包环境下也可用）。"""
    directory = Path(tempfile.gettempdir()) / "dbsnapshot_theme"
    directory.mkdir(exist_ok=True)
    path = directory / name
    if not path.exists():
        path.write_text(content, encoding="utf-8")
    return path.as_posix()


_QSS_TEMPLATE = Template("""
QMainWindow, QDialog { background-color: $WINDOW_BG; }
QWidget { color: $TEXT; }
QLabel { background: transparent; }
QLabel[role="section"] { font-weight: bold; font-size: 10pt; }
QLabel[role="muted"] { color: $TEXT_MUTED; }
QLabel[role="danger"] { color: $DANGER; }

/* 分组面板 */
QGroupBox {
    background-color: $PANEL_BG;
    border: 1px solid $BORDER; border-radius: 4px;
    margin-top: 12px; padding: 16px 12px 12px 12px;
    font-weight: bold;
}
QGroupBox::title {
    subcontrol-origin: margin; subcontrol-position: top left;
    left: 10px; padding: 0px 5px; color: $ACCENT;
}

/* 按钮：默认白底描边，主操作蓝底，禁用降饱和 */
QPushButton {
    background-color: $PANEL_BG; border: 1px solid $BORDER_STRONG;
    border-radius: 3px; padding: 5px 16px; min-height: 18px;
}
QPushButton:hover { border-color: $ACCENT; color: $ACCENT; }
QPushButton:pressed { background-color: $PANEL_ALT; }
QPushButton:disabled {
    background-color: $PANEL_ALT; color: $TEXT_MUTED; border-color: $BORDER;
}
QPushButton[role="primary"] {
    background-color: $ACCENT; border-color: $ACCENT;
    color: #FDFEFF; font-weight: bold;
}
QPushButton[role="primary"]:hover {
    background-color: $ACCENT_HOVER; border-color: $ACCENT_HOVER; color: #FDFEFF;
}
QPushButton[role="primary"]:pressed { background-color: $ACCENT_PRESSED; }
QPushButton[role="primary"]:disabled {
    background-color: $BORDER_STRONG; border-color: $BORDER_STRONG; color: $PANEL_BG;
}

/* 输入控件 */
QLineEdit, QSpinBox, QComboBox, QTextEdit, QTextBrowser, QTreeWidget {
    background-color: $PANEL_BG;
    border: 1px solid $BORDER_STRONG; border-radius: 3px;
}
QLineEdit, QSpinBox, QComboBox {
    padding: 4px 6px;
    selection-background-color: $ACCENT_SOFT; selection-color: $TEXT;
}
QLineEdit:focus, QSpinBox:focus, QComboBox:focus { border-color: $ACCENT; }
QLineEdit:disabled, QSpinBox:disabled, QComboBox:disabled {
    background-color: $PANEL_ALT; color: $TEXT_MUTED;
}
QComboBox::drop-down { border: none; width: 22px; }
QComboBox::down-arrow {
    width: 0; height: 0;
    border-left: 4px solid transparent; border-right: 4px solid transparent;
    border-top: 5px solid $TEXT_MUTED;
}
QComboBox QAbstractItemView {
    background-color: $PANEL_BG; border: 1px solid $BORDER_STRONG;
    selection-background-color: $ACCENT_SOFT; selection-color: $TEXT;
}

/* 复选框：选中为商务蓝底白勾 */
QCheckBox { spacing: 7px; background: transparent; }
QCheckBox::indicator {
    width: 15px; height: 15px;
    border: 1px solid $BORDER_STRONG; border-radius: 2px;
    background-color: $PANEL_BG;
}
QCheckBox::indicator:hover { border-color: $ACCENT; }
QCheckBox::indicator:checked {
    background-color: $ACCENT; border-color: $ACCENT;
    image: url($CHECK_IMAGE);
}

/* 页签：下划线高亮 */
QTabWidget::pane {
    border: 1px solid $BORDER; background-color: $PANEL_BG; top: -1px;
}
QTabBar { background: transparent; }
QTabBar::tab {
    background-color: transparent; color: $TEXT_MUTED;
    padding: 9px 22px; border: none;
    border-bottom: 2px solid transparent; font-size: 10pt;
}
QTabBar::tab:selected {
    color: $ACCENT; font-weight: bold;
    border-bottom: 2px solid $ACCENT; background-color: $PANEL_BG;
}
QTabBar::tab:hover:!selected { color: $TEXT; }

/* 差异树与表头 */
QTreeWidget { alternate-background-color: $PANEL_ALT; }
QTreeWidget::item { padding: 3px 4px; }
QTreeWidget::item:selected { background-color: $ACCENT_SOFT; color: $TEXT; }
QHeaderView::section {
    background-color: $PANEL_ALT; color: $TEXT_MUTED; font-weight: bold;
    padding: 5px 8px; border: none;
    border-right: 1px solid $BORDER; border-bottom: 1px solid $BORDER_STRONG;
}

/* 文本区（日志 / SQL 预览）*/
QTextEdit, QTextBrowser { padding: 6px; }

/* 状态栏 */
QStatusBar {
    background-color: $PANEL_ALT; border-top: 1px solid $BORDER;
    color: $TEXT_MUTED;
}
QStatusBar QLabel { color: $TEXT_MUTED; }

/* 滚动条：细条、悬停加深 */
QScrollBar:vertical { background: transparent; width: 10px; margin: 0; }
QScrollBar::handle:vertical {
    background: $BORDER_STRONG; border-radius: 4px; min-height: 30px;
}
QScrollBar::handle:vertical:hover { background: $TEXT_MUTED; }
QScrollBar:horizontal { background: transparent; height: 10px; margin: 0; }
QScrollBar::handle:horizontal {
    background: $BORDER_STRONG; border-radius: 4px; min-width: 30px;
}
QScrollBar::handle:horizontal:hover { background: $TEXT_MUTED; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }

QToolTip {
    background-color: $TEXT; color: $PANEL_BG;
    border: none; padding: 4px 8px;
}
""")


def apply_theme(app: QApplication) -> None:
    """应用 Fusion 风格 + 全局字体 + 主题样式表。"""
    app.setStyle("Fusion")
    app.setFont(ui_font())
    qss = _QSS_TEMPLATE.safe_substitute(
        WINDOW_BG=WINDOW_BG, PANEL_BG=PANEL_BG, PANEL_ALT=PANEL_ALT,
        BORDER=BORDER, BORDER_STRONG=BORDER_STRONG,
        TEXT=TEXT, TEXT_MUTED=TEXT_MUTED,
        ACCENT=ACCENT, ACCENT_HOVER=ACCENT_HOVER, ACCENT_PRESSED=ACCENT_PRESSED,
        ACCENT_SOFT=ACCENT_SOFT, DANGER=DANGER,
        CHECK_IMAGE=_asset_url("check.svg", _CHECK_SVG),
    )
    app.setStyleSheet(qss)
