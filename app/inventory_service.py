"""Persist filesystem scan snapshots without deleting existing registry rows."""
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.inventory import create_directory, scan_directory, summarize
from app.models import AuditLog, DataAsset, DataScan, DataSource, SystemProfile, User

FILESYSTEM = "filesystem"


def is_filesystem(source: DataSource) -> bool:
    return source.source_type == FILESYSTEM and source.connection_config.get("mode") == FILESYSTEM


def register_inventory(db: Session, actor: User, name: str, demo: bool,
                       profile_id: UUID | None = None) -> DataSource:
    if profile_id is None:
        profile = SystemProfile(id=uuid4(), user_id=actor.id, name=name,
                                scenario_type="ecology_inventory", description="Инвентаризация файлов", is_template=False)
        db.add(profile)
        # Persist the parent first: the models have no ORM relationship to order this flush.
        db.flush()
        profile_id = profile.id
    source = DataSource(id=uuid4(), profile_id=profile_id, user_id=actor.id, name=name,
                        source_type=FILESYSTEM, connection_config={"mode": FILESYSTEM, "demo": demo},
                        is_active=True)
    # Only a generated UUID is used for the directory; no client-provided path.
    create_directory(Path(settings.inventory_root), source.id, demo=demo)
    db.add(source)
    db.add(AuditLog(user_id=actor.id, action="CREATE", entity_type="data_sources",
                    entity_id=source.id, new_values={"name": name, "source_type": FILESYSTEM, "demo": demo}))
    db.commit()
    db.refresh(source)
    return source


def run_inventory(db: Session, source: DataSource, actor: User, *, stale_days: int) -> DataScan:
    start = datetime.now(timezone.utc)
    result = scan_directory(Path(settings.inventory_root), source.id)
    finish = datetime.now(timezone.utc)
    summary = summarize(result.files, stale_days=stale_days)
    records = {a.path_or_name: a for a in db.scalars(select(DataAsset).where(
        DataAsset.source_id == source.id)).all()}

    if result.status != "failed":
        present = set()
        for file in result.files:
            present.add(file.path)
            asset = records.get(file.path)
            if asset is None:
                asset = DataAsset(id=uuid4(), source_id=source.id, path_or_name=file.path)
                db.add(asset)
            asset.asset_type = file.asset_type
            asset.size_bytes = file.size_bytes
            asset.content_hash = file.content_hash
            asset.owner_name = file.owner_name
            asset.created_at_source = file.created_at
            asset.modified_at_source = file.modified_at
            asset.accessed_at_source = file.accessed_at
            asset.status = "ACTIVE"
        for path, asset in records.items():
            # Preserve records referenced by preceding assessments; never delete.
            if path not in present and asset.status in {"ACTIVE", "MISSING", "UNVERIFIED"}:
                asset.status = "MISSING" if result.status == "completed" else "UNVERIFIED"
        source.last_scanned_at = finish

    scan = DataScan(id=uuid4(), source_id=source.id, initiated_by=actor.id,
                    scan_type="FILESYSTEM", status=result.status,
                    assets_found=len(result.files), total_size_bytes=summary["total_size_bytes"],
                    started_at=start, completed_at=finish, scan_details={
                        "method": "filesystem_sha256_v1", "issues": result.issues,
                        "summary": summary, "snapshot": [file.snapshot() for file in result.files],
                        "entries_examined": result.entries, "bytes_read": result.bytes_read,
                    })
    db.add(scan)
    db.add(AuditLog(user_id=actor.id, action="SCAN", entity_type="data_sources", entity_id=source.id,
                    new_values={"scan_id": str(scan.id), "status": result.status,
                                "assets_found": len(result.files), "total_size_bytes": summary["total_size_bytes"]}))
    db.commit()
    db.refresh(scan)
    return scan
