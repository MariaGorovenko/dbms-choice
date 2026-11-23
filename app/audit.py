"""Transactional audit for business CRUD; never records passwords or tokens."""
import uuid
from datetime import date, datetime
from decimal import Decimal
from sqlalchemy import event, inspect
from sqlalchemy.orm import Session
from app.models import AuditLog, User, DBMS, Criterion, DBMSCriterion, SystemProfile, ProfileRequirement

TRACKED = (User, DBMS, Criterion, DBMSCriterion, SystemProfile, ProfileRequirement)
SENSITIVE = {"password_hash", "password", "access_token", "jwt_secret_key"}
USER_FIELDS = {"role", "is_active"}


def safe_value(value):
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, (uuid.UUID, Decimal)):
        return str(value)
    return value


def snapshot(obj):
    values = {}
    for column in inspect(obj).mapper.columns:
        key = column.key
        if key in SENSITIVE or (isinstance(obj, User) and key not in USER_FIELDS):
            continue
        val = getattr(obj, key)
        if val is not None:
            values[key] = safe_value(val)
    return values


@event.listens_for(Session, "before_flush")
def audit_changes(session, flush_context, instances):
    if session.info.get("audit_disabled"):
        return
    changes = []
    for obj in list(session.new):
        if isinstance(obj, TRACKED):
            if obj.id is None:
                obj.id = uuid.uuid4()
            changes.append((obj, "CREATE", None, snapshot(obj)))
    for obj in list(session.dirty):
        if not isinstance(obj, TRACKED) or obj in session.deleted:
            continue
        state = inspect(obj)
        if not session.is_modified(obj, include_collections=False):
            continue
        old, new = {}, {}
        for attr in state.mapper.column_attrs:
            key = attr.key
            if key in SENSITIVE or (isinstance(obj, User) and key not in USER_FIELDS):
                continue
            hist = state.attrs[key].history
            if not hist.has_changes():
                continue
            if hist.deleted:
                old[key] = safe_value(hist.deleted[0])
            if hist.added:
                new[key] = safe_value(hist.added[0])
        if old or new:
            changes.append((obj, "UPDATE", old, new))
    for obj in list(session.deleted):
        if isinstance(obj, TRACKED):
            changes.append((obj, "DELETE", snapshot(obj), None))
    for obj, action, old, new in changes:
        session.add(AuditLog(
            id=uuid.uuid4(), user_id=session.info.get("actor_id"),
            action=action, entity_type=obj.__tablename__, entity_id=obj.id,
            old_values=old, new_values=new,
        ))
