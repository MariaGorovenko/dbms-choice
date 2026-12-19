"""Authenticated metadata registry, restricted inventory and ecology assessments."""
from datetime import datetime
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth import get_db, get_current_user
from app.models import AuditLog, DataSource, DataAsset, DataScan, EcologyAssessment, EcologyRecommendation, SystemProfile, User
from app.profiles import accessible_profile
from app.ecology_adapter import assess_source, AssessmentRangeError
from app.ecology_dashboard import registry_overview, distribution, snapshot_effect
from app.inventory_service import FILESYSTEM, is_filesystem, register_inventory, run_inventory

router = APIRouter(prefix='/ecology', tags=['Ecology'])
DB = Annotated[Session, Depends(get_db)]
Actor = Annotated[User, Depends(get_current_user)]


class SourceIn(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    profile_id: UUID | None = None
    name: str = Field(min_length=1, max_length=150)
    source_type: str = Field(default='manual_metadata', min_length=1, max_length=50)


class InventorySourceIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=150)
    profile_id: UUID | None = None
    demo: bool = True


class InventoryScanIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    stale_days: int = Field(default=365, ge=1, le=36500)


class AssetIn(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    path_or_name: str = Field(min_length=1, max_length=1024)
    asset_type: str = Field(default='file', min_length=1, max_length=30)
    size_bytes: int = Field(ge=0, le=2**63 - 1)
    content_hash: str | None = Field(default=None, max_length=128)
    owner_name: str | None = Field(default=None, max_length=255)
    created_at_source: datetime | None = None
    modified_at_source: datetime | None = None
    accessed_at_source: datetime | None = None


class AssessIn(BaseModel):
    model_config = ConfigDict(extra='forbid')
    stale_days: int = Field(default=365, ge=1, le=36500)
    monthly_cost_per_gb: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    annual_kwh_per_gb: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    volume_budget_gb: float | None = Field(default=1, gt=0, le=10**12, allow_inf_nan=False)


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
            'modified_at_source': a.modified_at_source, 'accessed_at_source': a.accessed_at_source,
            'created_at_source': a.created_at_source, 'owner_name': a.owner_name, 'status': a.status}


def _source_dict(s: DataSource):
    return {'id': str(s.id), 'profile_id': str(s.profile_id), 'name': s.name,
            'source_type': s.source_type, 'last_scanned_at': s.last_scanned_at,
            'is_active': s.is_active, 'inventory_directory': f'inventory-data/{s.id}' if is_filesystem(s) else None,
            'demo': bool(s.connection_config.get('demo')) if is_filesystem(s) else False}


@router.get('/overview')
def overview(db: DB, user: Actor):
    result, sources = registry_overview(db, user)
    return {**result, "sources": [_source_dict(s) for s in sources]}


@router.post('/sources', status_code=201)
def create_source(data: SourceIn, db: DB, user: Actor):
    if data.source_type == FILESYSTEM:
        raise HTTPException(422, "Use the filesystem registration endpoint")
    profile_id = data.profile_id
    if profile_id is None:
        profile = SystemProfile(id=uuid4(), user_id=user.id, name=data.name,
                                scenario_type="ecology_inventory", description="Ручной реестр", is_template=False)
        db.add(profile)
        db.flush()
        profile_id = profile.id
    else:
        accessible_profile(db, profile_id, user, writable=True)
    source = DataSource(id=uuid4(), profile_id=profile_id, user_id=user.id, name=data.name,
                        source_type=data.source_type, connection_config={'mode': 'manual_metadata'}, is_active=True)
    db.add(source)
    db.add(AuditLog(user_id=user.id, action="CREATE", entity_type="data_sources", entity_id=source.id,
                    new_values={"name": data.name, "source_type": data.source_type}))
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


def _manual_source(db, source_id, user):
    source = _source(db, source_id, user)
    if is_filesystem(source) or source.connection_config.get("mode") != "manual_metadata":
        raise HTTPException(409, "Only manual metadata can be edited")
    # Serialize manual writes and assessment snapshots for the same source.
    return db.scalar(select(DataSource).where(DataSource.id == source_id).with_for_update())


def _asset_values(data):
    for dt in (data.created_at_source, data.modified_at_source, data.accessed_at_source):
        if dt is not None and dt.tzinfo is None:
            raise HTTPException(422, 'Datetime must contain timezone offset')
    return data.model_dump()


