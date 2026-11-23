"""Integration tests against the running PostgreSQL test transaction.

Run in the Docker API container after `alembic upgrade head`.
"""
import uuid
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from app.main import app
from app.auth import get_db, password_hash
from app.database import engine
from app.models import User


@pytest.fixture
def client():
    connection = engine.connect()
    transaction = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")

    def override_db():
        yield session

    app.dependency_overrides[get_db] = override_db
    try:
        with TestClient(app) as test_client:
            yield test_client, session
    finally:
        app.dependency_overrides.clear()
        session.close()
        transaction.rollback()
        connection.close()


def test_register_login_me_and_duplicate(client):
    api, _ = client
    email = f"user-{uuid.uuid4().hex}@example.com"
    response = api.post("/auth/register", json={"email": email.upper(), "full_name": "Test Analyst", "password": "long-test-password-123"})
    assert response.status_code == 201, response.text
    assert response.json()["role"] == "analyst"
    assert response.json()["email"] == email
    assert "password_hash" not in response.json()
    assert api.post("/auth/register", json={"email": email, "full_name": "Again", "password": "long-test-password-123"}).status_code == 409
    assert api.post("/auth/login", data={"username": email, "password": "wrong-password"}).status_code == 401
    token_response = api.post("/auth/login", data={"username": email, "password": "long-test-password-123"})
    assert token_response.status_code == 200, token_response.text
    token = token_response.json()["access_token"]
    assert api.get("/auth/me").status_code == 401
    me = api.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["email"] == email
    assert api.get("/auth/admin-check", headers={"Authorization": f"Bearer {token}"}).status_code == 403


def test_admin_access_and_disabled_account(client):
    api, session = client
    admin = User(email=f"admin-{uuid.uuid4().hex}@example.com", full_name="Admin", password_hash=password_hash.hash("admin-test-password-123"), role="admin")
    session.add(admin)
    session.commit()
    response = api.post("/auth/login", data={"username": admin.email, "password": "admin-test-password-123"})
    assert response.status_code == 200
    headers = {"Authorization": f"Bearer {response.json()['access_token']}"}
    assert api.get("/auth/admin-check", headers=headers).status_code == 200
    admin.is_active = False
    session.commit()
    assert api.get("/auth/me", headers=headers).status_code == 401
    assert api.post("/auth/login", data={"username": admin.email, "password": "admin-test-password-123"}).status_code == 401


def test_validation_and_bad_token(client):
    api, _ = client
    assert api.post("/auth/register", json={"email": "invalid", "full_name": "Test", "password": "short"}).status_code == 422
    assert api.get("/auth/me", headers={"Authorization": "Bearer invalid.token"}).status_code == 401
