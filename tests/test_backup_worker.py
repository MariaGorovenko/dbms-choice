import importlib.util
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock
import pytest

spec = importlib.util.spec_from_file_location("backup_worker", Path(__file__).resolve().parents[1]/"infra/backup/worker.py")
worker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(worker)
LABEL = "20261219-010203F"


def test_corruption_check_does_not_change_original(tmp_path, monkeypatch):
    manifest = tmp_path / "manifest"
    manifest.write_bytes(b"synthetic encrypted manifest bytes")
    monkeypatch.setattr(worker, "manifest", lambda label: manifest)
    expected = worker.digest_bytes(manifest)
    assert worker.corruption_test(LABEL, expected)
    assert worker.digest_bytes(manifest) == expected
    with pytest.raises(worker.BackupError):
        worker.corruption_test(LABEL, "invalid")


def test_restore_isolation_and_label_validation():
    with pytest.raises(worker.BackupError):
        worker.restore_args(Path("/var/lib/postgresql/data"), LABEL)
    with pytest.raises(worker.BackupError):
        worker.restore_args(Path("/tmp/dbms-restore-123/pgdata"), "../../etc")
    args = worker.restore_args(Path("/tmp/dbms-restore-123/pgdata"), LABEL)
    assert "--pg1-path=/tmp/dbms-restore-123/pgdata" in args
    assert "--type=immediate" in args and "--target-action=promote" in args
    assert "restore" == args[-1]


def test_verification_rejects_invalid_repository(monkeypatch):
    monkeypatch.setattr(worker, "verify_manifest", lambda *_: None)
    monkeypatch.setattr(worker, "backrest", lambda *_: "status: invalid")
    with pytest.raises(worker.BackupError):
        worker.verify_backup(LABEL, "a"*64)
