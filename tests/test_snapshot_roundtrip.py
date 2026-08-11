"""快照写入/读取往返测试：模型 → 文件 → 模型 完全一致。"""

from dbsnapshot.models.snapshot import SnapshotData
from dbsnapshot.snapshot.reader import read_snapshot
from dbsnapshot.snapshot.writer import write_snapshot


def _sorted_plsql(model):
    return sorted(model.plsql, key=lambda p: (p.name, p.type))


def _assert_model_equal(a, b):
    assert a.schema == b.schema
    assert a.tables == b.tables
    assert a.indexes == b.indexes
    assert a.constraints == b.constraints
    assert a.sequences == b.sequences
    assert a.views == b.views
    assert _sorted_plsql(a) == _sorted_plsql(b)


def test_directory_roundtrip(tmp_path, source_schema):
    data = SnapshotData.from_model(
        source_schema, db_version="19.0.0.0.0", host="10.10.10.20", service_name="ORCL")
    snap_dir = write_snapshot(data, tmp_path)

    assert (snap_dir / "database.json").exists()
    assert (snap_dir / "tables.json").exists()
    assert (snap_dir / "functions" / "F_GET_PRICE.sql").exists()
    assert (snap_dir / "procedures" / "SP_ORDER.sql").exists()

    restored = read_snapshot(snap_dir)
    assert restored.meta.schema == "ERP"
    assert restored.meta.db_version == "19.0.0.0.0"
    _assert_model_equal(source_schema, restored.model)


def test_packed_roundtrip(tmp_path, source_schema):
    data = SnapshotData.from_model(source_schema, db_version="11.2.0.4.0")
    pack_path = write_snapshot(data, tmp_path, pack=True)

    assert pack_path.suffix == ".snapshot"
    assert pack_path.exists()
    assert not pack_path.with_suffix("").exists()  # 目录已清理

    restored = read_snapshot(pack_path)
    _assert_model_equal(source_schema, restored.model)
