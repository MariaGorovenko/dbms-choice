"""SQLAlchemy adapter: analyze existing DataAsset metadata and persist an assessment."""
from datetime import datetime, timezone
from decimal import Decimal
import math
from uuid import UUID
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.models import AuditLog, DataAsset, DataSource, DataScan, EcologyAssessment, EcologyRecommendation
from app.ecology import AssetInfo, assess_assets
from app.ecology_extended import extended_metrics
from app.retention import policies


class AssessmentRangeError(ValueError):
    """Computed values cannot be stored in the existing PostgreSQL columns."""


def validate_storage_range(result):
    if result["total_size_bytes"] > 2**63 - 1:
        raise AssessmentRangeError("Total bytes exceeds bigint")
    for key in ("estimated_monthly_cost", "estimated_annual_energy_kwh"):
        value = result[key]
        if value is not None and (not math.isfinite(value) or Decimal(str(value)) > Decimal("99999999.9999")):
            raise AssessmentRangeError("Estimate exceeds numeric(12,4)")


def assess_source(db: Session, source_id: UUID, *, stale_days: int = 365,
                  monthly_cost_per_gb: float | None = None,
                  annual_kwh_per_gb: float | None = None,
                  initiated_by: UUID | None = None, volume_budget_gb: float | None = 1) -> dict:
    """Creates an assessment for a registered source; does not crawl external data.

    Caller must authorize access to the source BEFORE invoking this function.
    """
    source = db.get(DataSource, source_id)
    if source is None:
        raise ValueError('DataSource not found')
    stmt = select(DataAsset).where(DataAsset.source_id == source_id)
    filesystem = source.source_type == 'filesystem' and source.connection_config.get('mode') == 'filesystem'
    if filesystem:
        stmt = stmt.where(DataAsset.status == 'ACTIVE')
    assets = db.scalars(stmt.order_by(DataAsset.path_or_name)).all()
    # A filesystem scan and its assessment must retain the same duplicate copy:
    # order by stable relative path, rather than randomly generated registry UUID.
    by_key = {(a.path_or_name if filesystem else str(a.id)): a for a in assets}
    info = [AssetInfo(id=key, name=a.path_or_name, size_bytes=a.size_bytes,
                      content_hash=a.content_hash, modified_at=a.modified_at_source,
                      accessed_at=a.accessed_at_source) for key, a in by_key.items()]
    result = assess_assets(info, stale_days=stale_days,
                           monthly_cost_per_gb=monthly_cost_per_gb,
                           annual_kwh_per_gb=annual_kwh_per_gb)
    validate_storage_range(result)
    if filesystem:
        result['methodology']['duplicate_retention'] = 'lexicographically first relative path'
        for item in result['recommendations']:
            item['asset_id'] = str(by_key[item['asset_id']].id)
    snapshot = []
    for a in info:
        record = by_key[a.id]
        row = {'id': str(record.id), 'name': a.name, 'size_bytes': a.size_bytes,
               'content_hash': a.content_hash,
               'modified_at': a.modified_at.isoformat() if a.modified_at else None,
               'accessed_at': a.accessed_at.isoformat() if a.accessed_at else None}
        row.update({'asset_type': record.asset_type, 'owner_name': record.owner_name,
                    'created_at': record.created_at_source.isoformat() if record.created_at_source else None})
        snapshot.append(row)
    timestamp = datetime.now(timezone.utc)
    compressed = {}
    if filesystem:
        latest = db.scalar(select(DataScan).where(DataScan.source_id == source_id, DataScan.scan_type == "FILESYSTEM")
                           .order_by(DataScan.started_at.desc(), DataScan.id.desc()).limit(1))
        if latest is not None and latest.status == "completed":
            compressed = {(r["path"], r["content_hash"], r["size_bytes"]): r["compressed_bytes"]
                          for r in latest.scan_details.get("snapshot", []) if r.get("compressed_bytes") is not None}
    extra = extended_metrics(assets, result, now=timestamp, budget_gb=volume_budget_gb,
                             stale_days=stale_days, rules=policies(db, source_id), compressed=compressed)
    scan = DataScan(source_id=source_id, initiated_by=initiated_by,
                    scan_type='METADATA', status='completed',
                    assets_found=result['assets_found'], total_size_bytes=result['total_size_bytes'],
                    scan_details={'method': 'registered_metadata_snapshot', 'methodology': result['methodology']},
                    completed_at=timestamp)
    db.add(scan)
    db.flush()
    assessment = EcologyAssessment(
        scan_id=scan.id, total_size_bytes=result['total_size_bytes'],
        duplicate_size_bytes=result['duplicate_size_bytes'],
        stale_size_bytes=result['stale_size_bytes'],
        quality_score=result['quality_score'], ecology_score=result['ecology_score'],
        estimated_cost=result['estimated_monthly_cost'],
        estimated_energy_kwh=result['estimated_annual_energy_kwh'],
        calculation_details={
            'methodology': result['methodology'],
            'potential_optimization_bytes': result['potential_optimization_bytes'],
            'unknown_age_assets': result['unknown_age_assets'],
            'cost_period': 'month', 'energy_period': 'year',
            'monthly_cost_per_gb': monthly_cost_per_gb,
            'annual_kwh_per_gb': annual_kwh_per_gb,
            'snapshot': snapshot, 'extended_metrics': extra
        })
    db.add(assessment)
    db.flush()
    for item in result['recommendations']:
        db.add(EcologyRecommendation(
            assessment_id=assessment.id, asset_id=UUID(item['asset_id']),
            recommendation_type=item['type'], description=item['description'],
            estimated_savings_bytes=item['potential_bytes'], status='PROPOSED'))
    if not filesystem:
        source.last_scanned_at = timestamp
    db.add(AuditLog(user_id=initiated_by, action="ECOLOGY_ASSESS", entity_type="ecology_assessments",
                    entity_id=assessment.id, new_values={"source_id": str(source_id), "scan_id": str(scan.id),
                    "stale_days": stale_days, "monthly_cost_per_gb": monthly_cost_per_gb,
                    "annual_kwh_per_gb": annual_kwh_per_gb}))
    db.commit()
    return {'scan_id': str(scan.id), 'assessment_id': str(assessment.id), 'extended_metrics': extra, **result}
