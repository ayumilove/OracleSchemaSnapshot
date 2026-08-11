"""差异模型定义。

对比语义：compare(source, target)
    source  = 期望状态（如标准版快照）
    target  = 当前状态（如客户库）
生成的升级 SQL 使 target 趋近 source。
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any

from dbsnapshot.models.schema import (
    Column,
    Constraint,
    Index,
    PlsqlObject,
    Sequence,
    Table,
    View,
)


class ChangeAction(str, Enum):
    ADD = "add"       # source 有、target 无 → 需在 target 新建
    DROP = "drop"     # target 有、source 无 → 需删除（默认不生成 SQL）
    MODIFY = "modify"  # 双方都有但定义不同 → 需修改


# 差异输出顺序（也是升级脚本分节顺序）
OBJECT_TYPE_ORDER = (
    "TABLE", "COLUMN", "INDEX", "CONSTRAINT", "SEQUENCE", "VIEW",
    "FUNCTION", "PROCEDURE", "PACKAGE", "PACKAGE BODY", "TRIGGER",
)

# 对象类型中文名（升级脚本分节 / Excel 导出共用）
TYPE_LABEL = {
    "TABLE": "表", "COLUMN": "字段", "INDEX": "索引", "CONSTRAINT": "约束",
    "SEQUENCE": "序列", "VIEW": "视图", "FUNCTION": "函数",
    "PROCEDURE": "存储过程", "PACKAGE": "包", "PACKAGE BODY": "包体",
    "TRIGGER": "触发器",
}

# JSON 报告对象反序列化映射
_DESERIALIZE_MAP: dict[str, type] = {
    "Table": Table,
    "Column": Column,
    "Index": Index,
    "Constraint": Constraint,
    "Sequence": Sequence,
    "View": View,
    "PlsqlObject": PlsqlObject,
}


def _serialize_obj(obj: Any) -> dict | None:
    """将模型对象序列化为带类型标记的字典，供报告 JSON 携带。"""
    if obj is None:
        return None
    if isinstance(obj, Column):
        return {"__type__": "Column", **asdict(obj)}
    if hasattr(obj, "to_dict"):
        return {"__type__": obj.__class__.__name__, **obj.to_dict()}
    return None


def _deserialize_obj(d: dict | None) -> Any:
    if not d:
        return None
    cls = _DESERIALIZE_MAP.get(d.get("__type__", ""))
    if cls is None:
        return None
    payload = {k: v for k, v in d.items() if k != "__type__"}
    return cls.from_dict(payload)


@dataclass
class ObjectChange:
    object_type: str
    name: str  # COLUMN 类型为 "表名.列名"，其他为对象名
    action: ChangeAction
    detail: dict = field(default_factory=dict)  # MODIFY 时为逐字段变化 {字段: {from, to}}
    source_obj: Any = None  # source 侧对象（ADD/MODIFY 时生成 SQL 的依据）
    target_obj: Any = None  # target 侧对象（DROP/MODIFY 时的现状）

    def display_name(self) -> str:
        return self.name

    def to_dict(self) -> dict:
        """JSON 报告序列化：携带对象快照，保证报告可独立生成 SQL。"""
        return {
            "object_type": self.object_type,
            "name": self.name,
            "action": self.action.value,
            "detail": self.detail,
            "source_obj": _serialize_obj(self.source_obj),
            "target_obj": _serialize_obj(self.target_obj),
        }


@dataclass
class DiffReport:
    source_label: str
    target_label: str
    changes: list[ObjectChange] = field(default_factory=list)
    created_at: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))
    source_schema: str = ""  # 两侧 Schema 同名时，SQL 生成可加属主前缀
    target_schema: str = ""

    def by_action(self, action: ChangeAction) -> list[ObjectChange]:
        return [c for c in self.changes if c.action == action]

    def by_type(self, object_type: str) -> list[ObjectChange]:
        return [c for c in self.changes if c.object_type == object_type]

    def summary(self) -> dict[str, int]:
        return {a.value: len(self.by_action(a)) for a in ChangeAction}

    def to_json_dict(self) -> dict:
        return {
            "source_label": self.source_label,
            "target_label": self.target_label,
            "created_at": self.created_at,
            "source_schema": self.source_schema,
            "target_schema": self.target_schema,
            "summary": self.summary(),
            "changes": [c.to_dict() for c in self.changes],
        }

    @classmethod
    def from_json_dict(cls, d: dict) -> DiffReport:
        report = cls(source_label=d["source_label"], target_label=d["target_label"],
                     created_at=d.get("created_at", ""),
                     source_schema=d.get("source_schema", ""),
                     target_schema=d.get("target_schema", ""))
        report.changes = [
            ObjectChange(
                object_type=c["object_type"],
                name=c["name"],
                action=ChangeAction(c["action"]),
                detail=c.get("detail", {}),
                source_obj=_deserialize_obj(c.get("source_obj")),
                target_obj=_deserialize_obj(c.get("target_obj")),
            )
            for c in d.get("changes", [])
        ]
        return report
