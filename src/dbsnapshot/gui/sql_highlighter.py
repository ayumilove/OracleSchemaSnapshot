"""升级 SQL 预览的轻量语法高亮（QSyntaxHighlighter，无第三方依赖）。"""

from __future__ import annotations

import re

from PyQt6.QtGui import QColor, QFont, QSyntaxHighlighter, QTextCharFormat

from dbsnapshot.gui import theme

_KEYWORDS = {
    "CREATE", "TABLE", "ALTER", "DROP", "ADD", "MODIFY", "COLUMN", "CONSTRAINT",
    "PRIMARY", "KEY", "FOREIGN", "REFERENCES", "UNIQUE", "CHECK", "NOT", "NULL",
    "DEFAULT", "SEQUENCE", "VIEW", "INDEX", "ON", "OR", "REPLACE", "CASCADE",
    "CONSTRAINTS", "MINVALUE", "MAXVALUE", "INCREMENT", "BY", "CACHE", "NOCACHE",
    "CYCLE", "NOCYCLE", "AS", "BEGIN", "END", "FUNCTION", "PROCEDURE", "PACKAGE",
    "BODY", "TRIGGER", "RETURN", "IS", "RENAME", "TO", "COMMENT", "BITMAP",
}

_KEYWORD_RE = re.compile(r"\b[A-Za-z_]+\b")
_STRING_RE = re.compile(r"'(?:[^']|'')*'")
_NUMBER_RE = re.compile(r"\b\d+(?:\.\d+)?\b")


def _fmt(color: str, bold: bool = False, italic: bool = False) -> QTextCharFormat:
    fmt = QTextCharFormat()
    fmt.setForeground(QColor(color))
    if bold:
        fmt.setFontWeight(QFont.Weight.Bold)
    if italic:
        fmt.setFontItalic(True)
    return fmt


class SqlHighlighter(QSyntaxHighlighter):
    """SQL 高亮：关键字商务蓝、字符串暗红、数字琥珀、注释绿；风险提示红色加粗。"""

    def __init__(self, document) -> None:
        super().__init__(document)
        self._keyword_fmt = _fmt(theme.ACCENT, bold=True)
        self._string_fmt = _fmt("#A31515")
        self._number_fmt = _fmt(theme.WARNING)
        self._comment_fmt = _fmt("#107C10", italic=True)
        self._risk_fmt = _fmt(theme.DANGER, bold=True)
        self._tag_fmt = _fmt("#7A3E9D", bold=True)
        self._divider_fmt = _fmt(theme.ACCENT, bold=True)

    def highlightBlock(self, text: str) -> None:
        # 风险/警告注释整行红色加粗
        if text.lstrip().startswith("-- !!"):
            self.setFormat(0, len(text), self._risk_fmt)
            return
        # 分节粗分隔线（-- ====）商务蓝加粗
        if text.lstrip().startswith("-- =="):
            self.setFormat(0, len(text), self._divider_fmt)
            return
        # 分节标签注释（-- [TABLE] 等）紫色加粗
        if re.match(r"\s*-- \[", text):
            self.setFormat(0, len(text), self._tag_fmt)
            return

        # 注释起点（简化处理：不识别字符串内的 --）
        comment_pos = text.find("--")
        code_len = comment_pos if comment_pos >= 0 else len(text)

        for m in _STRING_RE.finditer(text):
            if m.start() >= code_len:
                break
            self.setFormat(m.start(), m.end() - m.start(), self._string_fmt)

        for m in _NUMBER_RE.finditer(text):
            if m.start() >= code_len:
                break
            self.setFormat(m.start(), m.end() - m.start(), self._number_fmt)

        for m in _KEYWORD_RE.finditer(text):
            if m.start() >= code_len:
                break
            word = m.group(0).upper()
            if word in _KEYWORDS:
                self.setFormat(m.start(), m.end() - m.start(), self._keyword_fmt)

        if comment_pos >= 0:
            self.setFormat(comment_pos, len(text) - comment_pos, self._comment_fmt)
