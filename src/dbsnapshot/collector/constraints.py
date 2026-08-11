"""CONSTRAINT 采集（DBA_CONSTRAINTS / DBA_CONS_COLUMNS）。"""

from __future__ import annotations

from dbsnapshot.collector.base import QueryContext, bin_filter
from dbsnapshot.log import get_logger
from dbsnapshot.models.schema import Constraint

logger = get_logger(__name__)


def collect_constraints(ctx: QueryContext) -> list[Constraint]:
    oc = ctx.owner_condition

    rows = ctx.query(f"""
        SELECT CONSTRAINT_NAME, TABLE_NAME, CONSTRAINT_TYPE, R_CONSTRAINT_NAME,
               SEARCH_CONDITION, STATUS
        FROM {ctx.view("CONSTRAINTS")}
        WHERE {oc} AND CONSTRAINT_TYPE IN ('P', 'U', 'R', 'C')
          AND {bin_filter("TABLE_NAME")} AND {bin_filter("CONSTRAINT_NAME")}
        ORDER BY TABLE_NAME, CONSTRAINT_NAME
    """)

    col_rows = ctx.query(f"""
        SELECT CONSTRAINT_NAME, COLUMN_NAME, POSITION
        FROM {ctx.view("CONS_COLUMNS")}
        WHERE {oc}
        ORDER BY CONSTRAINT_NAME, POSITION
    """)
    cols_by_cons: dict[str, list[str]] = {}
    for r in col_rows:
        cols_by_cons.setdefault(r[0], []).append(r[1])

    # 外键引用列：通过 R_CONSTRAINT_NAME 反查
    cons_by_name: dict[str, tuple[str, list[str]]] = {}

    constraints: list[Constraint] = []
    for r in rows:
        name, table_name, cons_type = r[0], r[1], r[2]
        search_condition = r[4].strip() if r[4] is not None else None
        cons = Constraint(
            name=name,
            table_name=table_name,
            type=cons_type,
            columns=cols_by_cons.get(name, []),
            search_condition=search_condition,
            status=r[5],
        )
        constraints.append(cons)
        cons_by_name[name] = (table_name, cons.columns)

    # 第二遍填充外键引用信息
    for row, cons in zip(rows, constraints):
        r_cons_name = row[3]
        if cons.type == "R" and r_cons_name and r_cons_name in cons_by_name:
            ref_table, ref_cols = cons_by_name[r_cons_name]
            cons.ref_table = ref_table
            cons.ref_columns = ref_cols

    logger.info("采集约束 %d 个", len(constraints))
    return constraints
