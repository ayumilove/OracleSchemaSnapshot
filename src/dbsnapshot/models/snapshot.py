"""快照顶层模型：元数据 + Schema 结构。"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime

from dbsnapshot import SNAPSHOT_FORMAT_VERSION, __version__
from dbsnapshot.models.schema import (
    Constraint,
    Index,
    PlsqlObject,
    SchemaModel,
    Sequence,
    Table,
    View,
)


@dataclass
class SnapshotMeta:
    schema: str
    format_version: int = SNAPSHOT_FORMAT_VERSION
    tool_version: str = __version__
    db_version: str = ""
    host: str = ""
    service_name: str = ""
    created_at: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> SnapshotMeta:
        return cls(
            schema=d["schema"],
            format_version=d.get("format_version", 1),
            tool_version=d.get("tool_version", ""),
            db_version=d.get("db_version", ""),
            host=d.get("host", ""),
            service_name=d.get("service_name", ""),
            created_at=d.get("created_at", ""),
        )


@dataclass
class SnapshotData:
    meta: SnapshotMeta
    model: SchemaModel

    @classmethod
    def from_model(
        cls, model: SchemaModel, db_version: str = "", host: str = "", service_name: str = ""
    ) -> SnapshotData:
        meta = SnapshotMeta(
            schema=model.schema, db_version=db_version, host=host, service_name=service_name
        )
        return cls(meta=meta, model=model)

    # ---------- JSON 序列化（快照文件落盘格式） ----------

    def to_json_dict(self) -> dict:
        """拆分为各 JSON 文件对应的字典结构。"""
        m = self.model
        return {
            "database": self.meta.to_dict(),
            "tables": [t.to_dict() for t in m.tables],
            "columns": [
                {"table": t.name, **c.__dict__} for t in m.tables for c in t.columns
            ],
            "indexes": [i.to_dict() for i in m.indexes],
            "constraints": [c.to_dict() for c in m.constraints],
            "sequences": [s.to_dict() for s in m.sequences],
            "views": [v.to_dict() for v in m.views],
            "triggers": [
                p.to_dict() for p in m.plsql if p.type == "TRIGGER"
            ],
        }

    @classmethod
    def from_json_dict(cls, data: dict) -> SnapshotData:
        """从各 JSON 文件字典结构还原。PL/SQL 源码需另行注入。"""
        meta = SnapshotMeta.from_dict(data["database"])
        tables = [Table.from_dict(d) for d in data.get("tables", [])]
        model = SchemaModel(
            schema=meta.schema,
            tables=tables,
            indexes=[Index.from_dict(d) for d in data.get("indexes", [])],
            constraints=[Constraint.from_dict(d) for d in data.get("constraints", [])],
            sequences=[Sequence.from_dict(d) for d in data.get("sequences", [])],
            views=[View.from_dict(d) for d in data.get("views", [])],
            plsql=[PlsqlObject.from_dict(d) for d in data.get("triggers", [])],
        )
        return cls(meta=meta, model=model)
