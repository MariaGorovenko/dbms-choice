"""Fail-open Redis cache for reference-list API responses, not for ranking.

A PostgreSQL revision changes in the same transaction as every catalog write.
Keys from earlier revisions are never read again and expire automatically.
This also handles concurrent writes, direct verified-catalog imports and
temporary Redis outages without relying on a best-effort DELETE.
"""
import hashlib
import json
from collections.abc import Callable
from uuid import UUID

from pydantic import TypeAdapter, ValidationError
from redis import Redis
from redis.backoff import NoBackoff
from redis.exceptions import RedisError
from redis.retry import Retry
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import CatalogCacheRevision

PREFIX = "dbms-choice:catalog:v1"


def cache_revision(db: Session) -> UUID | None:
    return db.scalar(select(CatalogCacheRevision.version).where(CatalogCacheRevision.id == 1))


def cache_key(revision: UUID, namespace: str, params: dict) -> str:
    query = json.dumps(params, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    digest = hashlib.sha256(query.encode("utf-8")).hexdigest()[:24]
    return f"{PREFIX}:{revision}:{namespace}:{digest}"


def redis_client():
    # No retry cascade: Redis failure must not prevent reading from PostgreSQL.
    return Redis.from_url(settings.redis_url, socket_connect_timeout=0.25,
                          socket_timeout=0.25, retry=Retry(NoBackoff(), 0))


def cached_reference(db: Session, namespace: str, params: dict, adapter: TypeAdapter,
                     load: Callable[[], list]):
    version = cache_revision(db)
    if version is None:
        return load()
    key = cache_key(version, namespace, params)
    try:
        with redis_client() as client:
            raw = client.get(key)
            if raw is not None:
                try:
                    return adapter.validate_json(raw)
                except (ValidationError, ValueError, TypeError):
                    # Corrupt or incompatible cache content is never served.
                    pass
    except RedisError:
        return load()

    rows = load()
    # READ COMMITTED may observe a concurrent catalog change between SELECTs.
    # Never put rows from a different revision into this cache entry.
    if cache_revision(db) != version:
        return rows
    validated = adapter.validate_python(rows, from_attributes=True)
    try:
        with redis_client() as client:
            client.set(key, adapter.dump_json(validated), ex=settings.catalog_cache_ttl_seconds)
    except RedisError:
        pass
    return validated
