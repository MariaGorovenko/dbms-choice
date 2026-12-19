"""Administrative user directory and serialized role changes."""
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, or_, select, text
from sqlalchemy.orm import Session

from app.auth import get_db, require_role, to_user_response, UserResponse
from app.models import User

router = APIRouter(prefix="/admin/users", tags=["Administration"])
DB = Annotated[Session, Depends(get_db)]
Admin = Annotated[User, Depends(require_role("admin"))]


class RoleChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Literal["admin", "analyst"]


class UserDirectory(BaseModel):
    items: list[UserResponse]
    total: int


@router.get("", response_model=UserDirectory)
def list_users(db: DB, _: Admin, q: str | None = Query(default=None, max_length=255),
               limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0)):
    stmt = select(User)
    count = select(func.count()).select_from(User)
    if q and q.strip():
        # Literal substring search, including percent/underscore.
        term = q.strip()
        predicate = or_(User.full_name.icontains(term, autoescape=True),
                        User.email.icontains(term, autoescape=True))
        stmt = stmt.where(predicate)
        count = count.where(predicate)
    rows = db.scalars(stmt.order_by(User.full_name, User.email, User.id).offset(offset).limit(limit)).all()
    return UserDirectory(items=[to_user_response(row) for row in rows], total=db.scalar(count) or 0)


def change_role(db: Session, actor: User, user_id: UUID, role: str) -> User:
    # All application role changes use the same transaction-scoped lock.
    # Refresh the actor after acquiring it: another administrator may have
    # changed their role since the authentication dependency ran.
    db.execute(text("SELECT pg_advisory_xact_lock(168421, 1)"))
    current = db.get(User, actor.id, populate_existing=True)
    if current is None or not current.is_active or current.role != "admin":
        raise HTTPException(403, "Insufficient permissions")
    target = db.get(User, user_id, populate_existing=True)
    if target is None:
        raise HTTPException(404, "User not found")
    if target.role == role:
        return target
    if target.role == "admin" and target.is_active and role != "admin":
        active_admins = db.scalar(select(func.count()).select_from(User).where(
            User.role == "admin", User.is_active.is_(True)))
        if active_admins <= 1:
            raise HTTPException(409, "Cannot demote the last active administrator")
    # Require a different administrator to make changes to this account.
    if target.id == current.id:
        raise HTTPException(409, "Cannot change your own role")
    target.role = role
    db.info["actor_id"] = current.id
    # The existing transactional ORM audit listener records User.role changes.
    db.commit()
    db.refresh(target)
    return target


@router.patch("/{user_id}/role", response_model=UserResponse)
def update_role(user_id: UUID, data: RoleChange, db: DB, admin: Admin):
    return to_user_response(change_role(db, admin, user_id, data.role))
