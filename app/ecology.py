"""Transparent, metadata-only ecology assessment; no destructive operations."""
from __future__ import annotations
from dataclasses import dataclass, asdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from collections import defaultdict

@dataclass(frozen=True)
class AssetInfo:
    id: str
    name: str
    size_bytes: int
    content_hash: str | None = None
    modified_at: datetime | None = None
    accessed_at: datetime | None = None


def assess_assets(assets: list[AssetInfo], *, now: datetime | None = None,
                  stale_days: int = 365, monthly_cost_per_gb: float | None = None,
                  annual_kwh_per_gb: float | None = None) -> dict:
    """Return conservative metadata indicators. GB = 10**9 bytes.

    Exact duplicates require equal nonempty hashes AND equal sizes. One copy
    per group is retained. Staleness uses latest available access/modify date.
    Overlap is counted once when computing potential removable bytes.
    """
    if stale_days <= 0:
        raise ValueError('stale_days must be positive')
    for name, val in [('monthly_cost_per_gb', monthly_cost_per_gb),
                      ('annual_kwh_per_gb', annual_kwh_per_gb)]:
        if val is not None and (not isinstance(val, (int, float)) or not 0 <= val < float('inf')):
            raise ValueError(f'{name} must be finite and nonnegative')
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        raise ValueError('now must be timezone-aware')
    if any(a.size_bytes < 0 for a in assets):
        raise ValueError('asset sizes must be nonnegative')
    ids = [a.id for a in assets]
    if len(ids) != len(set(ids)):
        raise ValueError('asset IDs must be unique')
    total = sum(a.size_bytes for a in assets)
    cutoff = now - timedelta(days=stale_days)
    groups = defaultdict(list)
    for a in assets:
        if a.content_hash and a.content_hash.strip():
            groups[(a.content_hash.strip(), a.size_bytes)].append(a)
    duplicates = []
    for group in groups.values():
        # deterministic retained copy; all other copies are potential duplicates
        duplicates.extend(sorted(group, key=lambda a: a.id)[1:])
    duplicate_ids = {a.id for a in duplicates}
    stale = []
    unknown_age = []
    for a in assets:
        dates = [d.astimezone(timezone.utc) for d in (a.modified_at, a.accessed_at)
                 if d is not None and d.tzinfo is not None]
        if not dates:
            unknown_age.append(a)
        elif max(dates) < cutoff:
            stale.append(a)
    stale_ids = {a.id for a in stale}
    dup_bytes = sum(a.size_bytes for a in duplicates)
    stale_bytes = sum(a.size_bytes for a in stale)
    candidate_ids = duplicate_ids | stale_ids
    potential_bytes = sum(a.size_bytes for a in assets if a.id in candidate_ids)
    score = round(1 - potential_bytes / total, 5) if total else 1.0
    quality = round(1 - (len(unknown_age) / len(assets)), 5) if assets else 1.0
    recommendations = []
    for a in duplicates:
        recommendations.append({'asset_id': a.id, 'type': 'REVIEW_DUPLICATE',
                                'description': f'Проверить возможный дубликат: {a.name}',
                                'potential_bytes': a.size_bytes})
    for a in stale:
        recommendations.append({'asset_id': a.id, 'type': 'REVIEW_STALE',
                                'description': f'Проверить необходимость хранения: {a.name}',
                                'potential_bytes': a.size_bytes})
    for a in unknown_age:
        recommendations.append({'asset_id': a.id, 'type': 'CHECK_METADATA',
                                'description': f'Уточнить дату изменения/доступа: {a.name}',
                                'potential_bytes': None})
    gb = Decimal(total) / Decimal(10**9)
    def estimate(coefficient):
        return round(float(gb * Decimal(str(coefficient))), 4) if coefficient is not None else None
    return {
        'assets_found': len(assets), 'total_size_bytes': total,
        'duplicate_size_bytes': dup_bytes, 'stale_size_bytes': stale_bytes,
        'potential_optimization_bytes': potential_bytes,
        'unknown_age_assets': len(unknown_age),
        'quality_score': quality, 'ecology_score': score,
        'estimated_monthly_cost': estimate(monthly_cost_per_gb),
        'estimated_annual_energy_kwh': estimate(annual_kwh_per_gb),
        'recommendations': recommendations,
        'methodology': {'version': 'metadata-v1', 'stale_days': stale_days,
                        'gb_definition': 10**9, 'duplicates': 'same hash and size',
                        'staleness': 'latest available access/modified date older than cutoff',
                        'score': '1 - union(duplicate, stale) bytes / total bytes',
                        'quality': 'fraction of assets with at least one valid date',
                        'limitations': 'No content inspection; no deletion; hashes are assumed reliable; cost/energy require user coefficients.'}
    }
