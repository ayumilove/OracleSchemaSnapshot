"""快照读取：支持目录快照与 .snapshot 打包文件。"""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

from dbsnapshot import SNAPSHOT_FORMAT_VERSION
from dbsnapshot.errors import SnapshotError
from dbsnapshot.log import get_logger
from dbsnapshot.models.schema import PlsqlObject
from dbsnapshot.models.snapshot import SnapshotData
from dbsnapshot.snapshot.writer import PLSQL_FILE_MAP

logger = get_logger(__name__)

_REQUIRED_FILES = ("database.json", "tables.json")

# 子目录 -> PL/SQL 类型（writer.PLSQL_FILE_MAP 的反查）
_DIR_TYPE_MAP: dict[str, dict[str, str]] = {}
for _type, (_subdir, _ext) in PLSQL_FILE_MAP.items():
    _DIR_TYPE_MAP.setdefault(_subdir, {})[_ext] = _type


class _SnapshotSource:
    """统一目录 / zip 两种快照载体的文件访问。"""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._zip: zipfile.ZipFile | None = None
        if path.is_dir():
            self._names = [str(p.relative_to(path)).replace("\\", "/")
                           for p in path.rglob("*") if p.is_file()]
        elif path.suffix == ".snapshot" and path.is_file():
            self._zip = zipfile.ZipFile(path)
            self._names = self._zip.namelist()
        else:
            raise SnapshotError(f"不是有效的快照路径: {path}")
        for req in _REQUIRED_FILES:
            if req not in self._names:
                raise SnapshotError(f"快照缺少必需文件 {req}: {path}")

    def read_text(self, name: str) -> str:
        if self._zip is not None:
            # 统一换行符，与目录读取（universal newlines）行为一致
            return self._zip.read(name).decode("utf-8").replace("\r\n", "\n")
        return (self.path / name).read_text(encoding="utf-8")

    def names(self) -> list[str]:
        return list(self._names)

    def close(self) -> None:
        if self._zip is not None:
            self._zip.close()


def _load_plsql(src: _SnapshotSource) -> list[PlsqlObject]:
    """读取 functions/procedures/packages 目录下的源码文件。"""
    objects: list[PlsqlObject] = []
    for name in sorted(src.names()):
        parts = name.split("/")
        if len(parts) != 2:
            continue
        subdir, filename = parts
        ext_map = _DIR_TYPE_MAP.get(subdir)
        if not ext_map:
            continue
        stem, _dot, ext = filename.rpartition(".")
        obj_type = ext_map.get(f".{ext}")
        if not obj_type or not stem:
            continue
        objects.append(PlsqlObject(name=stem, type=obj_type, source=src.read_text(name)))
    return objects


def read_snapshot(path: str | Path) -> SnapshotData:
    """读取快照（目录或 .snapshot 文件）为 SnapshotData。"""
    src = _SnapshotSource(Path(path))
    try:
        data: dict = {
            "database": json.loads(src.read_text("database.json")),
            "tables": json.loads(src.read_text("tables.json")),
            "indexes": json.loads(src.read_text("indexes.json")),
            "constraints": json.loads(src.read_text("constraints.json")),
            "sequences": json.loads(src.read_text("sequences.json")),
            "views": json.loads(src.read_text("views.json")),
            "triggers": json.loads(src.read_text("triggers.json"))
            if "triggers.json" in src.names() else [],
        }
        snapshot = SnapshotData.from_json_dict(data)

        fmt = snapshot.meta.format_version
        if fmt > SNAPSHOT_FORMAT_VERSION:
            raise SnapshotError(
                f"快照格式版本 v{fmt} 高于当前工具支持的 v{SNAPSHOT_FORMAT_VERSION}，请升级工具"
            )

        snapshot.model.plsql.extend(_load_plsql(src))
        logger.info("已读取快照 %s（Schema=%s，生成于 %s）",
                    src.path, snapshot.meta.schema, snapshot.meta.created_at)
        return snapshot
    finally:
        src.close()
