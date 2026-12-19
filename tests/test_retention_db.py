"""Database/API integration, rollback-only database writes and temporary files."""
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.auth import create_access_token, get_db, password_hash
from app.config import settings
from app.database import engine
from app.main import app
from app.models import User
from app.retention import apply_archives, lock_source


def test_retention_permissions_policies_archiving_and_confirmed_deletion(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "inventory_root", str(tmp_path))
    connection = engine.connect()
    transaction = connection.begin()
    db = Session(bind=connection, join_transaction_mode="create_savepoint")
    app.dependency_overrides[get_db] = lambda: db
    try:
        suffix = uuid4().hex
        pwd = password_hash.hash("synthetic-test-password")
        admin = User(email=f"retention-admin-{suffix}@example.com", full_name="Admin", role="admin", password_hash=pwd)
        owner = User(email=f"retention-owner-{suffix}@example.com", full_name="Analyst", role="analyst", password_hash=pwd)
        outsider = User(email=f"retention-outsider-{suffix}@example.com", full_name="Other", role="analyst", password_hash=pwd)
        db.add_all([admin, owner, outsider]); db.commit()
        header = lambda user: {"Authorization": f"Bearer {create_access_token(user)}"}
        ah, oh, xh = header(admin), header(owner), header(outsider)
        with TestClient(app) as api:
            created = api.post("/ecology/inventory/sources", headers=oh, json={"name": "Lifecycle test", "demo": True})
            assert created.status_code == 201, created.text
            sid = created.json()["id"]
            from uuid import UUID
            base = f"/ecology/sources/{sid}/retention"
            scan_path = f"/ecology/sources/{sid}/scans"
            folder = tmp_path / sid
            before = api.post(scan_path, headers=oh, json={})
            assert before.status_code == 201, before.text
            snapshot = before.json()["details"]
            policy = {"name": "Old exports", "asset_type": "export", "retention_days": 365, "action": "ARCHIVE"}
            assert api.get(base).status_code == 401
            assert api.get(base, headers=xh).status_code == 404
            assert api.post(base + "/policies", headers=oh, json=policy).status_code == 403
            assert api.post(base + "/policies", headers=ah, json={**policy, "asset_type": "backup"}).status_code == 422
            created_policy = api.post(base + "/policies", headers=ah, json=policy)
            assert created_policy.status_code == 201, created_policy.text
            pid = created_policy.json()["id"]
            assert api.post(base + "/policies", headers=ah, json=policy).status_code == 409
            view = api.get(base, headers=oh).json()
            assert len(view["candidates"]) == 3
            assert view["candidate_bytes"] == sum(c["size_bytes"] for c in view["candidates"])
            # DELETE policy must never delete during either manual or periodic application.
            delete_policy = {**policy, "action": "DELETE"}
            edited = api.put(base + f"/policies/{pid}", headers=ah, json=delete_policy)
            assert edited.status_code == 200, edited.text
            assert edited.json()["requires_confirmation"] is True
            assert api.post(base + "/apply", headers=ah).json()["archived"] == 0
            source = lock_source(db, UUID(sid))
            assert apply_archives(db, source)["archived"] == 0
            db.commit()
            current = api.get(base, headers=ah).json()
            c = next(c for c in current["candidates"] if c["path"] == "orders_copy.csv")
            assert api.post(base + "/delete", headers=ah, json={"asset_id": c["asset_id"], "confirmation_id": str(uuid4())}).status_code == 409
            confirm_body = {"asset_id": c["asset_id"], "content_hash": c["content_hash"], "confirmed": True}
            assert api.post(base + "/confirm", headers=oh, json=confirm_body).status_code == 403
            assert api.post(base + "/confirm", headers=ah, json={**confirm_body, "confirmed": False}).status_code == 422
            assert api.post(base + "/confirm", headers=ah, json={**confirm_body, "content_hash": "0" * 64}).status_code == 409
            protected = next(a for a in current["assets"] if a["path"] == "backup.sql")
            assert api.post(base + "/confirm", headers=ah, json={**confirm_body, "asset_id": protected["id"]}).status_code == 409
            confirmation = api.post(base + "/confirm", headers=ah, json=confirm_body)
            assert confirmation.status_code == 201, confirmation.text
            token = confirmation.json()["confirmation_id"]
            assert (folder / c["path"]).is_file()
            body = {"asset_id": c["asset_id"], "confirmation_id": token}
            assert api.post(base + "/delete", headers=oh, json=body).status_code == 403
            deleted = api.post(base + "/delete", headers=ah, json=body)
            assert deleted.status_code == 200, deleted.text
            assert deleted.json()["deleted_bytes"] == c["size_bytes"]
            assert not (folder / c["path"]).exists()
            assert api.post(base + "/delete", headers=ah, json=body).status_code == 409
            # Exercise the same path used by the independent worker.
            archive_policy = api.put(base + f"/policies/{pid}", headers=ah, json=policy)
            assert archive_policy.status_code == 200, archive_policy.text
            source = lock_source(db, UUID(sid))
            automatic = apply_archives(db, source)
            db.commit()
            assert automatic["archived"] == 2
            assert (folder / "backup.sql").is_file()
            assert not (folder / "old_export.json").exists()
            assert len(list((folder / ".retention").iterdir())) == 2
            assert api.post(base + "/apply", headers=ah).json()["archived"] == 0
            assert api.post(scan_path, headers=oh, json={}).status_code == 201
            result = api.get(base, headers=oh).json()
            assert sum(a["status"] == "ARCHIVED" for a in result["assets"]) == 2
            assert sum(a["status"] == "DELETED" for a in result["assets"]) == 1
            assert result["archived_bytes"] == automatic["archived_bytes"]
            assert result["deleted_bytes"] == c["size_bytes"]
            assert any(a["action"] == "RETENTION_DELETE_CONFIRMED" for a in result["activity"])
            assert any(a["action"] == "RETENTION_DELETE_STARTED" for a in result["activity"])
            assert any(a["action"] == "RETENTION_DELETE" for a in result["activity"])
            assert any(a["action"] == "RETENTION_ARCHIVE" and a["actor_id"] is None for a in result["activity"])
            assert api.get(f"/ecology/scans/{before.json()['id']}", headers=oh).json()["details"] == snapshot

            # Policies are available on normal sources, but all physical actions are blocked.
            normal = api.post("/ecology/inventory/sources", headers=oh, json={"name": "Normal", "demo": False})
            assert normal.status_code == 201, normal.text
            nid = normal.json()["id"]
            path = tmp_path / nid / "enterprise.csv"
            path.write_text("real user data")
            import os
            from datetime import datetime, timezone, timedelta
            old = (datetime.now(timezone.utc) - timedelta(days=500)).timestamp()
            os.utime(path, (old, old))
            assert api.post(f"/ecology/sources/{nid}/scans", headers=oh, json={}).status_code == 201
            normal_base = f"/ecology/sources/{nid}/retention"
            assert api.post(normal_base + "/policies", headers=ah, json=policy).status_code == 201
            normal_view = api.get(normal_base, headers=oh).json()
            assert len(normal_view["candidates"]) == 1
            assert normal_view["candidates"][0]["actionable"] is False
            assert api.post(normal_base + "/apply", headers=ah).status_code == 409
            assert path.read_text() == "real user data"
    finally:
        app.dependency_overrides.clear()
        db.close()
        transaction.rollback()
        connection.close()
