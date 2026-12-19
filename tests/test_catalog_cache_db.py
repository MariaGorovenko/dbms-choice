"""Real PostgreSQL/Redis integration test; requires migration 0004.

The test creates an isolated revision in a rolled-back transaction, deletes
only its own Redis keys and never flushes the shared cache.
"""
from uuid import uuid4

from fastapi.testclient import TestClient
from redis import Redis
from sqlalchemy.orm import Session

from app.auth import create_access_token, get_db, password_hash
from app.catalog_cache import cache_key, cache_revision
from app.config import settings
from app.database import engine
from app.main import app
from app.models import DBMS, User


def test_catalog_cache_hit_transactional_invalidation_and_ttl():
    connection = engine.connect()
    transaction = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    app.dependency_overrides[get_db] = lambda: session
    keys = []
    try:
        suffix = uuid4().hex
        admin = User(email=f"cache-{suffix}@example.com", full_name="Cache Test",
                     password_hash=password_hash.hash("synthetic-test-password"), role="admin")
        obj = DBMS(name=f"Cache-{suffix}", category="relational", description="Initial",
                   license_type="test", is_active=True)
        session.add_all([admin, obj])
        session.commit()
        identifier = str(obj.id)
        headers = {"Authorization": f"Bearer {create_access_token(admin)}"}
        params = {"limit": 100, "sort": "created_at", "descending": True}
        redis_params = {"limit": 100, "sort": "created_at", "descending": True}
        with Redis.from_url(settings.redis_url, socket_connect_timeout=1, socket_timeout=1) as redis, TestClient(app) as api:
            v1 = cache_revision(session)
            k1 = cache_key(v1, "dbms", redis_params)
            keys.append(k1)
            first = api.get("/dbms", params=params, headers=headers)
            assert first.status_code == 200, first.text
            assert any(row["id"] == identifier and row["description"] == "Initial" for row in first.json())
            assert redis.get(k1) is not None
            assert 0 < redis.ttl(k1) <= settings.catalog_cache_ttl_seconds
            assert api.get("/dbms", params=params, headers=headers).json() == first.json()

            # Invalidate through the real API and PostgreSQL statement trigger.
            edited = api.patch(f"/dbms/{identifier}", json={"description": "Updated"}, headers=headers)
            assert edited.status_code == 200, edited.text
            v2 = cache_revision(session)
            assert v1 != v2
            k2 = cache_key(v2, "dbms", redis_params)
            keys.append(k2)
            fresh = api.get("/dbms", params=params, headers=headers)
            assert fresh.status_code == 200
            assert any(row["id"] == identifier and row["description"] == "Updated" for row in fresh.json())
            assert redis.get(k2) is not None

            # A direct ORM update (as in an import) also invalidates the reference.
            obj.description = "Imported"
            session.commit()
            v3 = cache_revision(session)
            assert v3 != v2
            keys.append(cache_key(v3, "dbms", redis_params))
            assert any(row["id"] == identifier and row["description"] == "Imported"
                       for row in api.get("/dbms", params=params, headers=headers).json())
    finally:
        try:
            if keys:
                with Redis.from_url(settings.redis_url, socket_connect_timeout=1, socket_timeout=1) as redis:
                    redis.delete(*keys)
        finally:
            app.dependency_overrides.clear()
            session.close()
            transaction.rollback()
            connection.close()
