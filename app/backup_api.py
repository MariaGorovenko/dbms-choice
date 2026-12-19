"""Admin-only async job queue; API has no access to PGDATA, repository or Docker."""
from typing import Annotated, Literal
from uuid import UUID, uuid4
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select, text
from sqlalchemy.orm import Session
from app.auth import get_db, require_role
from app.models import AuditLog, BackupRecord, User

router = APIRouter(prefix="/admin/backups", tags=["Administration"])
DB = Annotated[Session, Depends(get_db)]
Admin = Annotated[User, Depends(require_role("admin"))]


class BackupIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    backup_type: Literal["FULL", "INCREMENTAL"]


class OperationIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["VERIFY", "RESTORE", "CORRUPTION_TEST"]


def view(row):
    return {key: getattr(row, key) for key in ("id", "backup_type", "parent_backup_id", "storage_path",
        "checksum", "size_bytes", "status", "pending_action", "created_at", "verified_at", "restored_at", "details")}


def guard_queue(db):
    db.execute(text("SELECT pg_advisory_xact_lock(168421, 9)"))
    if db.scalar(select(BackupRecord.id).where(BackupRecord.status.in_(("QUEUED", "RUNNING"))).limit(1)):
        raise HTTPException(409, "A backup operation is already in progress")


def record_request(db, row, admin, action):
    row.requested_by = admin.id
    row.pending_action = action
    row.status = "QUEUED"
    db.add(AuditLog(user_id=admin.id, entity_type="backup_records", entity_id=row.id,
                    action="BACKUP_REQUEST", new_values={"operation": action, "type": row.backup_type}))
    db.commit()
    db.refresh(row)
    return view(row)


@router.get("")
def list_backups(db: DB, _: Admin, limit: int = Query(100, ge=1, le=100),
                 offset: int = Query(0, ge=0)):
    rows = db.scalars(select(BackupRecord).order_by(BackupRecord.created_at.desc(), BackupRecord.id.desc())
                      .offset(offset).limit(limit)).all()
    return [view(row) for row in rows]


@router.post("", status_code=202)
def queue_backup(data: BackupIn, db: DB, admin: Admin):
    guard_queue(db)
    if data.backup_type == "INCREMENTAL" and not db.scalar(select(BackupRecord.id).where(
            BackupRecord.backup_type == "FULL", BackupRecord.status == "AVAILABLE").limit(1)):
        raise HTTPException(409, "Create a successful full backup first")
    row = BackupRecord(id=uuid4(), backup_type=data.backup_type, storage_path="", checksum="",
                       size_bytes=0, details={}, status="QUEUED")
    db.add(row)
    return record_request(db, row, admin, "BACKUP")


@router.post("/{backup_id}/operations", status_code=202)
def queue_operation(backup_id: UUID, data: OperationIn, db: DB, admin: Admin):
    guard_queue(db)
    row = db.get(BackupRecord, backup_id)
    if row is None:
        raise HTTPException(404, "Backup not found")
    if not row.storage_path or not row.checksum:
        raise HTTPException(409, "No completed backup to verify or restore")
    if data.action in ("RESTORE", "CORRUPTION_TEST") and (row.status != "AVAILABLE" or row.verified_at is None):
        raise HTTPException(409, "Verify backup successfully before restore")
    return record_request(db, row, admin, data.action)
