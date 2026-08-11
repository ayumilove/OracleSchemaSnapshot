"""快照目录写入与 .snapshot 打包。

目录结构（README 第 6 章）：
    snapshot_xxx/
    ├── database.json / tables.json / columns.json / indexes.json
    ├── constraints.json / sequences.json / views.json / triggers.json
    ├── functions/*.sql
    ├── procedures/*.sql
    └── packages/*.pks + *.pkb
"""

from __future__ import annotations

import json
import shutil
import zipfile
from pathlib import Path

from dbsnapshot.log import get_logger
from dbsnapshot.models.schema import PlsqlObject
from dbsnapshot.models.snapshot import SnapshotData

logger = get_logger(__name__)

# PL/SQL 类型 -> (子目录, 扩展名)
PLSQL_FILE_MAP: dict[str, tuple[str, str]] = {
    "FUNCTION": ("functions", ".sql"),
    "PROCEDURE": ("procedures", ".sql"),
    "PACKAGE": ("packages", ".pks"),
    "PACKAGE BODY": ("packages", ".pkb"),
}

_SNAPSHOT_EXT = ".snapshot"


def _write_json(path: Path, data) -> None:
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def plsql_relpath(obj: PlsqlObject) -> str | None:
    """PL/SQL 对象在快照内的相对路径；TRIGGER 源码内联在 triggers.json，返回 None。"""
    mapping = PLSQL_FILE_MAP.get(obj.type)
    if mapping is None:
        return None
    subdir, ext = mapping
    return f"{subdir}/{obj.name}{ext}"


def write_snapshot(data: SnapshotData, output_dir: str | Path, pack: bool = False) -> Path:
    """写入快照目录；pack=True 时进一步打包为 .snapshot 单文件并删除目录。

    返回快照目录路径或 .snapshot 文件路径。
    """
    output_dir = Path(output_dir)
    schema = data.meta.schema
    stamp = data.meta.created_at[:10].replace("-", "")
    snap_dir = output_dir / f"snapshot_{schema}_{stamp}"

    if snap_dir.exists():
        shutil.rmtree(snap_dir)
    snap_dir.mkdir(parents=True)

    json_parts = data.to_json_dict()
    _write_json(snap_dir / "database.json", json_parts["database"])
    _write_json(snap_dir / "tables.json", json_parts["tables"])
    _write_json(snap_dir / "columns.json", json_parts["columns"])
    _write_json(snap_dir / "indexes.json", json_parts["indexes"])
    _write_json(snap_dir / "constraints.json", json_parts["constraints"])
    _write_json(snap_dir / "sequences.json", json_parts["sequences"])
    _write_json(snap_dir / "views.json", json_parts["views"])
    _write_json(snap_dir / "triggers.json", json_parts["triggers"])

    # PL/SQL 源码文件
    for obj in data.model.plsql:
        relpath = plsql_relpath(obj)
        if relpath is None:
            continue
        target = snap_dir / relpath
        target.parent.mkdir(parents=True, exist_ok=True)
        # newline="\n" 保证跨平台快照内容一致（避免 Windows CRLF 转换）
        target.write_text(obj.source, encoding="utf-8", newline="\n")

    logger.info("快照已写入: %s", snap_dir)

    if not pack:
        return snap_dir

    pack_path = snap_dir.with_suffix(_SNAPSHOT_EXT)
    with zipfile.ZipFile(pack_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for f in sorted(snap_dir.rglob("*")):
            if f.is_file():
                zf.write(f, f.relative_to(snap_dir))
    shutil.rmtree(snap_dir)
    logger.info("快照已打包: %s", pack_path)
    return pack_path
