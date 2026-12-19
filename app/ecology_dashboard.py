"""Read models for current registry totals and immutable ecological snapshots."""
from collections import defaultdict
from decimal import Decimal
from sqlalchemy import func, or_, select

from app.models import DataAsset, DataSource, SystemProfile, User


def visible_sources(user):
    stmt = select(DataSource).join(SystemProfile, SystemProfile.id == DataSource.profile_id)
    if user.role != "admin":
        stmt = stmt.where(DataSource.user_id == user.id,
                          or_(SystemProfile.user_id == user.id, SystemProfile.is_template.is_(True)))
    return stmt


def distribution(snapshot):
    """Historic category labels only; never look up mutable current assets."""
    if not isinstance(snapshot, list):
        return None
    grouped = defaultdict(lambda: {"assets_found": 0, "size_bytes": 0})
    for item in snapshot:
        category = item.get("asset_type") or None
        grouped[category]["assets_found"] += 1
        grouped[category]["size_bytes"] += item["size_bytes"]
    return [{"category": key, **item} for key, item in sorted(grouped.items(), key=lambda pair: pair[0] or "")]


def snapshot_effect(details, total):
    potential = details.get("potential_optimization_bytes")
    if potential is None or not 0 <= potential <= total:
        return None
    def estimate(key):
        coefficient = details.get(key)
        if coefficient is None:
            return None
        return round(float(Decimal(potential) / Decimal(10**9) * Decimal(str(coefficient))), 4)
    return {"remaining_bytes": total - potential,
            "potential_monthly_savings": estimate("monthly_cost_per_gb"),
            "potential_annual_energy_savings_kwh": estimate("annual_kwh_per_gb")}


def registry_overview(db, user):
    scope = visible_sources(user)
    sources = db.scalars(scope.order_by(DataSource.name, DataSource.id)).all()
    # Use the same authorization predicate for totals as for the listed sources.
    active_ids = scope.with_only_columns(DataSource.id).where(DataSource.is_active.is_(True))
    rows = db.execute(select(DataAsset.asset_type, DataAsset.status, func.count(DataAsset.id),
                             func.coalesce(func.sum(DataAsset.size_bytes), 0))
                      .where(DataAsset.source_id.in_(active_ids))
                      .group_by(DataAsset.asset_type, DataAsset.status)).all()
    grouped = defaultdict(lambda: {"assets_found": 0, "size_bytes": 0})
    statuses = defaultdict(lambda: {"assets_found": 0, "size_bytes": 0})
    for category, status, count, size in rows:
        statuses[status]["assets_found"] += int(count)
        statuses[status]["size_bytes"] += int(size)
        if status == "ACTIVE":
            grouped[category]["assets_found"] += int(count)
            grouped[category]["size_bytes"] += int(size)
    users = None
    if user.role == "admin":
        counts = db.execute(select(User.role, func.count(User.id)).group_by(User.role)).all()
        users = {"total": sum(int(n) for _, n in counts), "by_role": {role: int(n) for role, n in counts}}
    return {
        "sources_found": len(sources), "active_sources": sum(bool(s.is_active) for s in sources),
        "assets_found": sum(item["assets_found"] for item in grouped.values()),
        "total_size_bytes": sum(item["size_bytes"] for item in grouped.values()),
        "categories": [{"category": key, **item} for key, item in sorted(grouped.items())],
        "registry_statuses": [{"status": key, **item} for key, item in sorted(statuses.items())],
        "users": users,
    }, sources
