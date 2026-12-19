"""Retention policy evaluation and auditable demo-file operations."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

from sqlalchemy import select

from app.config import settings
from app.inventory_service import is_filesystem
from app.models import AuditLog, DataAsset, DataScan, DataSource, RetentionPolicy
from app.retention_files import archive_file, known_demo_asset

CONFIRM_TTL = timedelta(minutes=10)
ACTIONS = ("RETENTION_POLICY_CREATE", "RETENTION_POLICY_UPDATE", "RETENTION_ARCHIVE",
           "RETENTION_DELETE_CONFIRMED", "RETENTION_DELETE_STARTED", "RETENTION_DELETE", "RETENTION_ERROR")


def demo_source(source):
    return is_filesystem(source) and source.connection_config.get("demo") is True and source.is_active


def latest_complete(db, source_id):
    latest = db.scalar(select(DataScan).where(DataScan.source_id == source_id, DataScan.scan_type == "FILESYSTEM")
                       .order_by(DataScan.started_at.desc(), DataScan.id.desc()).limit(1))
    return latest is not None and latest.status == "completed"


def policies(db, source_id):
    return db.scalars(select(RetentionPolicy).where(RetentionPolicy.source_id == source_id)
                      .order_by(RetentionPolicy.created_at, RetentionPolicy.id)).all()


def assets(db, source_id):
    return db.scalars(select(DataAsset).where(DataAsset.source_id == source_id)
                      .order_by(DataAsset.path_or_name)).all()


def policy_dict(p):
    return {"id": str(p.id), "name": p.name, "asset_type": p.asset_type,
            "retention_days": p.retention_days, "action": p.action,
            "is_active": p.is_active, "requires_confirmation": p.requires_confirmation}


def applicable_policy(asset, rules):
    # A specific category overrides the general rule. In case of legacy
    # duplicates, select the longest period; ARCHIVE wins equal-period ties.
    matches = [p for p in rules if p.is_active and p.asset_type in (None, asset.asset_type)]
    return max(matches, key=lambda p: (p.asset_type is not None, p.retention_days,
                                       p.action == "ARCHIVE", str(p.id)), default=None)


def expired_policy(asset, rules, now):
    if asset.status != "ACTIVE" or asset.asset_type == "backup" or asset.modified_at_source is None:
        return None
    policy = applicable_policy(asset, rules)
    if policy is None or asset.modified_at_source > now - timedelta(days=policy.retention_days):
        return None
    return policy


def candidate(asset, rules, now):
    return expired_policy(asset, rules, now) if known_demo_asset(asset) else None


def candidate_dict(asset, policy):
    return {"asset_id": str(asset.id), "path": asset.path_or_name, "size_bytes": asset.size_bytes,
            "modified_at": asset.modified_at_source.isoformat(), "content_hash": asset.content_hash,
            "policy": policy_dict(policy),
            "expires_at": (asset.modified_at_source + timedelta(days=policy.retention_days)).isoformat()}


def record(db, source_id, actor_id, action, details, old=None):
    log = AuditLog(id=uuid4(), user_id=actor_id, action=action,
                   entity_type="retention", entity_id=source_id,
                   old_values=old, new_values=details)
    db.add(log)
    return log


def overview(db, source, now=None):
    now = now or datetime.now(timezone.utc)
    rules = policies(db, source.id)
    rows = assets(db, source.id)
    editable = bool(is_filesystem(source) and source.is_active)
    ready = editable and latest_complete(db, source.id)
    candidates = []
    if ready:
        for asset in rows:
            policy = expired_policy(asset, rules, now)
            if policy:
                candidates.append({**candidate_dict(asset, policy),
                                   "actionable": demo_source(source) and known_demo_asset(asset)})
    logs = db.scalars(select(AuditLog).where(AuditLog.entity_type == "retention",
                        AuditLog.entity_id == source.id, AuditLog.action.in_(ACTIONS))
                        .order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).limit(100)).all()
    return {"ready": ready, "demo": demo_source(source), "editable": editable, "policies": [policy_dict(p) for p in rules],
            "candidates": candidates,
            "candidate_bytes": sum(c["size_bytes"] for c in candidates),
            "archived_bytes": sum(a.size_bytes for a in rows if a.status == "ARCHIVED"),
            "deleted_bytes": sum(a.size_bytes for a in rows if a.status == "DELETED"),
            "assets": [{"id": str(a.id), "path": a.path_or_name, "size_bytes": a.size_bytes,
                        "status": a.status, "asset_type": a.asset_type,
                        "protected": not demo_source(source) or not known_demo_asset(a)} for a in rows],
            "activity": [{"id": str(log.id), "action": log.action, "actor_id": str(log.user_id) if log.user_id else None,
                          "created_at": log.created_at, "details": log.new_values} for log in logs]}


def lock_source(db, source_id):
    return db.scalar(select(DataSource).where(DataSource.id == source_id).with_for_update()
                     .execution_options(populate_existing=True))


def apply_archives(db, source, actor_id=None, now=None):
    """Caller holds source lock. Deletion is NEVER executed by this path."""
    result = {"archived": 0, "archived_bytes": 0, "errors": 0}
    if not demo_source(source) or not latest_complete(db, source.id):
        return result
    now = now or datetime.now(timezone.utc)
    rules = policies(db, source.id)
    for asset in assets(db, source.id):
        policy = candidate(asset, rules, now)
        # A prior physical move may have succeeded even though the transaction
        # failed. Recover only a verified archive for a previously missing row.
        if policy is None and asset.status == "MISSING" and known_demo_asset(asset) and asset.modified_at_source:
            match = applicable_policy(asset, rules)
            if match and asset.modified_at_source <= now - timedelta(days=match.retention_days):
                policy = match
        if policy is None or policy.action != "ARCHIVE" or policy.requires_confirmation:
            continue
        details = candidate_dict(asset, policy)
        try:
            archive_file(Path(settings.inventory_root), source.id, asset, recovery_only=asset.status == "MISSING")
        except FileNotFoundError:
            if asset.status == "MISSING":
                continue
            result["errors"] += 1
            record(db, source.id, actor_id, "RETENTION_ERROR", {**details, "reason": "archive_failed"})
            continue
        except OSError:
            result["errors"] += 1
            record(db, source.id, actor_id, "RETENTION_ERROR", {**details, "reason": "archive_failed"})
            continue
        asset.status = "ARCHIVED"
        record(db, source.id, actor_id, "RETENTION_ARCHIVE", {**details, "archive": f".retention/{asset.id}",
               "trigger": "scheduler" if actor_id is None else "manual"})
        result["archived"] += 1
        result["archived_bytes"] += asset.size_bytes
    return result


def delete_candidate(db, source, asset_id, now):
    if not demo_source(source) or not latest_complete(db, source.id):
        return None
    asset = db.get(DataAsset, asset_id, populate_existing=True)
    if asset is None or asset.source_id != source.id:
        return None
    policy = candidate(asset, policies(db, source.id), now)
    if policy is None or policy.action != "DELETE":
        return None
    return asset, policy


def confirmation_matches(log, source, actor_id, details, now):
    return (log is not None and log.action == "RETENTION_DELETE_CONFIRMED"
            and log.entity_type == "retention" and log.entity_id == source.id
            and log.user_id == actor_id and log.new_values == details
            and now - CONFIRM_TTL <= log.created_at <= now)