def _manual_write(db, user, asset, data, action):
    old = None if action == "CREATE" else _asset_dict(asset)
    for key, value in _asset_values(data).items():
        setattr(asset, key, value)
    from fastapi.encoders import jsonable_encoder
    db.add(AuditLog(user_id=user.id, action=action, entity_type="data_assets", entity_id=asset.id,
                    old_values=jsonable_encoder(old), new_values=jsonable_encoder(data.model_dump())))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "An object with this name already exists") from None
    db.refresh(asset)
    return _asset_dict(asset)


@router.put('/sources/{source_id}/assets', status_code=200)
def upsert_asset(source_id: UUID, data: AssetIn, db: DB, user: Actor):
    _manual_source(db, source_id, user)
    asset = db.scalar(select(DataAsset).where(DataAsset.source_id == source_id,
                                             DataAsset.path_or_name == data.path_or_name))
    action = "UPDATE" if asset is not None else "CREATE"
    if asset is None:
        asset = DataAsset(id=uuid4(), source_id=source_id, status="ACTIVE")
        db.add(asset)
    return _manual_write(db, user, asset, data, action)


@router.post('/sources/{source_id}/assets', status_code=201)
def create_asset(source_id: UUID, data: AssetIn, db: DB, user: Actor):
    _manual_source(db, source_id, user)
    asset = DataAsset(id=uuid4(), source_id=source_id, status="ACTIVE")
    db.add(asset)
    return _manual_write(db, user, asset, data, "CREATE")


@router.put('/sources/{source_id}/assets/{asset_id}')
def update_asset(source_id: UUID, asset_id: UUID, data: AssetIn, db: DB, user: Actor):
    _manual_source(db, source_id, user)
    asset = db.get(DataAsset, asset_id)
    if asset is None or asset.source_id != source_id:
        raise HTTPException(404, "Object not found")
    return _manual_write(db, user, asset, data, "UPDATE")


@router.delete('/sources/{source_id}/assets/{asset_id}', status_code=204)
def delete_asset(source_id: UUID, asset_id: UUID, db: DB, user: Actor):
    _manual_source(db, source_id, user)
    asset = db.get(DataAsset, asset_id)
    if asset is None or asset.source_id != source_id:
        raise HTTPException(404, "Object not found")
    # Do not alter historical recommendation links (ON DELETE SET NULL).
    if db.scalar(select(EcologyRecommendation.id).where(EcologyRecommendation.asset_id == asset_id).limit(1)):
        raise HTTPException(409, "Object is referenced by a historical recommendation")
    from fastapi.encoders import jsonable_encoder
    db.add(AuditLog(user_id=user.id, action="DELETE", entity_type="data_assets", entity_id=asset.id,
                    old_values=jsonable_encoder(_asset_dict(asset))))
    db.delete(asset)
    db.commit()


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
    source = db.scalar(select(DataSource).where(DataSource.id == source_id).with_for_update()
                       .execution_options(populate_existing=True))
    if source is None or not source.is_active:
        raise HTTPException(409, 'Inactive source')
    if is_filesystem(source):
        latest = db.scalar(select(DataScan).where(DataScan.source_id == source_id, DataScan.scan_type == 'FILESYSTEM')
                           .order_by(DataScan.started_at.desc(), DataScan.id.desc()).limit(1))
        if latest is None or latest.status != 'completed':
            raise HTTPException(409, 'Complete filesystem inventory before assessment')
    try:
        return assess_source(db, source_id, stale_days=data.stale_days,
                             monthly_cost_per_gb=data.monthly_cost_per_gb,
                             annual_kwh_per_gb=data.annual_kwh_per_gb, volume_budget_gb=data.volume_budget_gb, initiated_by=user.id)
    except AssessmentRangeError:
        db.rollback()
        raise HTTPException(422, "Assessment values exceed supported storage range") from None


@router.get('/sources/{source_id}/assessments')
def list_assessments(source_id: UUID, db: DB, user: Actor):
    _source(db, source_id, user)
    records = db.execute(select(EcologyAssessment, DataScan).join(DataScan, DataScan.id == EcologyAssessment.scan_id)
                         .where(DataScan.source_id == source_id).order_by(DataScan.started_at.desc(), EcologyAssessment.id.desc())).all()
    return [{'id': str(a.id), 'scan_id': str(s.id), 'created_at': a.created_at,
             'ecology_score': float(a.ecology_score) if a.ecology_score is not None else None,
             'quality_score': float(a.quality_score) if a.quality_score is not None else None,
             'total_size_bytes': a.total_size_bytes, 'assets_found': s.assets_found,
             'duplicate_size_bytes': a.duplicate_size_bytes, 'stale_size_bytes': a.stale_size_bytes,
             'potential_optimization_bytes': a.calculation_details.get('potential_optimization_bytes'),
             'stale_days': a.calculation_details.get('methodology', {}).get('stale_days')}
            for a, s in records]


