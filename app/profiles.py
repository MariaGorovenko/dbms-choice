"""User-owned information-system profiles and weighted requirements."""
from datetime import datetime
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import get_db, get_current_user
from app.catalog import commit_or_409, get_or_404
from app.models import Criterion, DataSource, ProfileRequirement, SystemProfile, User

router = APIRouter(prefix="/profiles", tags=["Profiles"])
DB = Annotated[Session, Depends(get_db)]
CurrentUser = Annotated[User, Depends(get_current_user)]


class ProfileInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=150)
    description: str | None = None
    scenario_type: str = Field(min_length=1, max_length=50)


class ProfilePatch(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str | None = Field(default=None, min_length=1, max_length=150)
    description: str | None = None
    scenario_type: str | None = Field(default=None, min_length=1, max_length=50)


class ProfileOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    user_id: UUID | None
    name: str
    description: str | None
    scenario_type: str
    is_template: bool
    created_at: datetime
    updated_at: datetime


class RequirementInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target_numeric: Decimal | None = None
    target_text: str | None = Field(default=None, min_length=1)
    target_bool: bool | None = None
    weight: Decimal = Field(ge=0, le=1, max_digits=6, decimal_places=5)
    is_mandatory: bool = False

    @model_validator(mode="after")
    def exactly_one(self):
        if sum(v is not None for v in (self.target_numeric, self.target_text, self.target_bool)) != 1:
            raise ValueError("Exactly one typed requirement is required")
        return self


class RequirementOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    profile_id: UUID
    criterion_id: UUID
    target_numeric: Decimal | None
    target_text: str | None
    target_bool: bool | None
    weight: Decimal
    is_mandatory: bool


def accessible_profile(db: Session, profile_id: UUID, user: User, *, writable: bool = False) -> SystemProfile:
    profile = get_or_404(db, SystemProfile, profile_id)
    if profile.is_template:
        if writable:
            raise HTTPException(status_code=403, detail="Built-in templates are read-only")
        return profile
    if profile.user_id != user.id and user.role != "admin":
        raise HTTPException(status_code=404, detail="Record not found")
    return profile


@router.get("", response_model=list[ProfileOut])
def list_profiles(db: DB, user: CurrentUser, q: str | None = None,
                  limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0),
                  sort: str = Query("name", pattern="^(name|created_at)$"), descending: bool = False):
    stmt = select(SystemProfile)
    if user.role != "admin":
        stmt = stmt.where((SystemProfile.user_id == user.id) | (SystemProfile.is_template.is_(True)))
    if q:
        stmt = stmt.where(SystemProfile.name.ilike(f"%{q}%"))
    sort_col = SystemProfile.created_at if sort == "created_at" else SystemProfile.name
    order = sort_col.desc() if descending else sort_col.asc()
    return db.scalars(stmt.order_by(order, SystemProfile.id).offset(offset).limit(limit)).all()


@router.post("", response_model=ProfileOut, status_code=201)
def create_profile(data: ProfileInput, db: DB, user: CurrentUser):
    obj = SystemProfile(**data.model_dump(), user_id=user.id, is_template=False)
    db.add(obj)
    commit_or_409(db)
    db.refresh(obj)
    return obj


@router.get("/{profile_id}", response_model=ProfileOut)
def read_profile(profile_id: UUID, db: DB, user: CurrentUser):
    return accessible_profile(db, profile_id, user)


@router.patch("/{profile_id}", response_model=ProfileOut)
def update_profile(profile_id: UUID, data: ProfilePatch, db: DB, user: CurrentUser):
    obj = accessible_profile(db, profile_id, user, writable=True)
    changes = data.model_dump(exclude_unset=True)
    if any(changes.get(k, "not provided") is None for k in ("name", "scenario_type")):
        raise HTTPException(status_code=422, detail="Non-nullable field cannot be null")
    for key, value in changes.items():
        setattr(obj, key, value)
    commit_or_409(db)
    db.refresh(obj)
    return obj


@router.delete("/{profile_id}", status_code=204)
def delete_profile(profile_id: UUID, db: DB, user: CurrentUser):
    accessible_profile(db, profile_id, user, writable=True)
    # Lock the parent before checking references. A concurrent FK insertion
    # cannot bypass the guard and then be removed by ON DELETE CASCADE.
    obj = db.scalar(select(SystemProfile).where(SystemProfile.id == profile_id).with_for_update())
    if obj is None:
        raise HTTPException(404, "Record not found")
    if db.scalar(select(DataSource.id).where(DataSource.profile_id == profile_id).limit(1)) is not None:
        raise HTTPException(409, "Profile contains a data source; deletion would remove its registry and history")
    db.delete(obj)
    commit_or_409(db)


@router.get("/{profile_id}/requirements", response_model=list[RequirementOut])
def list_requirements(profile_id: UUID, db: DB, user: CurrentUser):
    accessible_profile(db, profile_id, user)
    return db.scalars(select(ProfileRequirement).where(ProfileRequirement.profile_id == profile_id).order_by(ProfileRequirement.criterion_id)).all()


@router.put("/{profile_id}/requirements/{criterion_id}", response_model=RequirementOut)
def put_requirement(profile_id: UUID, criterion_id: UUID, data: RequirementInput, db: DB, user: CurrentUser):
    accessible_profile(db, profile_id, user, writable=True)
    criterion = get_or_404(db, Criterion, criterion_id)
    provided = "numeric" if data.target_numeric is not None else "text" if data.target_text is not None else "boolean"
    if provided != criterion.value_type:
        raise HTTPException(status_code=422, detail=f"Criterion expects {criterion.value_type}")
    obj = db.scalar(select(ProfileRequirement).where(ProfileRequirement.profile_id == profile_id, ProfileRequirement.criterion_id == criterion_id))
    if obj is None:
        obj = ProfileRequirement(profile_id=profile_id, criterion_id=criterion_id)
        db.add(obj)
    for key, value in data.model_dump().items():
        setattr(obj, key, value)
    commit_or_409(db)
    db.refresh(obj)
    return obj


@router.delete("/{profile_id}/requirements/{criterion_id}", status_code=204)
def delete_requirement(profile_id: UUID, criterion_id: UUID, db: DB, user: CurrentUser):
    accessible_profile(db, profile_id, user, writable=True)
    obj = db.scalar(select(ProfileRequirement).where(ProfileRequirement.profile_id == profile_id, ProfileRequirement.criterion_id == criterion_id))
    if obj is None:
        raise HTTPException(status_code=404, detail="Record not found")
    db.delete(obj)
    commit_or_409(db)
