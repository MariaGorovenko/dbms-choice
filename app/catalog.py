"""Admin-managed DBMS catalog, criteria and characteristic values."""
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, HttpUrl, TypeAdapter, model_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth import get_db, get_current_user, require_role
from app.catalog_cache import cached_reference
from app.models import DBMS, Criterion, DBMSCriterion, ProfileRequirement, User

router = APIRouter(tags=["Catalog"])
DB = Annotated[Session, Depends(get_db)]
Admin = Annotated[User, Depends(require_role("admin"))]
Authenticated = Annotated[User, Depends(get_current_user)]


def commit_or_409(db: Session):
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Conflicting or referenced record") from exc


def get_or_404(db: Session, model, identifier: UUID):
    obj = db.get(model, identifier)
    if obj is None:
        raise HTTPException(status_code=404, detail="Record not found")
    return obj


class DBMSInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=100)
    category: str = Field(min_length=1, max_length=50)
    description: str = Field(min_length=1)
    license_type: str = Field(min_length=1, max_length=100)
    official_url: HttpUrl | None = None
    is_active: bool = True


class DBMSPatch(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str | None = Field(default=None, min_length=1, max_length=100)
    category: str | None = Field(default=None, min_length=1, max_length=50)
    description: str | None = Field(default=None, min_length=1)
    license_type: str | None = Field(default=None, min_length=1, max_length=100)
    official_url: HttpUrl | None = None
    is_active: bool | None = None


class DBMSOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    name: str
    category: str
    description: str
    license_type: str
    official_url: str | None
    is_active: bool
    created_at: datetime
    updated_at: datetime


class CriterionInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    code: str = Field(min_length=1, max_length=100)
    name: str = Field(min_length=1, max_length=150)
    category: str = Field(min_length=1, max_length=50)
    description: str = Field(min_length=1)
    value_type: Literal["numeric", "text", "boolean"]
    unit: str | None = Field(default=None, max_length=30)
    direction: Literal["MAX", "MIN", "TARGET"]
    is_active: bool = True


class CriterionPatch(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    code: str | None = Field(default=None, min_length=1, max_length=100)
    name: str | None = Field(default=None, min_length=1, max_length=150)
    category: str | None = Field(default=None, min_length=1, max_length=50)
    description: str | None = Field(default=None, min_length=1)
    value_type: Literal["numeric", "text", "boolean"] | None = None
    unit: str | None = Field(default=None, max_length=30)
    direction: Literal["MAX", "MIN", "TARGET"] | None = None
    is_active: bool | None = None


class CriterionOut(CriterionInput):
    model_config = ConfigDict(from_attributes=True)
    id: UUID


DBMS_LIST = TypeAdapter(list[DBMSOut])
CRITERION_LIST = TypeAdapter(list[CriterionOut])


class ValueInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    value_numeric: Decimal | None = None
    value_text: str | None = Field(default=None, min_length=1)
    value_bool: bool | None = None
    source_url: HttpUrl | None = None
    measured_at: datetime | None = None

    @model_validator(mode="after")
    def exactly_one(self):
        if sum(v is not None for v in (self.value_numeric, self.value_text, self.value_bool)) != 1:
            raise ValueError("Exactly one typed value is required")
        return self


class ValueOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    dbms_id: UUID
    criterion_id: UUID
    value_numeric: Decimal | None
    value_text: str | None
    value_bool: bool | None
    source_url: str | None
    measured_at: datetime | None
    updated_at: datetime


def values_dict(data: BaseModel):
    values = data.model_dump(exclude_unset=True)
    if "official_url" in values and values["official_url"] is not None:
        values["official_url"] = str(values["official_url"])
    if "source_url" in values and values["source_url"] is not None:
        values["source_url"] = str(values["source_url"])
    return values


def apply_patch(obj, data: BaseModel, *, nonnullable: set[str]):
    changes = values_dict(data)
    if any(changes.get(k, "not provided") is None for k in nonnullable):
        raise HTTPException(status_code=422, detail="Non-nullable field cannot be null")
    for key, value in changes.items():
        setattr(obj, key, value)


@router.get("/dbms", response_model=list[DBMSOut])
def list_dbms(db: DB, _: Authenticated, q: str | None = None, active: bool | None = None,
              limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0),
              sort: str = Query("name", pattern="^(name|created_at)$"), descending: bool = False):
    stmt = select(DBMS)
    if q:
        stmt = stmt.where(DBMS.name.ilike(f"%{q}%"))
    if active is not None:
        stmt = stmt.where(DBMS.is_active == active)
    sort_col = DBMS.created_at if sort == "created_at" else DBMS.name
    order = sort_col.desc() if descending else sort_col.asc()
    def load():
        return db.scalars(stmt.order_by(order, DBMS.id).offset(offset).limit(limit)).all()
    # Cache only the first unfiltered reference page; arbitrary searches stay in PostgreSQL.
    if not q and active is None and offset == 0:
        return cached_reference(db, "dbms", {"limit": limit, "sort": sort, "descending": descending}, DBMS_LIST, load)
    return load()


@router.post("/dbms", response_model=DBMSOut, status_code=201)
def create_dbms(data: DBMSInput, db: DB, _: Admin):
    obj = DBMS(**values_dict(data))
    db.add(obj)
    commit_or_409(db)
    db.refresh(obj)
    return obj


@router.get("/dbms/{dbms_id}", response_model=DBMSOut)
def read_dbms(dbms_id: UUID, db: DB, _: Authenticated):
    return get_or_404(db, DBMS, dbms_id)


@router.patch("/dbms/{dbms_id}", response_model=DBMSOut)
def update_dbms(dbms_id: UUID, data: DBMSPatch, db: DB, _: Admin):
    obj = get_or_404(db, DBMS, dbms_id)
    apply_patch(obj, data, nonnullable={"name", "category", "description", "license_type", "is_active"})
    commit_or_409(db)
    db.refresh(obj)
    return obj


@router.delete("/dbms/{dbms_id}", status_code=204)
def delete_dbms(dbms_id: UUID, db: DB, _: Admin):
    obj = get_or_404(db, DBMS, dbms_id)
    db.delete(obj)
    commit_or_409(db)


@router.get("/criteria", response_model=list[CriterionOut])
def list_criteria(db: DB, _: Authenticated, q: str | None = None, category: str | None = None,
                  limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0),
                  sort: str = Query("code", pattern="^(code|name)$"), descending: bool = False):
    stmt = select(Criterion)
    if q:
        stmt = stmt.where(Criterion.name.ilike(f"%{q}%"))
    if category:
        stmt = stmt.where(Criterion.category == category)
    sort_col = Criterion.name if sort == "name" else Criterion.code
    order = sort_col.desc() if descending else sort_col.asc()
    def load():
        return db.scalars(stmt.order_by(order, Criterion.id).offset(offset).limit(limit)).all()
    if not q and not category and offset == 0:
        return cached_reference(db, "criteria", {"limit": limit, "sort": sort, "descending": descending}, CRITERION_LIST, load)
    return load()


