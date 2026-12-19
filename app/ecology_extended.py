"""Supplementary four-group score, independent of metadata-v1 and DBMS ranking."""
from datetime import timedelta
import re
from types import SimpleNamespace
from app.inventory import version_groups
from app.retention import applicable_policy


def extended_metrics(assets, base, *, now, budget_gb, stale_days, rules=(), compressed=None):
    total = base["total_size_bytes"]
    n = len(assets)
    def share(value, denominator):
        return round(value / denominator, 5) if denominator else None
    compressed = compressed or {}
    known_compressed = [(a.size_bytes, compressed[(a.path_or_name, a.content_hash, a.size_bytes)])
                        for a in assets if (a.path_or_name, a.content_hash, a.size_bytes) in compressed]
    versions = version_groups([SimpleNamespace(path=a.path_or_name) for a in assets])
    old_paths = {path for group in versions for path in group["older"]}
    older = sum(a.size_bytes for a in assets if a.path_or_name in old_paths)
    backup_bytes = sum(a.size_bytes for a in assets if a.asset_type == "backup")
    known_dates = stale = expired = eligible = missing = invalid = inconsistent = 0
    ages = []
    for a in assets:
        dates = [d for d in (a.modified_at_source, a.accessed_at_source) if d is not None and d.tzinfo is not None]
        if dates:
            known_dates += 1
            stale += max(dates) < now - timedelta(days=stale_days)
        if a.created_at_source is not None and a.created_at_source.tzinfo is not None and a.created_at_source <= now:
            ages.append((now - a.created_at_source).total_seconds() / 86400)
        fields = (a.path_or_name, a.asset_type, a.size_bytes, a.owner_name, a.content_hash,
                  a.created_at_source, a.modified_at_source, a.accessed_at_source)
        missing += any(v is None or v == "" for v in fields)
        all_dates = [d for d in (a.created_at_source, *dates) if d is not None and d.tzinfo is not None]
        bad_time = any(d > now for d in all_dates) or (a.created_at_source is not None and
                    a.created_at_source.tzinfo is not None and any(d < a.created_at_source for d in dates))
        inconsistent += bool(bad_time)
        bad_hash = bool(a.content_hash and not re.fullmatch(r"[0-9a-fA-F]{32}|[0-9a-fA-F]{64}", a.content_hash))
        invalid += bool(bad_time or bad_hash)
        policy = applicable_policy(a, rules)
        if policy and a.modified_at_source and a.modified_at_source.tzinfo:
            eligible += 1
            expired += a.modified_at_source <= now - timedelta(days=policy.retention_days)
    # The storage budget is a scenario parameter, not a measured capacity.
    # Redundancy score uses byte duplicates as verified waste, not necessary backups.
    components = {
        "volume": round(min(1.0, budget_gb * 10**9 / total), 5) if budget_gb is not None and total else None,
        "redundancy": round(1 - base["duplicate_size_bytes"] / total, 5) if total else None,
        "freshness": round(1 - stale / known_dates, 5) if known_dates else None,
        "quality": round(1 - (missing + invalid) / (2*n), 5) if n else None,
    }
    # Do not silently renormalize weights or replace unknowns with zero.
    score = round(sum(components.values()) / 4, 5) if all(v is not None for v in components.values()) else None
    return {
        "version": "four-groups-v1", "score": score, "weights": {k: .25 for k in components},
        "components": components, "budget_gb": budget_gb, "backup_share": share(backup_bytes, total),
        "older_version_share": share(older, total),
        "compression_ratio": share(sum(c for _,c in known_compressed), sum(s for s,_ in known_compressed)),
        "compression_coverage": share(sum(s for s,_ in known_compressed), total),
        "known_age_objects": len(ages), "mean_age_days": round(sum(ages)/len(ages), 2) if ages else None,
        "max_age_days": round(max(ages), 2) if ages else None,
        "known_freshness_objects": known_dates, "stale_share_of_known": share(stale, known_dates),
        "retention_covered_objects": eligible, "expired_share_of_covered": share(expired, eligible),
        "missing_metadata_share": share(missing, n), "invalid_metadata_share": share(invalid, n),
        "inconsistent_date_share": share(inconsistent, n),
    }
