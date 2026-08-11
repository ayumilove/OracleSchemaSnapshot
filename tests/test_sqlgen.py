"""SQL 生成器测试。"""

from dbsnapshot.diff.engine import compare_schemas
from dbsnapshot.sqlgen.script import generate_upgrade_script


def test_safe_statements(source_schema, target_schema):
    report = compare_schemas(source_schema, target_schema, "标准版", "客户库")
    script = generate_upgrade_script(report)

    assert "CREATE TABLE ERP.TEST_TABLE" in script
    assert "ALTER TABLE ERP.BPB ADD FLAG VARCHAR2(1) DEFAULT 'N';" in script
    assert "ALTER TABLE ERP.BPB MODIFY BPBH VARCHAR2(50);" in script
    assert "CREATE INDEX ERP.IDX_BPB_BPBH ON ERP.BPB(BPBH);" in script
    assert "ALTER SEQUENCE ERP.SEQ_ORDER" in script
    assert "CREATE OR REPLACE VIEW ERP.V_SUM AS" in script
    assert "CREATE OR REPLACE FUNCTION ERP.F_GET_PRICE" in script
    assert "CREATE OR REPLACE PROCEDURE ERP.SP_ORDER" in script
    assert script.rstrip().endswith("/") or "\n/" in script


def test_new_table_toad_style(source_schema, target_schema):
    """新建表 Toad 风格：表/列注释 + 主键索引 + USING INDEX 约束成套输出。"""
    report = compare_schemas(source_schema, target_schema)
    script = generate_upgrade_script(report)

    # 默认不带 TABLESPACE（目标库无同名表空间会 ORA-00959）
    assert "TABLESPACE USERS" not in script
    assert "COMMENT ON TABLE ERP.TEST_TABLE IS '测试表';" in script
    assert "COMMENT ON COLUMN ERP.TEST_TABLE.ID IS '主键';" in script
    # 先建唯一索引，再挂主键约束
    assert "CREATE UNIQUE INDEX ERP.IDX_TEST_TABLE_PK ON ERP.TEST_TABLE(ID);" in script
    assert "CONSTRAINT PK_TEST_TABLE" in script
    assert "USING INDEX ERP.IDX_TEST_TABLE_PK" in script
    assert "ENABLE VALIDATE);" in script
    # 附属对象不再在独立分节重复输出
    assert script.count("CREATE UNIQUE INDEX ERP.IDX_TEST_TABLE_PK") == 1
    assert "ADD CONSTRAINT PK_TEST_TABLE" not in script


def test_section_headers_prominent(source_schema, target_schema):
    """分节标题：粗分隔线 + 类型中文名 + 变更计数。"""
    report = compare_schemas(source_schema, target_schema)
    script = generate_upgrade_script(report)
    assert "-- [TABLE] 表（" in script
    assert "-- [PROCEDURE] 存储过程（" in script
    assert "-- ============================================================" in script


def test_include_tablespace(source_schema, target_schema):
    """显式开启后建表带 TABLESPACE 子句。"""
    report = compare_schemas(source_schema, target_schema)
    script = generate_upgrade_script(report, include_tablespace=True)
    assert "TABLESPACE USERS;" in script


def test_drop_not_generated_by_default(source_schema, target_schema):
    report = compare_schemas(source_schema, target_schema)
    script = generate_upgrade_script(report)
    # DROP 语句只以注释形式出现
    assert "\nDROP TABLE ERP.OLD_LOG" not in script
    assert "-- DROP TABLE ERP.OLD_LOG CASCADE CONSTRAINTS;" in script


def test_include_drop(source_schema, target_schema):
    report = compare_schemas(source_schema, target_schema)
    script = generate_upgrade_script(report, include_drop=True)
    assert "\nDROP TABLE ERP.OLD_LOG CASCADE CONSTRAINTS;" in script


def test_constraint_rename_is_safe(source_schema, target_schema):
    """仅名称不同的约束不应生成 DROP/ADD，只输出提示注释。"""
    report = compare_schemas(source_schema, target_schema)
    script = generate_upgrade_script(report, include_drop=True)
    assert "逻辑约束已存在，仅名称不同（目标库: SYS_C007001）" in script
    assert "DROP CONSTRAINT SYS_C007001" not in script
    assert "ADD CONSTRAINT PK_CUST" not in script
    # CHECK 条件不同的约束仍正常生成
    assert "ADD CONSTRAINT CK_CUST_REMARK CHECK (LENGTH(REMARK) <= 30)" in script


def test_shrink_length_warning(source_schema, target_schema):
    report = compare_schemas(source_schema, target_schema)
    script = generate_upgrade_script(report)
    assert "CUST.REMARK 长度由 100 缩短为 30" in script
    assert "ALTER TABLE ERP.CUST MODIFY REMARK VARCHAR2(30);" in script


def test_owner_prefix_only_when_schema_matches(source_schema, target_schema):
    """两侧 Schema 异名时不加属主前缀（避免生成错误 SQL）。"""
    target_schema.schema = "OTHER"
    report = compare_schemas(source_schema, target_schema)
    script = generate_upgrade_script(report)
    assert "CREATE TABLE TEST_TABLE" in script
    assert "ERP.TEST_TABLE" not in script
    assert "Schema=ERP" in script and "Schema=OTHER" in script


def test_no_diff_script(source_schema):
    report = compare_schemas(source_schema, source_schema)
    script = generate_upgrade_script(report)
    assert "无差异，无需升级" in script
