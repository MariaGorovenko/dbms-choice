"""Week 2 audit and seed structure tests; writes roll back in test fixture."""
from sqlalchemy import select
from app.models import AuditLog, DBMS
from app.seed import DBMS_DATA, CRITERIA, TEMPLATES, CAPABILITIES
import uuid
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from app.main import app
from app.auth import get_db, password_hash, create_access_token
from app.database import engine
from app.models import User

DBMS_PAYLOAD = {"name": "AuditDB", "category": "relational", "description": "Test engine", "license_type": "open-source"}

@pytest.fixture
def ctx():
    connection = engine.connect()
    tx = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    def override_db():
        yield session
    app.dependency_overrides[get_db] = override_db
    try:
        with TestClient(app) as api:
            admin = User(email=f"admin-{uuid.uuid4().hex}@example.com", full_name="Admin", role="admin", password_hash=password_hash.hash("test-password-123"))
            session.add(admin)
            session.commit()
            yield api, session, {"Authorization": f"Bearer {create_access_token(admin)}"}, None, None
    finally:
        app.dependency_overrides.clear()
        session.close()
        tx.rollback()
        connection.close()


def test_seed_definitions_are_consistent():
    assert len(DBMS_DATA) == 5
    assert len({r[0] for r in DBMS_DATA}) == 5
    assert len(CRITERIA) == 7
    codes = {r[0] for r in CRITERIA}
    assert len(codes) == 7
    assert len(TEMPLATES) == 5
    for name, _, _, reqs in TEMPLATES:
        assert sum(float(r[2]) for r in reqs) == 1.0, name
        assert all(r[0] in codes for r in reqs)
    assert set(CAPABILITIES) == {r[0] for r in DBMS_DATA}


def test_audit_records_actor_and_changes(ctx):
    api, db, admin, analyst, _ = ctx
    payload = {**DBMS_PAYLOAD, "name": "AuditDB"}
    response = api.post("/dbms", json=payload, headers=admin)
    assert response.status_code == 201, response.text
    identifier = response.json()["id"]
    assert api.patch(f"/dbms/{identifier}", json={"description": "Changed"}, headers=admin).status_code == 200
    logs = db.scalars(select(AuditLog).where(AuditLog.entity_type == "dbms", AuditLog.entity_id == identifier).order_by(AuditLog.created_at)).all()
    assert {row.action for row in logs} >= {"CREATE", "UPDATE"}
    assert all(row.user_id is not None for row in logs)
    assert not any("password" in str(row.new_values).lower() for row in logs)
    assert api.delete(f"/dbms/{identifier}", headers=admin).status_code == 204
    assert db.scalar(select(AuditLog.id).where(AuditLog.entity_id == identifier, AuditLog.action == "DELETE")) is not None
