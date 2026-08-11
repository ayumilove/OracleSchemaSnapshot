"""差异对比引擎测试。"""

from dbsnapshot.diff.engine import compare_schemas, normalize_plsql_source
from dbsnapshot.diff.models import ChangeAction


def _find(report, object_type, name, action):
    return [
        c for c in report.changes
        if c.object_type == object_type and c.name == name and c.action == action
    ]


def test_summary_counts(source_schema, target_schema):
    report = compare_schemas(source_schema, target_schema, "标准版", "客户库")
    summary = report.summary()
    # ADD: TEST_TABLE, BPB.FLAG, IDX_BPB_BPBH, IDX_TEST_TABLE_PK,
    #      TEST_TABLE.PK_TEST_TABLE, CUST.CK_CUST_REMARK, SP_ORDER = 7
    # MODIFY: BPB.BPBH, CUST.REMARK, SEQ_ORDER, V_SUM, F_GET_PRICE,
    #         CUST.PK_CUST(仅重命名) = 6
    # DROP: OLD_LOG, CUST.SYS_C0099999 = 2
    assert summary == {"add": 7, "drop": 2, "modify": 6}


def test_add_and_drop_table(source_schema, target_schema):
    report = compare_schemas(source_schema, target_schema)
    assert _find(report, "TABLE", "TEST_TABLE", ChangeAction.ADD)
    assert _find(report, "TABLE", "OLD_LOG", ChangeAction.DROP)
    # BPB / CUST 表本身无表级差异
    assert not _find(report, "TABLE", "BPB", ChangeAction.MODIFY)


def test_column_changes(source_schema, target_schema):
    report = compare_schemas(source_schema, target_schema)

    add_flag = _find(report, "COLUMN", "BPB.FLAG", ChangeAction.ADD)
    assert add_flag and add_flag[0].source_obj.default_value == "'N'"

    modify_bpbh = _find(report, "COLUMN", "BPB.BPBH", ChangeAction.MODIFY)
    assert modify_bpbh
    assert modify_bpbh[0].detail == {"length": {"from": 20, "to": 50}}

    modify_remark = _find(report, "COLUMN", "CUST.REMARK", ChangeAction.MODIFY)
    assert modify_remark
    assert modify_remark[0].detail["length"] == {"from": 100, "to": 30}


def test_index_sequence_view_plsql(source_schema, target_schema):
    report = compare_schemas(source_schema, target_schema)
    assert _find(report, "INDEX", "IDX_BPB_BPBH", ChangeAction.ADD)
    assert _find(report, "CONSTRAINT", "TEST_TABLE.PK_TEST_TABLE", ChangeAction.ADD)
    seq = _find(report, "SEQUENCE", "SEQ_ORDER", ChangeAction.MODIFY)
    assert seq and seq[0].detail == {"increment_by": {"from": 5, "to": 1}}
    assert _find(report, "VIEW", "V_SUM", ChangeAction.MODIFY)
    assert _find(report, "FUNCTION", "F_GET_PRICE", ChangeAction.MODIFY)
    assert _find(report, "PROCEDURE", "SP_ORDER", ChangeAction.ADD)


def test_system_indexes_ignored(source_schema, target_schema):
    """约束附属唯一索引（SYS_Cxxxxx）与 LOB 索引不参与对比。"""
    report = compare_schemas(source_schema, target_schema)
    index_changes = [c for c in report.changes if c.object_type == "INDEX"]
    # 仅保留真正的用户索引差异（系统名附属索引与 LOB 索引被排除）
    assert sorted(c.name for c in index_changes) == ["IDX_BPB_BPBH", "IDX_TEST_TABLE_PK"]


def test_constraint_logical_matching(source_schema, target_schema):
    """约束按逻辑定义匹配，避免 SYS_Cxxxxx 系统名差异造成误报。"""
    report = compare_schemas(source_schema, target_schema)

    # 同一逻辑主键仅名称不同 → 重命名提示，而非 新增+删除
    rename = _find(report, "CONSTRAINT", "CUST.PK_CUST", ChangeAction.MODIFY)
    assert rename and rename[0].detail == {"name": {"from": "SYS_C007001", "to": "PK_CUST"}}
    assert not _find(report, "CONSTRAINT", "CUST.SYS_C007001", ChangeAction.DROP)

    # CHECK 条件不同 → 真正的新增 + 删除
    assert _find(report, "CONSTRAINT", "CUST.CK_CUST_REMARK", ChangeAction.ADD)
    assert _find(report, "CONSTRAINT", "CUST.SYS_C0099999", ChangeAction.DROP)

    # NOT NULL 型 CHECK 约束由列 nullable 对比覆盖，不应出现在差异中
    assert not [c for c in report.changes
                if c.object_type == "CONSTRAINT" and "SYS_C0071583" in c.name]
    assert not [c for c in report.changes
                if c.object_type == "CONSTRAINT" and "SYS_C0070999" in c.name]


def test_plsql_whitespace_no_false_positive(source_schema, target_schema):
    """仅空白差异不应报修改。"""
    target_schema.plsql[0].source = (
        "FUNCTION F_GET_PRICE(p_id NUMBER) RETURN NUMBER AS   \n"
        "BEGIN\n  RETURN p_id * 2;\n\nEND;\n"
    )
    report = compare_schemas(source_schema, target_schema)
    assert not _find(report, "FUNCTION", "F_GET_PRICE", ChangeAction.MODIFY)


def test_normalize_plsql_source():
    raw = "\n\nFUNCTION X AS   \nBEGIN\n\n\n  NULL;\nEND;\n\n"
    assert normalize_plsql_source(raw) == "FUNCTION X AS\nBEGIN\n  NULL;\nEND;"


def test_report_json_roundtrip(source_schema, target_schema):
    report = compare_schemas(source_schema, target_schema, "A", "B")
    restored = type(report).from_json_dict(report.to_json_dict())
    assert restored.summary() == report.summary()
    # Schema 信息可还原（供 SQL 生成加属主前缀）
    assert restored.source_schema == "ERP" and restored.target_schema == "ERP"
    # 对象信息可还原（供 generate 独立生成 SQL）
    add_table = _find(restored, "TABLE", "TEST_TABLE", ChangeAction.ADD)[0]
    assert add_table.source_obj.name == "TEST_TABLE"
    assert add_table.source_obj.columns[0].name == "ID"