@router.post("/criteria", response_model=CriterionOut, status_code=201)
def create_criterion(data: CriterionInput, db: DB, _: Admin):
    obj = Criterion(**values_dict(data))
    db.add(obj)
    commit_or_409(db)
    db.refresh(obj)
    return obj


@router.get("/criteria/{criterion_id}", response_model=CriterionOut)
def read_criterion(criterion_id: UUID, db: DB, _: Authenticated):
    return get_or_404(db, Criterion, criterion_id)


@router.patch("/criteria/{criterion_id}", response_model=CriterionOut)
def update_criterion(criterion_id: UUID, data: CriterionPatch, db: DB, _: Admin):
    obj = get_or_404(db, Criterion, criterion_id)
    changes = values_dict(data)
    if "value_type" in changes and changes["value_type"] != obj.value_type:
        if (db.scalar(select(DBMSCriterion.id).where(DBMSCriterion.criterion_id == criterion_id).limit(1))
            or db.scalar(select(ProfileRequirement.id).where(ProfileRequirement.criterion_id == criterion_id).limit(1))):
            raise HTTPException(status_code=409, detail="Cannot change type while DBMS values exist")
    apply_patch(obj, data, nonnullable={"code", "name", "category", "description", "value_type", "direction", "is_active"})
    commit_or_409(db)
    db.refresh(obj)
    return obj


@router.delete("/criteria/{criterion_id}", status_code=204)
def delete_criterion(criterion_id: UUID, db: DB, _: Admin):
    obj = get_or_404(db, Criterion, criterion_id)
    db.delete(obj)
    commit_or_409(db)


@router.get("/dbms/{dbms_id}/values", response_model=list[ValueOut])
def list_values(dbms_id: UUID, db: DB, _: Authenticated):
    get_or_404(db, DBMS, dbms_id)
    return db.scalars(select(DBMSCriterion).where(DBMSCriterion.dbms_id == dbms_id).order_by(DBMSCriterion.criterion_id)).all()


@router.put("/dbms/{dbms_id}/values/{criterion_id}", response_model=ValueOut)
def put_value(dbms_id: UUID, criterion_id: UUID, data: ValueInput, db: DB, _: Admin):
    get_or_404(db, DBMS, dbms_id)
    criterion = get_or_404(db, Criterion, criterion_id)
    provided = "numeric" if data.value_numeric is not None else "text" if data.value_text is not None else "boolean"
    if provided != criterion.value_type:
        raise HTTPException(status_code=422, detail=f"Criterion expects {criterion.value_type}")
    obj = db.scalar(select(DBMSCriterion).where(DBMSCriterion.dbms_id == dbms_id, DBMSCriterion.criterion_id == criterion_id))
    if obj is None:
        obj = DBMSCriterion(dbms_id=dbms_id, criterion_id=criterion_id)
        db.add(obj)
    for key, value in values_dict(data).items():
        setattr(obj, key, value)
    commit_or_409(db)
    db.refresh(obj)
    return obj


@router.delete("/dbms/{dbms_id}/values/{criterion_id}", status_code=204)
def delete_value(dbms_id: UUID, criterion_id: UUID, db: DB, _: Admin):
    obj = db.scalar(select(DBMSCriterion).where(DBMSCriterion.dbms_id == dbms_id, DBMSCriterion.criterion_id == criterion_id))
    if obj is None:
        raise HTTPException(status_code=404, detail="Record not found")
    db.delete(obj)
    commit_or_409(db)
