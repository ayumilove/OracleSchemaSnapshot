"""测试夹具：构造两个带已知差异的 Schema 模型。

source = 标准版（期望状态），target = 客户库（当前状态）
已知差异：
    ADD    TABLE      TEST_TABLE
    DROP   TABLE      OLD_LOG
    ADD    COLUMN     BPB.FLAG
    MODIFY COLUMN     BPB.BPBH   VARCHAR2(20) -> VARCHAR2(50)
    MODIFY COLUMN     CUST.REMARK VARCHAR2(100) -> VARCHAR2(30)（缩短，破坏性）
    ADD    INDEX      IDX_BPB_BPBH
    ADD    CONSTRAINT TEST_TABLE.PK_TEST_TABLE
    MODIFY CONSTRAINT CUST.PK_CUST    （仅名称不同 SYS_C007001 -> PK_CUST）
    ADD    CONSTRAINT CUST.CK_CUST_REMARK（CHECK 条件不同）
    DROP   CONSTRAINT CUST.SYS_C0099999
    MODIFY SEQUENCE   SEQ_ORDER
    MODIFY VIEW       V_SUM
    MODIFY FUNCTION   F_GET_PRICE
    ADD    PROCEDURE  SP_ORDER
    （NOT NULL 型 CHECK 约束 SYS_C0071583/SYS_C0070999 应被忽略，不产生差异）
"""

from __future__ import annotations

import pytest

from dbsnapshot.models.schema import (
    Column,
    Constraint,
    Index,
    IndexColumn,
    PlsqlObject,
    SchemaModel,
    Sequence,
    Table,
    View,
)


def _col(name: str, data_type: str = "VARCHAR2", length: int | None = 50,
         precision: int | None = None, scale: int | None = None,
         nullable: bool = True, default: str | None = None,
         comment: str | None = None) -> Column:
    return Column(name=name, data_type=data_type, length=length, precision=precision,
                  scale=scale, nullable=nullable, default_value=default, comment=comment)


def _source_bpb() -> Table:
    return Table(
        name="BPB", comment="报价表", tablespace="USERS",
        columns=[
            _col("BPBH", length=50),
            _col("BPRQ", data_type="DATE", length=None),
            _col("FLAG", length=1, default="'N'"),
            _col("AMOUNT", data_type="NUMBER", length=None, precision=10, scale=2),
        ],
    )


def _target_bpb() -> Table:
    return Table(
        name="BPB", comment="报价表", tablespace="USERS",
        columns=[
            _col("BPBH", length=20),  # 长度差异
            _col("BPRQ", data_type="DATE", length=None),
            # 缺少 FLAG 列
            _col("AMOUNT", data_type="NUMBER", length=None, precision=10, scale=2),
        ],
    )


@pytest.fixture
def source_schema() -> SchemaModel:
    return SchemaModel(
        schema="ERP",
        tables=[
            _source_bpb(),
            Table(name="CUST", columns=[
                _col("ID", "NUMBER", length=None, precision=10, nullable=False),
                _col("REMARK", length=30),  # 比客户库短 → 破坏性修改
            ]),
            Table(name="TEST_TABLE", comment="测试表", tablespace="USERS", columns=[
                _col("ID", "NUMBER", length=None, precision=None, nullable=False,
                     comment="主键"),
            ]),
        ],
        indexes=[
            Index(name="IDX_BPB_BPBH", table_name="BPB", uniqueness="NONUNIQUE",
                  columns=[IndexColumn(name="BPBH", position=1)]),
            # PK_CUST 的附属唯一索引（系统生成名），应被忽略
            Index(name="SYS_C0012345", table_name="CUST", uniqueness="UNIQUE",
                  columns=[IndexColumn(name="ID", position=1)]),
            # PK_TEST_TABLE 的附属唯一索引（用户命名），应随新建表成套输出
            Index(name="IDX_TEST_TABLE_PK", table_name="TEST_TABLE", uniqueness="UNIQUE",
                  columns=[IndexColumn(name="ID", position=1)]),
            # LOB 内部索引残留（无列），应被忽略
            Index(name="SYS_IL0000131284C00018$$", table_name="CUST",
                  uniqueness="UNIQUE", columns=[]),
        ],
        constraints=[
            Constraint(name="PK_TEST_TABLE", table_name="TEST_TABLE", type="P",
                       columns=["ID"]),
            Constraint(name="PK_CUST", table_name="CUST", type="P", columns=["ID"]),
            Constraint(name="CK_CUST_REMARK", table_name="CUST", type="C",
                       search_condition="LENGTH(REMARK) <= 30"),
            Constraint(name="SYS_C0071583", table_name="BPB", type="C",
                       search_condition='"BPBH" IS NOT NULL'),  # NOT NULL 型，应被忽略
        ],
        sequences=[
            Sequence(name="SEQ_ORDER", min_value=1, max_value=9999999999999999999999999999,
                     increment_by=1, cache_size=20, cycle=False),
        ],
        views=[
            View(name="V_SUM", text="SELECT BPBH, AMOUNT FROM BPB"),
        ],
        plsql=[
            PlsqlObject(name="F_GET_PRICE", type="FUNCTION",
                        source="FUNCTION F_GET_PRICE(p_id NUMBER) RETURN NUMBER AS\n"
                               "BEGIN\n  RETURN p_id * 2;\nEND;\n"),
            PlsqlObject(name="SP_ORDER", type="PROCEDURE",
                        source="PROCEDURE SP_ORDER AS\nBEGIN\n  NULL;\nEND;\n"),
        ],
    )


@pytest.fixture
def target_schema() -> SchemaModel:
    return SchemaModel(
        schema="ERP",
        tables=[
            _target_bpb(),
            Table(name="CUST", columns=[
                _col("ID", "NUMBER", length=None, precision=10, nullable=False),
                _col("REMARK", length=100),
            ]),
            Table(name="OLD_LOG", columns=[_col("MSG", length=200)]),  # 标准版已删除
        ],
        indexes=[
            # SYS_C007001 主键的附属唯一索引（名称与标准版不同），应被忽略
            Index(name="SYS_C0054321", table_name="CUST", uniqueness="UNIQUE",
                  columns=[IndexColumn(name="ID", position=1)]),
        ],
        constraints=[
            Constraint(name="SYS_C007001", table_name="CUST", type="P",
                       columns=["ID"]),  # 与 PK_CUST 同一逻辑主键，仅名称不同
            Constraint(name="SYS_C0099999", table_name="CUST", type="C",
                       search_condition="LENGTH(REMARK)<=100"),  # 条件不同 → 删除
            Constraint(name="SYS_C0070999", table_name="BPB", type="C",
                       search_condition='"BPBH" IS NOT NULL'),
        ],
        sequences=[
            Sequence(name="SEQ_ORDER", min_value=1, max_value=9999999999999999999999999999,
                     increment_by=5, cache_size=20, cycle=False),
        ],
        views=[
            View(name="V_SUM", text="SELECT BPBH FROM BPB"),
        ],
        plsql=[
            PlsqlObject(name="F_GET_PRICE", type="FUNCTION",
                        source="FUNCTION F_GET_PRICE(p_id NUMBER) RETURN NUMBER AS\n"
                               "BEGIN\n  RETURN p_id;\nEND;\n"),
        ],
    )
