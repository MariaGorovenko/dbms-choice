"""Authenticated metadata registry and ecology assessment endpoints (no file crawling)."""
from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth import get_db, get_current_user
from app.models import DataSource, DataAsset, DataScan, EcologyAssessment, EcologyRecommendation, User
from app.profiles import accessible_profile
from app.ecology_adapter import assess_source

router = APIRouter(prefix='/ecology', tags=['Ecology'])
DB = Annotated[Session, Depends(get_db)]
Actor = Annotated[User, Depends(get_current_user)]


class SourceIn(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    profile_id: UUID
    name: str = Field(min_length=1, max_length=150)
    source_type: str = Field(default='manual_metadata', min_length=1, max_length=50)


class AssetIn(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    path_or_name: str = Field(min_length=1)
    asset_type: str = Field(default='file', min_length=1, max_length=30)
    size_bytes: int = Field(ge=0)
    content_hash: str | None = Field(default=None, max_length=128)
    modified_at_source: datetime | None = None
    accessed_at_source: datetime | None = None


class AssessIn(BaseModel):
    model_config = ConfigDict(extra='forbid')
    stale_days: int = Field(default=365, ge=1, le=36500)
    monthly_cost_per_gb: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    annual_kwh_per_gb: float | None = Field(default=None, ge=0, allow_inf_nan=False)


def _source(db: Session, source_id: UUID, user: User) -> DataSource:
    source = db.get(DataSource, source_id)
    if source is None:
        raise HTTPException(404, 'Source not found')
    accessible_profile(db, source.profile_id, user)
    if user.role != 'admin' and source.user_id != user.id:
        raise HTTPException(404, 'Source not found')
    return source


def _asset_dict(a: DataAsset):
    return {'id': str(a.id), 'source_id': str(a.source_id), 'path_or_name': a.path_or_name,
            'asset_type': a.asset_type, 'size_bytes': a.size_bytes, 'content_hash': a.content_hash,
            'modified_at_source': a.modified_at_source, 'accessed_at_source': a.accessed_at_source}


def _source_dict(s: DataSource):
    return {'id': str(s.id), 'profile_id': str(s.profile_id), 'name': s.name,
            'source_type': s.source_type, 'last_scanned_at': s.last_scanned_at}


@router.post('/sources', status_code=201)
def create_source(data: SourceIn, db: DB, user: Actor):
    accessible_profile(db, data.profile_id, user, writable=True)
    source = DataSource(profile_id=data.profile_id, user_id=user.id, name=data.name,
                        source_type=data.source_type, connection_config={'mode': 'manual_metadata'}, is_active=True)
    db.add(source)
    db.commit()
    db.refresh(source)
    return _source_dict(source)


@router.get('/sources')
def list_sources(db: DB, user: Actor, profile_id: UUID | None = None):
    stmt = select(DataSource)
    if profile_id is not None:
        accessible_profile(db, profile_id, user)
        stmt = stmt.where(DataSource.profile_id == profile_id)
    if user.role != 'admin':
        stmt = stmt.where(DataSource.user_id == user.id)
    return [_source_dict(s) for s in db.scalars(stmt.order_by(DataSource.name, DataSource.id)).all()]


@router.put('/sources/{source_id}/assets', status_code=200)
def upsert_asset(source_id: UUID, data: AssetIn, db: DB, user: Actor):
    _source(db, source_id, user)
    for dt in (data.modified_at_source, data.accessed_at_source):
        if dt is not None and dt.tzinfo is None:
            raise HTTPException(422, 'Datetime must contain timezone offset')
    asset = db.scalar(select(DataAsset).where(DataAsset.source_id == source_id,
                                             DataAsset.path_or_name == data.path_or_name))
    if asset is None:
        asset = DataAsset(source_id=source_id)
        db.add(asset)
    for key, value in data.model_dump().items():
        setattr(asset, key, value)
    db.commit()
    db.refresh(asset)
    return _asset_dict(asset)


@router.get('/sources/{source_id}/assets')
def list_assets(source_id: UUID, db: DB, user: Actor, limit: int = Query(100, ge=1, le=500),
                offset: int = Query(0, ge=0)):
    _source(db, source_id, user)
    return [_asset_dict(a) for a in db.scalars(select(DataAsset).where(DataAsset.source_id == source_id)
             .order_by(DataAsset.path_or_name).limit(limit).offset(offset)).all()]


@router.post('/sources/{source_id}/assessments', status_code=201)
def create_assessment(source_id: UUID, data: AssessIn, db: DB, user: Actor):
    source = _source(db, source_id, user)
    if not source.is_active:
        raise HTTPException(409, 'Inactive source')
    return assess_source(db, source_id, stale_days=data.stale_days,
                         monthly_cost_per_gb=data.monthly_cost_per_gb,
                         annual_kwh_per_gb=data.annual_kwh_per_gb, initiated_by=user.id)


@router.get('/sources/{source_id}/assessments')
def list_assessments(source_id: UUID, db: DB, user: Actor):
    _source(db, source_id, user)
    records = db.execute(select(EcologyAssessment, DataScan).join(DataScan, DataScan.id == EcologyAssessment.scan_id)
                         .where(DataScan.source_id == source_id).order_by(DataScan.started_at.desc())).all()
    return [{'id': str(a.id), 'scan_id': str(s.id), 'created_at': a.created_at,
             'ecology_score': float(a.ecology_score) if a.ecology_score is not None else None,
             'quality_score': float(a.quality_score) if a.quality_score is not None else None,
             'total_size_bytes': a.total_size_bytes} for a, s in records]


@router.get('/assessments/{assessment_id}')
def get_assessment(assessment_id: UUID, db: DB, user: Actor):
    a = db.get(EcologyAssessment, assessment_id)
    if a is None:
        raise HTTPException(404, 'Assessment not found')
    scan = db.get(DataScan, a.scan_id)
    _source(db, scan.source_id, user)
    recommendations = db.scalars(select(EcologyRecommendation).where(EcologyRecommendation.assessment_id == a.id)
                                 .order_by(EcologyRecommendation.created_at, EcologyRecommendation.id)).all()
    return {'id': str(a.id), 'scan_id': str(scan.id), 'total_size_bytes': a.total_size_bytes,
            'duplicate_size_bytes': a.duplicate_size_bytes, 'stale_size_bytes': a.stale_size_bytes,
            'quality_score': float(a.quality_score) if a.quality_score is not None else None,
            'ecology_score': float(a.ecology_score) if a.ecology_score is not None else None,
            'estimated_cost': float(a.estimated_cost) if a.estimated_cost is not None else None,
            'estimated_energy_kwh': float(a.estimated_energy_kwh) if a.estimated_energy_kwh is not None else None,
            'calculation_details': a.calculation_details,
            'recommendations': [{'type': r.recommendation_type, 'description': r.description,
                                 'asset_id': str(r.asset_id) if r.asset_id else None,
                                 'estimated_savings_bytes': r.estimated_savings_bytes} for r in recommendations]}
