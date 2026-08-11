"""Schema 对象数据模型（dataclass + JSON 序列化）。"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

# 字符类型：DDL 长度使用 CHAR_LENGTH
_CHAR_TYPES = {"VARCHAR2", "NVARCHAR2", "CHAR", "NCHAR"}


@dataclass
class Column:
    name: str
    data_type: str
    length: int | None = None  # 字符类型为字符长度，其他为字节长度
    precision: int | None = None
    scale: int | None = None
    nullable: bool = True
    default_value: str | None = None
    comment: str | None = None

    def type_ddl(self) -> str:
        """生成类型 DDL 片段，如 VARCHAR2(50)、NUMBER(10,2)。"""
        t = self.data_type.upper()
        if t in _CHAR_TYPES:
            return f"{t}({self.length})" if self.length else t
        if t in ("RAW", "LONG RAW"):
            return f"{t}({self.length})" if self.length else t
        if t == "NUMBER":
            if self.precision is None:
                return "NUMBER"
            if self.scale:
                return f"NUMBER({self.precision},{self.scale})"
            return f"NUMBER({self.precision})"
        if t == "FLOAT":
            return f"FLOAT({self.precision})" if self.precision else "FLOAT"
        # DATE / CLOB / BLOB / TIMESTAMP(6) 等原样输出
        return t

    def column_ddl(self) -> str:
        """生成字段定义片段，如 BPBH VARCHAR2(50) DEFAULT 'X' NOT NULL。"""
        parts = [self.name, self.type_ddl()]
        if self.default_value:
            parts.append(f"DEFAULT {self.default_value}")
        if not self.nullable:
            parts.append("NOT NULL")
        return " ".join(parts)

    @classmethod
    def from_dict(cls, d: dict) -> Column:
        return cls(**d)


@dataclass
class Table:
    name: str
    comment: str | None = None
    tablespace: str | None = None
    columns: list[Column] = field(default_factory=list)

    def column(self, name: str) -> Column | None:
        for c in self.columns:
            if c.name == name:
                return c
        return None

    def to_dict(self) -> dict:
        d = asdict(self)
        return d

    @classmethod
    def from_dict(cls, d: dict) -> Table:
        cols = [Column.from_dict(c) for c in d.get("columns", [])]
        return cls(
            name=d["name"],
            comment=d.get("comment"),
            tablespace=d.get("tablespace"),
            columns=cols,
        )


@dataclass
class IndexColumn:
    name: str
    position: int
    descend: str = "ASC"

    @classmethod
    def from_dict(cls, d: dict) -> IndexColumn:
        return cls(name=d["name"], position=d["position"], descend=d.get("descend", "ASC"))


@dataclass
class Index:
    name: str
    table_name: str
    uniqueness: str = "NONUNIQUE"  # UNIQUE / NONUNIQUE
    index_type: str = "NORMAL"  # NORMAL / BITMAP / ...
    columns: list[IndexColumn] = field(default_factory=list)

    def column_names(self) -> list[str]:
        return [c.name for c in sorted(self.columns, key=lambda x: x.position)]

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "table_name": self.table_name,
            "uniqueness": self.uniqueness,
            "index_type": self.index_type,
            "columns": [asdict(c) for c in self.columns],
        }

    @classmethod
    def from_dict(cls, d: dict) -> Index:
        return cls(
            name=d["name"],
            table_name=d["table_name"],
            uniqueness=d.get("uniqueness", "NONUNIQUE"),
            index_type=d.get("index_type", "NORMAL"),
            columns=[IndexColumn.from_dict(c) for c in d.get("columns", [])],
        )


@dataclass
class Constraint:
    name: str
    table_name: str
    type: str  # P / U / R / C
    columns: list[str] = field(default_factory=list)
    ref_table: str | None = None
    ref_columns: list[str] = field(default_factory=list)
    search_condition: str | None = None
    status: str | None = None

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> Constraint:
        return cls(
            name=d["name"],
            table_name=d["table_name"],
            type=d["type"],
            columns=d.get("columns", []),
            ref_table=d.get("ref_table"),
            ref_columns=d.get("ref_columns", []),
            search_condition=d.get("search_condition"),
            status=d.get("status"),
        )


@dataclass
class Sequence:
    name: str
    min_value: int = 1
    max_value: int = 0
    increment_by: int = 1
    cache_size: int = 20
    cycle: bool = False

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> Sequence:
        return cls(**d)


@dataclass
class View:
    name: str
    text: str = ""

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> View:
        return cls(name=d["name"], text=d.get("text", ""))


@dataclass
class PlsqlObject:
    name: str
    type: str  # FUNCTION / PROCEDURE / PACKAGE / PACKAGE BODY / TRIGGER
    source: str = ""
    status: str = "VALID"

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> PlsqlObject:
        return cls(
            name=d["name"],
            type=d["type"],
            source=d.get("source", ""),
            status=d.get("status", "VALID"),
        )


@dataclass
class SchemaModel:
    """一个 Schema 的完整结构模型。"""

    schema: str
    tables: list[Table] = field(default_factory=list)
    indexes: list[Index] = field(default_factory=list)
    constraints: list[Constraint] = field(default_factory=list)
    sequences: list[Sequence] = field(default_factory=list)
    views: list[View] = field(default_factory=list)
    plsql: list[PlsqlObject] = field(default_factory=list)

    def table(self, name: str) -> Table | None:
        for t in self.tables:
            if t.name == name:
                return t
        return None

    def summary(self) -> dict[str, int]:
        return {
            "tables": len(self.tables),
            "columns": sum(len(t.columns) for t in self.tables),
            "indexes": len(self.indexes),
            "constraints": len(self.constraints),
            "sequences": len(self.sequences),
            "views": len(self.views),
            "plsql": len(self.plsql),
        }
