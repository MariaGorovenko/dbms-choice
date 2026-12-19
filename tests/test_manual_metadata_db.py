"""Real PostgreSQL API integration; rollback-only writes."""
from uuid import uuid4
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from sqlalchemy import select
from app.auth import get_db, create_access_token, password_hash
from app.database import engine
from app.main import app
from app.models import AuditLog, User


def test_manual_metadata_crud_and_audit():
    connection = engine.connect()
    transaction = connection.begin()
    db = Session(bind=connection, join_transaction_mode="create_savepoint")
    app.dependency_overrides[get_db] = lambda: db
    try:
        users = [User(email=f"{uuid4()}@example.com", full_name=role, role=role,
                      password_hash=password_hash.hash("synthetic-test-password"))
                 for role in ("analyst", "analyst", "admin")]
        db.add_all(users)
        db.commit()
        owner, other, admin = ({"Authorization": f"Bearer {create_access_token(u)}"} for u in users)
        with TestClient(app) as api:
            created = api.post("/ecology/sources", headers=owner, json={"name":"Manual test"})
            assert created.status_code == 201, created.text
            path = f"/ecology/sources/{created.json()['id']}/assets"
            data = {"path_or_name":"report.json", "size_bytes":123, "asset_type":"report"}
            assert api.post(path, headers=other, json=data).status_code == 404
            assert api.post(path, headers=owner, json={**data,"size_bytes":-1}).status_code == 422
            result = api.post(path, headers=owner, json=data)
            assert result.status_code == 201, result.text
            asset = result.json()["id"]
            assert api.post(path, headers=owner, json=data).status_code == 409
            detail = path + "/" + asset
            assert api.put(detail, headers=owner, json={**data,"path_or_name":"new.json","size_bytes":456}).status_code == 200
            assert api.get(path, headers=owner).json()[0]["size_bytes"] == 456
            assert api.delete(detail, headers=other).status_code == 404
            assert api.delete(detail, headers=owner).status_code == 204
            assert api.get(path, headers=owner).json() == []
            assert api.get("/admin/audit", headers=owner).status_code == 403
            log = api.get("/admin/audit", headers=admin, params={"q":"data_assets"}).json()
            assert {x["action"] for x in log if x["entity_id"] == asset} == {"CREATE","UPDATE","DELETE"}
            assert db.scalar(select(AuditLog).where(AuditLog.entity_id == asset, AuditLog.action == "DELETE")).user_id == users[0].id
    finally:
        app.dependency_overrides.clear()
        db.close()
        transaction.rollback()
        connection.close()