@router.get('/assessments/{assessment_id}')
def get_assessment(assessment_id: UUID, db: DB, user: Actor):
    a = db.get(EcologyAssessment, assessment_id)
    if a is None:
        raise HTTPException(404, 'Assessment not found')
    scan = db.get(DataScan, a.scan_id)
    _source(db, scan.source_id, user)
    recommendations = db.scalars(select(EcologyRecommendation).where(EcologyRecommendation.assessment_id == a.id)
                                 .order_by(EcologyRecommendation.created_at, EcologyRecommendation.id)).all()
    return {'id': str(a.id), 'scan_id': str(scan.id), 'source_id': str(scan.source_id),
            'created_at': a.created_at, 'assets_found': scan.assets_found, 'total_size_bytes': a.total_size_bytes,
            'categories': distribution(a.calculation_details.get('snapshot')),
            'effect': snapshot_effect(a.calculation_details, a.total_size_bytes),
            'duplicate_size_bytes': a.duplicate_size_bytes, 'stale_size_bytes': a.stale_size_bytes,
            'quality_score': float(a.quality_score) if a.quality_score is not None else None,
            'ecology_score': float(a.ecology_score) if a.ecology_score is not None else None,
            'estimated_cost': float(a.estimated_cost) if a.estimated_cost is not None else None,
            'estimated_energy_kwh': float(a.estimated_energy_kwh) if a.estimated_energy_kwh is not None else None,
            'calculation_details': a.calculation_details,
            'recommendations': [{'type': r.recommendation_type, 'description': r.description,
                                 'asset_id': str(r.asset_id) if r.asset_id else None,
                                 'estimated_savings_bytes': r.estimated_savings_bytes} for r in recommendations]}


def _scan_dict(scan: DataScan, *, details: bool = False):
    item = {"id": str(scan.id), "source_id": str(scan.source_id), "status": scan.status,
            "scan_type": scan.scan_type, "assets_found": scan.assets_found,
            "total_size_bytes": scan.total_size_bytes, "started_at": scan.started_at,
            "completed_at": scan.completed_at}
    if details:
        item["details"] = scan.scan_details
    return item


@router.post("/inventory/sources", status_code=201)
def create_inventory_source(data: InventorySourceIn, db: DB, user: Actor):
    if data.profile_id is not None:
        accessible_profile(db, data.profile_id, user, writable=True)
    try:
        return _source_dict(register_inventory(db, user, data.name, data.demo, data.profile_id))
    except OSError:
        db.rollback()
        raise HTTPException(503, "Inventory directory could not be created") from None


@router.post("/sources/{source_id}/scans", status_code=201)
def scan_inventory(source_id: UUID, data: InventoryScanIn, db: DB, user: Actor):
    _source(db, source_id, user)
    # Serialize scanning per source and recheck the state under the row lock.
    source = db.scalar(select(DataSource).where(DataSource.id == source_id).with_for_update()
                       .execution_options(populate_existing=True))
    if source is None:
        raise HTTPException(404, "Source not found")
    if not is_filesystem(source) or not source.is_active:
        raise HTTPException(409, "Active filesystem source required")
    return _scan_dict(run_inventory(db, source, user, stale_days=data.stale_days), details=True)


@router.get("/sources/{source_id}/scans")
def list_inventory_scans(source_id: UUID, db: DB, user: Actor,
                         limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0)):
    _source(db, source_id, user)
    scans = db.scalars(select(DataScan).where(DataScan.source_id == source_id, DataScan.scan_type == "FILESYSTEM")
                       .order_by(DataScan.started_at.desc(), DataScan.id.desc()).limit(limit).offset(offset)).all()
    return [_scan_dict(scan) for scan in scans]


@router.get("/scans/{scan_id}")
def inventory_scan_detail(scan_id: UUID, db: DB, user: Actor):
    scan = db.get(DataScan, scan_id)
    if scan is None or scan.scan_type != "FILESYSTEM":
        raise HTTPException(404, "Inventory scan not found")
    _source(db, scan.source_id, user)
    return _scan_dict(scan, details=True)
