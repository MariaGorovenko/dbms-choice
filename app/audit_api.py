"""Read-only administrative audit register; no indiscriminate payload disclosure."""
from typing import Annotated
from fastapi import APIRouter, Depends, Query
from sqlalchemy import select, or_
from sqlalchemy.orm import Session
from app.auth import get_db, require_role
from app.models import AuditLog, User

router = APIRouter(prefix="/admin/audit", tags=["Administration"])
DB = Annotated[Session, Depends(get_db)]
Admin = Annotated[User, Depends(require_role("admin"))]


@router.get("")
def list_audit(db: DB, _: Admin, q: str = Query("", max_length=100),
               offset: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=100)):
    stmt = select(AuditLog, User.full_name).outerjoin(User, User.id == AuditLog.user_id)
    if q.strip():
        term = q.strip()
        stmt = stmt.where(or_(AuditLog.action.icontains(term, autoescape=True),
                              AuditLog.entity_type.icontains(term, autoescape=True),
                              User.full_name.icontains(term, autoescape=True)))
    rows = db.execute(stmt.order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).offset(offset).limit(limit))
    return [{"id": str(log.id), "user_id": str(log.user_id) if log.user_id else None,
             "actor": name, "action": log.action, "entity_type": log.entity_type,
             "entity_id": str(log.entity_id) if log.entity_id else None,
             "created_at": log.created_at} for log, name in rows]
