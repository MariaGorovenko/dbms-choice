"""PostgreSQL API integration: temporary files and rollback-only database writes."""
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import create_access_token, get_db, password_hash
from app.config import settings
from app.database import engine
from app.main import app
from app.models import AuditLog, User


def test_inventory_lifecycle_history_and_access(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "inventory_root", str(tmp_path))
    connection = engine.connect()
    transaction = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    app.dependency_overrides[get_db] = lambda: session
    try:
        suffix = uuid4().hex
        pwd_hash = password_hash.hash("synthetic-test-password")
        owner = User(email=f"inventory-{suffix}@example.com", full_name="Inventory owner", role="analyst", password_hash=pwd_hash)
        outsider = User(email=f"outsider-{suffix}@example.com", full_name="Outsider", role="analyst", password_hash=pwd_hash)
        session.add_all([owner, outsider]); session.commit()
        head = lambda user: {"Authorization": f"Bearer {create_access_token(user)}"}
        oh, xh = head(owner), head(outsider)
        with TestClient(app) as api:
            assert api.post("/ecology/inventory/sources", json={"name": "test"}).status_code == 401
            assert api.post("/ecology/inventory/sources", headers=oh, json={"name": "unsafe", "path": "/etc"}).status_code == 422
            created = api.post("/ecology/inventory/sources", headers=oh, json={"name": "Test inventory", "demo": True})
            assert created.status_code == 201, created.text
            sid = created.json()["id"]
            scan_path = f"/ecology/sources/{sid}/scans"
            asset_path = f"/ecology/sources/{sid}/assets"
            assessment_path = f"/ecology/sources/{sid}/assessments"
            assert api.post(assessment_path, headers=oh, json={}).status_code == 409
            assert api.post(scan_path, headers=xh, json={}).status_code == 404
            assert api.get(asset_path, headers=xh).status_code == 404
            assert api.put(asset_path, headers=oh, json={"path_or_name": "forged", "size_bytes": 0}).status_code == 409
            first = api.post(scan_path, headers=oh, json={"stale_days": 365})
            assert first.status_code == 201, first.text
            first = first.json()
            assert first["status"] == "completed" and first["assets_found"] == 7
            assert first["details"]["summary"]["duplicate_size_bytes"] > 0
            assert len(api.get(asset_path, headers=oh).json()) == 7
            assert api.get(f"/ecology/scans/{first['id']}", headers=xh).status_code == 404
            initial_assessment = api.post(assessment_path, headers=oh, json={"stale_days": 365})
            assert initial_assessment.status_code == 201, initial_assessment.text
            assert initial_assessment.json()["ecology_score"] == first["details"]["summary"]["ecology_score"]
            assert initial_assessment.json()["potential_optimization_bytes"] == first["details"]["summary"]["potential_optimization_bytes"]

            # Real change/deletion: retain prior snapshot and referenced asset row.
            folder = tmp_path / sid
            (folder / "orders_copy.csv").unlink()
            (folder / "orders.csv").write_text("new content")
            second = api.post(scan_path, headers=oh, json={}).json()
            assert second["status"] == "completed" and second["assets_found"] == 6
            rows = api.get(asset_path, headers=oh).json()
            assert len(rows) == 7 and any(a["path_or_name"] == "orders_copy.csv" and a["status"] == "MISSING" for a in rows)
            historical = api.get(f"/ecology/scans/{first['id']}", headers=oh).json()
            assert historical["details"] == first["details"]
            assert len(api.get(scan_path, headers=oh).json()) == 2
            assess = api.post(assessment_path, headers=oh, json={})
            assert assess.status_code == 201, assess.text
            assert assess.json()["assets_found"] == 6

            # Source gone: record an unsuccessful scan and reject stale assessment.
            folder.rename(tmp_path / "unavailable")
            failed = api.post(scan_path, headers=oh, json={}).json()
            assert failed["status"] == "failed"
            assert api.post(assessment_path, headers=oh, json={}).status_code == 409
            assert len(api.get(scan_path, headers=oh).json()) == 3
            logs = session.scalars(select(AuditLog).where(AuditLog.user_id == owner.id,
                                                         AuditLog.entity_type == "data_sources", AuditLog.action == "SCAN")).all()
            assert len(logs) == 3
    finally:
        app.dependency_overrides.clear()
        session.close()
        transaction.rollback()
        connection.close()
