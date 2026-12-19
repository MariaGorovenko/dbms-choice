"""Redis cache unit tests without external services."""
from contextlib import contextmanager
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from pydantic import TypeAdapter
from redis.exceptions import ConnectionError as RedisConnectionError

from app import catalog_cache as cache

ADAPTER = TypeAdapter(list[str])


@pytest.fixture
def setup(monkeypatch):
    version = uuid4()
    db = MagicMock()
    db.scalar.return_value = version
    redis = MagicMock()
    redis.get.return_value = None

    @contextmanager
    def client():
        yield redis

    monkeypatch.setattr(cache, "redis_client", client)
    loader = MagicMock(return_value=["PostgreSQL", "MySQL"])
    return db, redis, loader, version


def test_cache_miss_stores_valid_json_with_ttl(setup):
    db, redis, load, version = setup
    assert cache.cached_reference(db, "dbms", {"limit": 100}, ADAPTER, load) == ["PostgreSQL", "MySQL"]
    key = cache.cache_key(version, "dbms", {"limit": 100})
    redis.set.assert_called_once_with(key, b'["PostgreSQL","MySQL"]', ex=cache.settings.catalog_cache_ttl_seconds)
    load.assert_called_once()


def test_cache_hit_does_not_load_catalog(setup):
    db, redis, load, _ = setup
    redis.get.return_value = b'["PostgreSQL"]'
    assert cache.cached_reference(db, "dbms", {}, ADAPTER, load) == ["PostgreSQL"]
    load.assert_not_called()
    redis.set.assert_not_called()


def test_revision_change_invalidates_old_keys(setup):
    db, redis, load, version = setup
    old_key = cache.cache_key(version, "dbms", {})
    db.scalar.return_value = uuid4()
    redis.get.side_effect = lambda key: b'["OLD"]' if key == old_key else None
    assert cache.cached_reference(db, "dbms", {}, ADAPTER, load) == ["PostgreSQL", "MySQL"]
    assert redis.get.call_args.args[0] != old_key
    load.assert_called_once()


def test_concurrent_revision_change_prevents_stale_write(setup):
    db, redis, load, version = setup
    db.scalar.side_effect = [version, uuid4()]
    assert cache.cached_reference(db, "dbms", {}, ADAPTER, load) == ["PostgreSQL", "MySQL"]
    redis.set.assert_not_called()


def test_redis_unavailable_falls_back_to_database(setup):
    db, redis, load, _ = setup
    redis.get.side_effect = RedisConnectionError("unavailable")
    assert cache.cached_reference(db, "criteria", {}, ADAPTER, load) == ["PostgreSQL", "MySQL"]
    load.assert_called_once()


def test_redis_write_failure_does_not_break_response(setup):
    db, redis, load, _ = setup
    redis.set.side_effect = RedisConnectionError("unavailable")
    assert cache.cached_reference(db, "dbms", {}, ADAPTER, load) == ["PostgreSQL", "MySQL"]


def test_corrupt_value_is_reloaded(setup):
    db, redis, load, _ = setup
    redis.get.return_value = b'{"invalid": true}'
    assert cache.cached_reference(db, "dbms", {}, ADAPTER, load) == ["PostgreSQL", "MySQL"]
    redis.set.assert_called_once()


def test_no_revision_bypasses_cache(setup):
    db, redis, load, _ = setup
    db.scalar.return_value = None
    assert cache.cached_reference(db, "dbms", {}, ADAPTER, load) == ["PostgreSQL", "MySQL"]
    redis.get.assert_not_called()


def test_query_key_separates_reference_types_and_parameters():
    version = uuid4()
    assert cache.cache_key(version, "dbms", {"a": 1, "b": 2}) == cache.cache_key(version, "dbms", {"b": 2, "a": 1})
    assert cache.cache_key(version, "dbms", {"limit": 50}) != cache.cache_key(version, "dbms", {"limit": 100})
    assert cache.cache_key(version, "dbms", {}) != cache.cache_key(version, "criteria", {})
