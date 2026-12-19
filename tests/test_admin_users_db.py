"""Real PostgreSQL role-management API test; all writes roll back."""
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import create_access_token, get_db, password_hash
from app.database import engine
from app.main import app
from app.models import AuditLog, User


def test_user_management_permissions_persistence_and_audit():
    connection = engine.connect()
    transaction = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    app.dependency_overrides[get_db] = lambda: session
    try:
        suffix = uuid4().hex
        hash_value = password_hash.hash("synthetic-test-password")
        admin = User(email=f"admin-{suffix}@example.com", full_name="Test admin", password_hash=hash_value, role="admin")
        target = User(email=f"analyst-{suffix}@example.com", full_name="Test analyst", password_hash=hash_value, role="analyst")
        session.add_all([admin, target])
        session.commit()
        def headers(user):
            return {"Authorization": f"Bearer {create_access_token(user)}"}
        aid, tid = admin.id, target.id
        ah, th = headers(admin), headers(target)
        with TestClient(app) as api:
            path = f"/admin/users/{tid}/role"
            assert api.get("/admin/users", headers=th).status_code == 403
            assert api.patch(path, json={"role": "admin"}, headers=th).status_code == 403
            result = api.get("/admin/users", params={"q": suffix}, headers=ah)
            assert result.status_code == 200
            assert result.json()["total"] == 2
            assert all("password_hash" not in row for row in result.json()["items"])
            assert api.patch(path, json={"role": "owner"}, headers=ah).status_code == 422
            assert api.patch(path, json={"role": "admin", "is_active": False}, headers=ah).status_code == 422
            assert api.patch(f"/admin/users/{uuid4()}/role", json={"role": "admin"}, headers=ah).status_code == 404
            assert api.patch(f"/admin/users/{aid}/role", json={"role": "analyst"}, headers=ah).status_code == 409
            assert api.patch(path, json={"role": "admin"}, headers=ah).json()["role"] == "admin"
            assert api.get("/admin/users", headers=th).status_code == 200
            session.expire_all()
            assert session.get(User, tid).role == "admin"
            log = session.scalar(select(AuditLog).where(AuditLog.user_id == aid, AuditLog.entity_id == tid,
                                                        AuditLog.action == "UPDATE", AuditLog.entity_type == "users"))
            assert log.old_values == {"role": "analyst"}
            assert log.new_values == {"role": "admin"}
            assert api.patch(path, json={"role": "analyst"}, headers=ah).json()["role"] == "analyst"
            assert api.get("/admin/users", headers=th).status_code == 403
    finally:
        app.dependency_overrides.clear()
        session.close()
        transaction.rollback()
        connection.close()
