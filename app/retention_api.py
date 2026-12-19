"""Administrative lifecycle operations with explicit deletion confirmation."""
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, text

from app.auth import require_role
from app.config import settings
from app.ecology_api import DB, Actor, _source
from app.models import AuditLog, RetentionPolicy, User
from app import retention
from app.inventory_service import is_filesystem
from app.retention_files import delete_file

router = APIRouter(prefix="/ecology/sources/{source_id}/retention", tags=["Lifecycle"])
Admin = Annotated[User, Depends(require_role("admin"))]


class PolicyIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=150)
    asset_type: Literal["export", "report", "other"] | None = None
    retention_days: int = Field(ge=1, le=36500)
    action: Literal["ARCHIVE", "DELETE"]
    is_active: bool = True


class ConfirmIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    asset_id: UUID
    content_hash: str = Field(min_length=64, max_length=64)
    confirmed: Literal[True]


class DeleteIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    asset_id: UUID
    confirmation_id: UUID


def admin_source(db, source_id, admin, *, require_demo=True):
    # Serialize authorization with role changes and serialize all filesystem
    # mutations, scans, assessments and policy changes per source.
    db.execute(text("SELECT pg_advisory_xact_lock(168421, 1)"))
    current = db.get(User, admin.id, populate_existing=True)
    if current is None or not current.is_active or current.role != "admin":
        raise HTTPException(403, "Insufficient permissions")
    _source(db, source_id, current)
    source = retention.lock_source(db, source_id)
    if source is None or not is_filesystem(source) or not source.is_active:
        raise HTTPException(409, "Active filesystem source required")
    if require_demo and not retention.demo_source(source):
        raise HTTPException(409, "Active demo filesystem source required")
    return source


@router.get("")
def view(source_id: UUID, db: DB, actor: Actor):
    source = _source(db, source_id, actor)
    if not is_filesystem(source):
        raise HTTPException(409, "Filesystem source required")
    return retention.overview(db, source)


def save_policy(db, source, admin, data, policy=None):
    rules = retention.policies(db, source.id)
    if any(p.asset_type == data.asset_type and (policy is None or p.id != policy.id) for p in rules):
        raise HTTPException(409, "Policy for this category already exists; edit it")
    old = retention.policy_dict(policy) if policy else None
    created = policy is None
    if created:
        policy = RetentionPolicy(id=uuid4(), source_id=source.id)
        db.add(policy)
    for key, value in data.model_dump().items():
        setattr(policy, key, value)
    policy.requires_confirmation = data.action == "DELETE"
    details = retention.policy_dict(policy)
    retention.record(db, source.id, admin.id, "RETENTION_POLICY_CREATE" if created else "RETENTION_POLICY_UPDATE",
                     details, old=old)
    db.commit()
    return details


@router.post("/policies", status_code=201)
def create_policy(source_id: UUID, data: PolicyIn, db: DB, admin: Admin):
    source = admin_source(db, source_id, admin, require_demo=False)
    return save_policy(db, source, admin, data)


@router.put("/policies/{policy_id}")
def update_policy(source_id: UUID, policy_id: UUID, data: PolicyIn, db: DB, admin: Admin):
    source = admin_source(db, source_id, admin, require_demo=False)
    policy = db.get(RetentionPolicy, policy_id)
    if policy is None or policy.source_id != source.id:
        raise HTTPException(404, "Policy not found")
    return save_policy(db, source, admin, data, policy)


@router.post("/apply")
def apply(source_id: UUID, db: DB, admin: Admin):
    source = admin_source(db, source_id, admin)
    if not retention.latest_complete(db, source.id):
        raise HTTPException(409, "Complete inventory first")
    result = retention.apply_archives(db, source, admin.id)
    db.commit()
    return result


@router.post("/confirm", status_code=201)
def confirm(source_id: UUID, data: ConfirmIn, db: DB, admin: Admin):
    source = admin_source(db, source_id, admin)
    now = datetime.now(timezone.utc)
    selected = retention.delete_candidate(db, source, data.asset_id, now)
    if selected is None:
        raise HTTPException(409, "No eligible deletion candidate")
    asset, policy = selected
    if asset.content_hash != data.content_hash:
        raise HTTPException(409, "Metadata changed; refresh and confirm again")
    details = retention.candidate_dict(asset, policy)
    log = retention.record(db, source.id, admin.id, "RETENTION_DELETE_CONFIRMED", details)
    identifier = str(log.id)
    db.commit()
    return {"confirmation_id": identifier, "expires_in_seconds": int(retention.CONFIRM_TTL.total_seconds())}


@router.post("/delete")
def execute_delete(source_id: UUID, data: DeleteIn, db: DB, admin: Admin):
    source = admin_source(db, source_id, admin)
    now = datetime.now(timezone.utc)
    selected = retention.delete_candidate(db, source, data.asset_id, now)
    if selected is None:
        raise HTTPException(409, "No eligible deletion candidate")
    asset, policy = selected
    details = retention.candidate_dict(asset, policy)
    log = db.get(AuditLog, data.confirmation_id)
    if not retention.confirmation_matches(log, source, admin.id, details, now):
        raise HTTPException(409, "Confirmation missing, expired or changed")
    used = db.scalar(select(AuditLog.id).where(AuditLog.entity_type == "retention",
                    AuditLog.action == "RETENTION_DELETE_STARTED", AuditLog.entity_id == source.id,
                    AuditLog.new_values["confirmation_id"].astext == str(data.confirmation_id)).limit(1))
    if used is not None:
        raise HTTPException(409, "Confirmation already used")
    # Commit the one-time intent BEFORE the irreversible filesystem action.
    # A process crash cannot silently reuse the confirmation. Acquiring the
    # locks again and revalidating protects against intervening policy changes.
    intent = {**details, "confirmation_id": str(data.confirmation_id)}
    retention.record(db, source.id, admin.id, "RETENTION_DELETE_STARTED", intent)
    db.commit()
    source = admin_source(db, source_id, admin)
    now = datetime.now(timezone.utc)
    selected = retention.delete_candidate(db, source, data.asset_id, now)
    if selected is None:
        raise HTTPException(409, "Candidate changed; confirm again")
    asset, policy = selected
    current_details = retention.candidate_dict(asset, policy)
    log = db.get(AuditLog, data.confirmation_id)
    if not retention.confirmation_matches(log, source, admin.id, current_details, now):
        raise HTTPException(409, "Candidate or confirmation changed")
    details = intent
    try:
        delete_file(Path(settings.inventory_root), source.id, asset)
    except OSError:
        retention.record(db, source.id, admin.id, "RETENTION_ERROR", {**details, "reason": "delete_failed"})
        db.commit()
        raise HTTPException(409, "File missing, changed or protected; scan again") from None
    asset.status = "DELETED"
    retention.record(db, source.id, admin.id, "RETENTION_DELETE", details)
    db.commit()
    return {"status": "DELETED", "deleted_bytes": details["size_bytes"]}
