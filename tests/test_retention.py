"""Real filesystem tests and deterministic lifecycle decision/confirmation tests."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4
import hashlib
import os

import pytest

from app.inventory import create_directory, scan_directory
from app.retention import applicable_policy, candidate, candidate_dict, confirmation_matches
from app.retention_files import archive_file, delete_file, known_demo_asset, ARCHIVE_DIR


def setup_demo(root):
    source_id = uuid4()
    create_directory(root, source_id, demo=True)
    folder = root / str(source_id)
    records = {}
    for file in scan_directory(root, source_id).files:
        records[file.path] = SimpleNamespace(id=uuid4(), path_or_name=file.path,
            asset_type=file.asset_type, size_bytes=file.size_bytes, content_hash=file.content_hash,
            modified_at_source=file.modified_at, status="ACTIVE")
    return source_id, folder, records


def rule(*, days=365, category=None, action="ARCHIVE", active=True):
    return SimpleNamespace(id=uuid4(), name="Test", asset_type=category, retention_days=days,
                           action=action, requires_confirmation=action == "DELETE", is_active=active)


def test_expiration_protection_and_policy_priority(tmp_path):
    _, _, rows = setup_demo(tmp_path)
    now = datetime.now(timezone.utc)
    old = rows["old_export.json"]
    general = rule(days=365)
    specific = rule(days=600, category="export", action="DELETE")
    assert candidate(old, [general], now) is general
    assert applicable_policy(old, [general, specific]) is specific
    assert candidate(old, [general, specific], now) is None
    assert candidate(old, [rule(active=False)], now) is None
    assert candidate(old, [general], old.modified_at_source + timedelta(days=365)) is general
    assert candidate(old, [general], old.modified_at_source + timedelta(days=365) - timedelta(microseconds=1)) is None
    assert candidate(rows["backup.sql"], [rule(days=1)], now) is None
    assert candidate(rows["orders.csv"], [rule(days=1)], now) is None
    old.status = "ARCHIVED"
    assert candidate(old, [general], now) is None


def test_archive_moves_real_bytes_and_recovers_without_overwrite(tmp_path):
    source_id, folder, rows = setup_demo(tmp_path)
    old = rows["orders_copy.csv"]
    original = folder / old.path_or_name
    payload = original.read_bytes()
    archive_file(tmp_path, source_id, old)
    destination = folder / ARCHIVE_DIR / str(old.id)
    assert not original.exists() and destination.read_bytes() == payload
    assert hashlib.sha256(destination.read_bytes()).hexdigest() == old.content_hash
    archive_file(tmp_path, source_id, old)  # retry after DB failure
    assert destination.read_bytes() == payload
    original.write_bytes(payload)
    with pytest.raises(OSError):
        archive_file(tmp_path, source_id, old)
    assert original.exists() and destination.exists()


def test_delete_physically_removes_only_known_disposable_fixture(tmp_path):
    source_id, folder, rows = setup_demo(tmp_path)
    old = rows["old_export.json"]
    delete_file(tmp_path, source_id, old)
    assert not (folder / old.path_or_name).exists()
    for name in ["backup.sql", "orders.csv", "report_v2.json", "readme.txt"]:
        with pytest.raises(OSError):
            delete_file(tmp_path, source_id, rows[name])
        assert (folder / name).exists()


@pytest.mark.parametrize("mutation", ["changed", "symlink", "hardlink", "mtime"])
def test_changed_or_unsafe_file_cannot_be_mutated(tmp_path, mutation):
    source_id, folder, rows = setup_demo(tmp_path)
    old = rows["old_export.json"]
    path = folder / old.path_or_name
    outside = tmp_path / "outside.json"
    outside.write_bytes(path.read_bytes())
    if mutation == "changed":
        path.write_bytes(b"new enterprise data")
    elif mutation in ("symlink", "hardlink"):
        path.unlink()
        if mutation == "symlink":
            path.symlink_to(outside)
        else:
            os.link(outside, path)
    else:
        os.utime(path, None)
    with pytest.raises(OSError):
        delete_file(tmp_path, source_id, old)
    with pytest.raises(OSError):
        archive_file(tmp_path, source_id, old)
    assert path.exists() and outside.exists()


def test_archive_directory_symlink_refused(tmp_path):
    source_id, folder, rows = setup_demo(tmp_path)
    destination = tmp_path / "outside"
    destination.mkdir()
    (folder / ARCHIVE_DIR).symlink_to(destination, target_is_directory=True)
    with pytest.raises(OSError):
        archive_file(tmp_path, source_id, rows["old_export.json"])
    assert list(destination.iterdir()) == []
    assert (folder / "old_export.json").exists()


def test_confirmation_bound_to_actor_source_candidate_and_time(tmp_path):
    source_id, _, rows = setup_demo(tmp_path)
    asset = rows["old_export.json"]
    policy = rule(action="DELETE")
    details = candidate_dict(asset, policy)
    actor = uuid4()
    now = datetime.now(timezone.utc)
    source = SimpleNamespace(id=source_id)
    log = SimpleNamespace(action="RETENTION_DELETE_CONFIRMED", entity_type="retention", entity_id=source_id,
                          user_id=actor, new_values=details, created_at=now)
    assert confirmation_matches(log, source, actor, details, now)
    assert not confirmation_matches(log, source, uuid4(), details, now)
    assert not confirmation_matches(log, SimpleNamespace(id=uuid4()), actor, details, now)
    assert not confirmation_matches(log, source, actor, details, now + timedelta(minutes=11))
    assert not confirmation_matches(log, source, actor, {**details, "size_bytes": 5}, now)
    assert not confirmation_matches(None, source, actor, details, now)


def test_periodic_application_never_deletes_and_records_real_archive(tmp_path, monkeypatch):
    from unittest.mock import MagicMock
    from app import retention
    source_id, folder, rows = setup_demo(tmp_path)
    source = SimpleNamespace(id=source_id, source_type="filesystem", is_active=True,
                             connection_config={"mode": "filesystem", "demo": True})
    db = MagicMock()
    monkeypatch.setattr(retention.settings, "inventory_root", str(tmp_path))
    monkeypatch.setattr(retention, "latest_complete", lambda *_: True)
    monkeypatch.setattr(retention, "assets", lambda *_: list(rows.values()))
    monkeypatch.setattr(retention, "policies", lambda *_: [rule(action="DELETE")])
    assert retention.apply_archives(db, source)["archived"] == 0
    assert all((folder / name).exists() for name in rows)
    db.add.assert_not_called()
    archive_rule = rule(action="ARCHIVE")
    monkeypatch.setattr(retention, "policies", lambda *_: [archive_rule])
    result = retention.apply_archives(db, source)
    assert result["archived"] == 3 and result["errors"] == 0
    assert result["archived_bytes"] == sum(a.size_bytes for a in rows.values() if a.status == "ARCHIVED")
    assert len(list((folder / ARCHIVE_DIR).iterdir())) == 3
    assert all(call.args[0].action == "RETENTION_ARCHIVE" and call.args[0].user_id is None for call in db.add.call_args_list)
    assert (folder / "backup.sql").exists()
    assert retention.apply_archives(db, source)["archived"] == 0


def test_normal_source_gets_read_only_recommendations(tmp_path, monkeypatch):
    from unittest.mock import MagicMock
    from app import retention
    source_id, folder, rows = setup_demo(tmp_path)
    source = SimpleNamespace(id=source_id, source_type="filesystem", is_active=True,
                             connection_config={"mode": "filesystem", "demo": False})
    db = MagicMock()
    db.scalars.return_value.all.return_value = []
    monkeypatch.setattr(retention, "latest_complete", lambda *_: True)
    monkeypatch.setattr(retention, "assets", lambda *_: list(rows.values()))
    monkeypatch.setattr(retention, "policies", lambda *_: [rule()])
    data = retention.overview(db, source)
    assert data["ready"] and data["editable"] and not data["demo"]
    assert len(data["candidates"]) == 3 and not any(c["actionable"] for c in data["candidates"])
    assert retention.apply_archives(db, source)["archived"] == 0
    assert all((folder / name).exists() for name in rows)
