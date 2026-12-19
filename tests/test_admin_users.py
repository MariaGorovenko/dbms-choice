"""Role-management unit tests; no database required."""
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.admin_users import change_role
from app.main import app


def user(role="admin", active=True):
    return SimpleNamespace(id=uuid4(), role=role, is_active=active)


def test_directory_requires_authentication():
    assert TestClient(app).get("/admin/users").status_code == 401


def test_last_admin_blocked():
    actor = user()
    db = MagicMock()
    db.get.return_value = actor
    db.scalar.return_value = 1
    with pytest.raises(HTTPException) as exc:
        change_role(db, actor, actor.id, "analyst")
    assert exc.value.status_code == 409
    assert "last active" in exc.value.detail
    db.commit.assert_not_called()
    assert actor.role == "admin"


def test_self_change_blocked_even_with_other_admin():
    actor = user()
    db = MagicMock()
    db.get.return_value = actor
    db.scalar.return_value = 2
    with pytest.raises(HTTPException) as exc:
        change_role(db, actor, actor.id, "analyst")
    assert exc.value.status_code == 409
    db.commit.assert_not_called()


def test_role_rechecked_under_lock():
    actor = user()
    db = MagicMock()
    db.get.return_value = user("analyst")
    with pytest.raises(HTTPException) as exc:
        change_role(db, actor, uuid4(), "admin")
    assert exc.value.status_code == 403
    db.execute.assert_called_once()
    db.commit.assert_not_called()


def test_successful_change_and_actor():
    actor = user()
    target = user("analyst")
    db = MagicMock()
    db.info = {}
    db.get.side_effect = [actor, target]
    assert change_role(db, actor, target.id, "admin") is target
    assert target.role == "admin"
    assert db.info["actor_id"] == actor.id
    db.commit.assert_called_once()


def test_missing_user():
    actor = user()
    db = MagicMock()
    db.get.side_effect = [actor, None]
    with pytest.raises(HTTPException) as exc:
        change_role(db, actor, uuid4(), "admin")
    assert exc.value.status_code == 404
    db.commit.assert_not_called()
