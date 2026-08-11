"""差异报告导出 Excel（.xlsx）：差异汇总 + 差异明细两个工作表。

语义配色与 GUI 差异树一致：绿=新增、琥珀=修改、红=删除。
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from dbsnapshot.diff.models import OBJECT_TYPE_ORDER, TYPE_LABEL, DiffReport

_ACTION_LABEL = {"add": "新增", "modify": "修改", "drop": "删除"}

# 商务蓝表头 + 语义浅色行底 / 深色文字
_HEADER_FILL = PatternFill("solid", fgColor="1D5AA8")
_HEADER_FONT = Font(bold=True, color="FDFEFF")
_TITLE_FONT = Font(bold=True, size=14, color="233042")
_LABEL_FONT = Font(bold=True, color="233042")
_ACTION_FILL = {
    "add": PatternFill("solid", fgColor="E3F2E8"),
    "modify": PatternFill("solid", fgColor="FBF0E1"),
    "drop": PatternFill("solid", fgColor="F9E5E3"),
}
_ACTION_FONT = {
    "add": Font(bold=True, color="1B7F3D"),
    "modify": Font(bold=True, color="B45309"),
    "drop": Font(bold=True, color="C0261F"),
}


def _write_header(ws, row: int, titles: list[str], widths: list[int]) -> None:
    for col, (title, width) in enumerate(zip(titles, widths), start=1):
        cell = ws.cell(row=row, column=col, value=title)
        cell.fill = _HEADER_FILL
        cell.font = _HEADER_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center")
        ws.column_dimensions[get_column_letter(col)].width = width
    ws.freeze_panes = ws.cell(row=row + 1, column=1)


def _fill_summary(ws, report: DiffReport) -> None:
    ws.sheet_view.showGridLines = False
    ws.column_dimensions["A"].width = 22
    ws.column_dimensions["B"].width = 60

    ws["A1"] = "Oracle Schema 差异报告"
    ws["A1"].font = _TITLE_FONT
    rows = [
        ("期望状态（Source）", f"{report.source_label}  Schema={report.source_schema or '-'}"),
        ("当前状态（Target）", f"{report.target_label}  Schema={report.target_schema or '-'}"),
        ("生成时间", datetime.now().isoformat(timespec="seconds")),
    ]
    for i, (label, value) in enumerate(rows, start=3):
        ws.cell(row=i, column=1, value=label).font = _LABEL_FONT
        ws.cell(row=i, column=2, value=value)

    header_row = len(rows) + 4
    _write_header(ws, header_row, ["对象类型", "新增", "修改", "删除", "小计"],
                  [22, 10, 10, 10, 10])
    row = header_row + 1
    total = {"add": 0, "modify": 0, "drop": 0}
    for otype in OBJECT_TYPE_ORDER:
        changes = report.by_type(otype)
        if not changes:
            continue
        counts = {"add": 0, "modify": 0, "drop": 0}
        for change in changes:
            counts[change.action.value] += 1
            total[change.action.value] += 1
        ws.cell(row=row, column=1, value=f"{otype} {TYPE_LABEL.get(otype, '')}")
        for col, key in enumerate(("add", "modify", "drop"), start=2):
            cell = ws.cell(row=row, column=col, value=counts[key] or "")
            if counts[key]:
                cell.font = _ACTION_FONT[key]
        ws.cell(row=row, column=5, value=len(changes)).font = _LABEL_FONT
        row += 1
    ws.cell(row=row, column=1, value="合计").font = _LABEL_FONT
    for col, key in enumerate(("add", "modify", "drop"), start=2):
        cell = ws.cell(row=row, column=col, value=total[key])
        cell.font = _ACTION_FONT[key]
    ws.cell(row=row, column=5, value=sum(total.values())).font = _LABEL_FONT


def _fill_detail(ws, report: DiffReport) -> None:
    _write_header(ws, 1, ["操作", "对象类型", "对象名", "详情"], [10, 26, 42, 90])
    row = 2
    for otype in OBJECT_TYPE_ORDER:
        for change in report.by_type(otype):
            action = change.action.value
            detail = ", ".join(
                f"{k}: {v['from']} → {v['to']}" if isinstance(v, dict) and "from" in v
                else f"{k}: {v}"
                for k, v in change.detail.items()
            )
            action_cell = ws.cell(row=row, column=1, value=_ACTION_LABEL[action])
            action_cell.fill = _ACTION_FILL[action]
            action_cell.font = _ACTION_FONT[action]
            action_cell.alignment = Alignment(horizontal="center")
            ws.cell(row=row, column=2, value=f"{otype} {TYPE_LABEL.get(otype, '')}")
            ws.cell(row=row, column=3, value=change.name)
            ws.cell(row=row, column=4, value=detail).alignment = Alignment(wrap_text=True)
            row += 1
    ws.auto_filter.ref = f"A1:D{max(row - 1, 1)}"


def export_report_excel(report: DiffReport, path: Path) -> Path:
    """将差异报告写入 .xlsx，返回文件路径。"""
    wb = Workbook()
    _fill_summary(wb.active, report)
    wb.active.title = "差异汇总"
    _fill_detail(wb.create_sheet("差异明细"), report)
    wb.save(path)
    return path
