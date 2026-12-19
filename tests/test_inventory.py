"""Filesystem tests with real temporary files, no PostgreSQL or Redis needed."""
import hashlib
import os
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from app import inventory


def source(tmp_path, *, demo=False):
    identifier = uuid4()
    inventory.create_directory(tmp_path, identifier, demo=demo)
    return identifier, tmp_path / str(identifier)


def test_real_hash_size_and_metadata(tmp_path):
    identifier, directory = source(tmp_path)
    (directory / "nested").mkdir()
    payload = b"order,total\n1,10\n"
    f = directory / "nested" / "orders.csv"
    f.write_bytes(payload)
    result = inventory.scan_directory(tmp_path, identifier)
    assert result.status == "completed"
    assert len(result.files) == 1
    file = result.files[0]
    assert file.path == "nested/orders.csv"
    assert file.content_hash == hashlib.sha256(payload).hexdigest()
    assert file.size_bytes == len(payload)
    assert file.asset_type == "export"
    assert file.modified_at.timestamp() == pytest.approx(f.stat().st_mtime)
    if not hasattr(f.stat(), "st_birthtime"):
        assert file.created_at is None
    assert f.read_bytes() == payload


def test_demo_duplicates_versions_staleness_and_union(tmp_path):
    identifier, _ = source(tmp_path, demo=True)
    scanned = inventory.scan_directory(tmp_path, identifier)
    assert scanned.status == "completed"
    assert len(scanned.files) == 7
    summary = inventory.summarize(scanned.files)
    assert summary["duplicate_size_bytes"] > 0
    assert summary["older_version_bytes"] > 0
    assert summary["stale_size_bytes"] > 0
    assert summary["version_groups"][0]["older"] == ["report_v1.json"]
    assert summary["older_version_bytes"] == next(f.size_bytes for f in scanned.files if f.path == "report_v1.json")
    assert summary["combined_candidate_bytes"] == sum(f.size_bytes for f in scanned.files if f.path in summary["candidate_reasons"])
    assert summary["combined_candidate_bytes"] <= summary["total_size_bytes"]
    assert summary["combined_candidate_bytes"] < summary["duplicate_size_bytes"] + summary["stale_size_bytes"] + summary["older_version_bytes"]


def test_excludes_symlinks_hardlinks_fifo_and_hidden(tmp_path):
    identifier, directory = source(tmp_path)
    outside = tmp_path / "outside.txt"
    outside.write_text("PRIVATE")
    (directory / "safe.txt").write_text("safe")
    (directory / "outside.txt").symlink_to(outside)
    (directory / "escape").symlink_to(tmp_path, target_is_directory=True)
    os.link(outside, directory / "hard.txt")
    os.mkfifo(directory / "pipe")
    (directory / ".hidden").write_text("hidden")
    result = inventory.scan_directory(tmp_path, identifier)
    assert result.status == "completed"
    assert [f.path for f in result.files] == ["safe.txt"]
    assert len([i for i in result.issues if i["reason"] != "access_time_unreliable"]) == 5


def test_source_directory_symlink_rejected(tmp_path):
    outside = tmp_path / "outside"; outside.mkdir()
    (outside / "secret").write_text("outside")
    identifier = uuid4()
    (tmp_path / str(identifier)).symlink_to(outside, target_is_directory=True)
    result = inventory.scan_directory(tmp_path, identifier)
    assert result.status == "failed"
    assert result.files == []


def test_missing_root_or_directory_failed(tmp_path):
    assert inventory.scan_directory(tmp_path, uuid4()).status == "failed"
    assert inventory.scan_directory(tmp_path / "missing", uuid4()).status == "failed"


def test_file_limit_partial_without_hashing(tmp_path, monkeypatch):
    identifier, directory = source(tmp_path)
    (directory / "large.csv").write_bytes(b"12345")
    monkeypatch.setattr(inventory, "MAX_FILE_BYTES", 4)
    result = inventory.scan_directory(tmp_path, identifier)
    assert result.status == "partial"
    assert result.files == []
    assert result.issues[0]["reason"] == "size_limit"


def test_entry_limit_partial(tmp_path, monkeypatch):
    identifier, directory = source(tmp_path)
    for name in ["a", "b"]:
        (directory / name).write_text(name)
    monkeypatch.setattr(inventory, "MAX_ENTRIES", 1)
    result = inventory.scan_directory(tmp_path, identifier)
    assert result.status == "partial"
    assert len(result.files) == 1


