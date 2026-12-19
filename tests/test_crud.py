"""Integration tests. Requires migrated PostgreSQL; rolls back all test writes."""
import uuid
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from app.main import app
from app.auth import get_db, password_hash, create_access_token
from app.database import engine
from app.models import User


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
            analyst = User(email=f"analyst-{uuid.uuid4().hex}@example.com", full_name="Analyst", role="analyst", password_hash=password_hash.hash("test-password-123"))
            admin = User(email=f"admin-{uuid.uuid4().hex}@example.com", full_name="Admin", role="admin", password_hash=password_hash.hash("test-password-123"))
            outsider = User(email=f"other-{uuid.uuid4().hex}@example.com", full_name="Other", role="analyst", password_hash=password_hash.hash("test-password-123"))
            session.add_all([analyst, admin, outsider])
            session.commit()
            def headers(user):
                return {"Authorization": f"Bearer {create_access_token(user)}"}
            yield api, session, headers(admin), headers(analyst), headers(outsider)
    finally:
        app.dependency_overrides.clear()
        session.close()
        tx.rollback()
        connection.close()


DBMS_PAYLOAD = {"name": "TestDB", "category": "relational", "description": "Test engine", "license_type": "open-source", "official_url": "https://example.com", "is_active": True}
CRITERION_PAYLOAD = {"code": "test_transactions", "name": "Transactions", "category": "reliability", "description": "ACID support", "value_type": "boolean", "direction": "MAX"}


def test_dbms_admin_crud_and_permissions(ctx):
    api, _, admin, analyst, _ = ctx
    assert api.get("/dbms").status_code == 401
    assert api.post("/dbms", json=DBMS_PAYLOAD, headers=analyst).status_code == 403
    created = api.post("/dbms", json=DBMS_PAYLOAD, headers=admin)
    assert created.status_code == 201, created.text
    identifier = created.json()["id"]
    assert api.post("/dbms", json=DBMS_PAYLOAD, headers=admin).status_code == 409
    assert api.get("/dbms?q=Test", headers=analyst).json()[0]["id"] == identifier
    assert api.patch(f"/dbms/{identifier}", json={"description": "Updated"}, headers=admin).json()["description"] == "Updated"
    assert api.patch(f"/dbms/{identifier}", json={"name": None}, headers=admin).status_code == 422
    assert api.delete(f"/dbms/{identifier}", headers=admin).status_code == 204
    assert api.get(f"/dbms/{identifier}", headers=analyst).status_code == 404


def test_criteria_and_typed_values(ctx):
    api, _, admin, analyst, _ = ctx
    d = api.post("/dbms", json=DBMS_PAYLOAD, headers=admin).json()["id"]
    c = api.post("/criteria", json=CRITERION_PAYLOAD, headers=admin)
    assert c.status_code == 201, c.text
    cid = c.json()["id"]
    assert api.put(f"/dbms/{d}/values/{cid}", json={"value_numeric": 1}, headers=admin).status_code == 422
    put = api.put(f"/dbms/{d}/values/{cid}", json={"value_bool": False, "source_url": "https://example.com"}, headers=admin)
    assert put.status_code == 200, put.text
    assert put.json()["value_bool"] is False
    assert len(api.get(f"/dbms/{d}/values", headers=analyst).json()) == 1
    assert api.patch(f"/criteria/{cid}", json={"value_type": "numeric"}, headers=admin).status_code == 409
    assert api.delete(f"/dbms/{d}/values/{cid}", headers=admin).status_code == 204
    assert api.delete(f"/criteria/{cid}", headers=admin).status_code == 204


def test_profiles_ownership_requirements_and_templates(ctx):
    api, session, admin, analyst, outsider = ctx
    c = api.post("/criteria", json=CRITERION_PAYLOAD, headers=admin).json()["id"]
    p = api.post("/profiles", json={"name": "Shop", "scenario_type": "e_commerce"}, headers=analyst)
    assert p.status_code == 201, p.text
    pid = p.json()["id"]
    assert api.get(f"/profiles/{pid}", headers=outsider).status_code == 404
    assert api.patch(f"/profiles/{pid}", json={"name": "Hacked"}, headers=outsider).status_code == 404
    assert api.get(f"/profiles/{pid}", headers=admin).status_code == 200
    req = api.put(f"/profiles/{pid}/requirements/{c}", json={"target_bool": True, "weight": "0.30000", "is_mandatory": True}, headers=analyst)
    assert req.status_code == 200, req.text
    assert api.put(f"/profiles/{pid}/requirements/{c}", json={"target_numeric": 1, "weight": "0.3"}, headers=analyst).status_code == 422
    assert len(api.get(f"/profiles/{pid}/requirements", headers=analyst).json()) == 1
    assert api.delete(f"/profiles/{pid}/requirements/{c}", headers=outsider).status_code == 404
    assert api.delete(f"/profiles/{pid}", headers=analyst).status_code == 204
    assert api.get(f"/profiles/{pid}", headers=analyst).status_code == 404


def test_profile_deletion_preserves_ecology_registry_and_history(ctx):
    api, _, admin, analyst, outsider = ctx
    p = api.post("/profiles", json={"name": "Protected history", "scenario_type": "ecology_inventory"}, headers=analyst)
    assert p.status_code == 201, p.text
    pid = p.json()["id"]
    source = api.post("/ecology/sources", json={"name": "Protected source", "profile_id": pid}, headers=analyst)
    assert source.status_code == 201, source.text
    sid = source.json()["id"]
    path = f"/ecology/sources/{sid}"
    asset = api.post(path + "/assets", json={"path_or_name": "report.json", "size_bytes": 123}, headers=analyst)
    assert asset.status_code == 201, asset.text
    assessment = api.post(path + "/assessments", json={}, headers=analyst)
    assert assessment.status_code == 201, assessment.text
    aid = assessment.json()["assessment_id"]
    detail = f"/ecology/assessments/{aid}"
    before = api.get(detail, headers=analyst)
    assert before.status_code == 200, before.text
    assert api.delete(f"/profiles/{pid}", headers=outsider).status_code == 404
    assert api.delete(f"/profiles/{pid}", headers=analyst).status_code == 409
    assert api.delete(f"/profiles/{pid}", headers=admin).status_code == 409
    assert api.get(f"/profiles/{pid}", headers=analyst).status_code == 200
    assert api.get(path + "/assets", headers=analyst).json() == [asset.json()]
    after = api.get(detail, headers=analyst)
    assert after.status_code == 200 and after.json() == before.json()
