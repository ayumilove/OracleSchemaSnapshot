"""Excel 导出测试。"""

from openpyxl import load_workbook

from dbsnapshot.diff.engine import compare_schemas
from dbsnapshot.diff.excel_export import export_report_excel


def test_export_excel(source_schema, target_schema, tmp_path):
    report = compare_schemas(source_schema, target_schema, "标准版", "客户库")
    out = tmp_path / "diff.xlsx"
    export_report_excel(report, out)
    assert out.exists()

    wb = load_workbook(out)
    assert wb.sheetnames == ["差异汇总", "差异明细"]

    detail = wb["差异明细"]
    header = [c.value for c in detail[1]]
    assert header == ["操作", "对象类型", "对象名", "详情"]
    names = [row[2].value for row in detail.iter_rows(min_row=2)]
    assert "TEST_TABLE" in names
    # 操作列语义值合法
    actions = {row[0].value for row in detail.iter_rows(min_row=2)}
    assert actions <= {"新增", "修改", "删除"}

    summary = wb["差异汇总"]
    assert summary["A1"].value == "Oracle Schema 差异报告"
    texts = [c.value for row in summary.iter_rows() for c in row]
    assert any(isinstance(t, str) and t.startswith("TABLE") for t in texts)