def test_versions_only_matching_directory_and_extension(tmp_path):
    identifier, directory = source(tmp_path)
    for name in ("a_v1.csv", "a-v2.csv", "a_v3.json", "a_v4.csv"):
        (directory / name).write_text(name)
    (directory / "nested").mkdir()
    (directory / "nested" / "a_v9.csv").write_text("other")
    result = inventory.scan_directory(tmp_path, identifier)
    groups = inventory.version_groups(result.files)
    assert len(groups) == 1
    assert groups[0]["current"] == ["a_v4.csv"]
    assert groups[0]["older"] == ["a-v2.csv", "a_v1.csv"]


def test_rescan_observes_actual_changes(tmp_path):
    identifier, directory = source(tmp_path)
    path = directory / "report.txt"
    path.write_bytes(b"first")
    first = inventory.scan_directory(tmp_path, identifier)
    path.write_bytes(b"second")
    second = inventory.scan_directory(tmp_path, identifier)
    assert first.files[0].content_hash != second.files[0].content_hash
    path.unlink()
    assert inventory.scan_directory(tmp_path, identifier).files == []


def test_existing_directory_not_overwritten(tmp_path):
    identifier, directory = source(tmp_path)
    path = directory / "report.txt"
    path.write_text("original")
    with pytest.raises(FileExistsError):
        inventory.create_directory(tmp_path, identifier, demo=True)
    assert path.read_text() == "original"


def test_filesystem_assessment_retains_same_duplicate_and_stores_real_asset_ids():
    """Exercise the adapter deterministically without needing a live PostgreSQL."""
    from types import SimpleNamespace
    from unittest.mock import MagicMock
    from app.ecology_adapter import assess_source
    from app.models import EcologyAssessment, EcologyRecommendation

    source_id = uuid4()
    now = datetime.now(timezone.utc)
    metadata = dict(asset_type="export", owner_name=None, created_at_source=None, size_bytes=100,
                    content_hash="a" * 64, status="ACTIVE")
    # UUID ordering is intentionally opposite to relative-path ordering.
    from uuid import UUID
    keep = SimpleNamespace(id=UUID(int=2), path_or_name="a.csv", modified_at_source=now,
                           accessed_at_source=now, **metadata)
    candidate = SimpleNamespace(id=UUID(int=1), path_or_name="b.csv", modified_at_source=now - timedelta(days=500),
                                accessed_at_source=None, **metadata)
    db = MagicMock()
    db.get.return_value = SimpleNamespace(source_type="filesystem", connection_config={"mode": "filesystem"})
    db.scalars.return_value.all.side_effect = [[keep, candidate], []]
    db.scalar.return_value = None
    added = []
    def add(obj):
        if obj.id is None:
            obj.id = uuid4()
        added.append(obj)
    db.add.side_effect = add
    result = assess_source(db, source_id)
    assert result["potential_optimization_bytes"] == 100
    assert result["ecology_score"] == .5
    assert all(item["asset_id"] == str(candidate.id) for item in result["recommendations"])
    assert all(obj.asset_id == candidate.id for obj in added if isinstance(obj, EcologyRecommendation))
    assessment = next(obj for obj in added if isinstance(obj, EcologyAssessment))
    snapshot = assessment.calculation_details["snapshot"]
    assert snapshot[0]["id"] == str(keep.id) and snapshot[0]["asset_type"] == "export"
    db.commit.assert_called_once()


def test_register_inventory_flushes_profile_before_source(tmp_path, monkeypatch):
    """The parent row must exist before a dependent source is inserted."""
    from types import SimpleNamespace
    from unittest.mock import MagicMock, call

    from app.config import settings
    from app.inventory_service import register_inventory
    from app.models import DataSource, SystemProfile

    monkeypatch.setattr(settings, "inventory_root", str(tmp_path))
    db = MagicMock()
    actor = SimpleNamespace(id=uuid4())
    source = register_inventory(db, actor, "Inventory", False)
    profile = db.add.call_args_list[0].args[0]
    assert isinstance(profile, SystemProfile)
    assert isinstance(source, DataSource)
    assert source.profile_id == profile.id
    assert db.method_calls[:3] == [call.add(profile), call.flush(), call.add(source)]
    db.commit.assert_called_once()
    assert (tmp_path / str(source.id)).is_dir()
