"""Read-model tests: no historical mutation and no fabricated coefficients."""
from types import SimpleNamespace
from uuid import uuid4
from unittest.mock import MagicMock

import pytest
from sqlalchemy.dialects import postgresql

from app.ecology_dashboard import distribution, snapshot_effect, registry_overview, visible_sources
from app.ecology_adapter import AssessmentRangeError, validate_storage_range


def test_snapshot_distribution_uses_saved_categories_and_unknown_is_explicit():
    snapshot = [{"asset_type": "export", "size_bytes": 30}, {"size_bytes": 10},
                {"asset_type": "export", "size_bytes": 20}, {"asset_type": "backup", "size_bytes": 5}]
    assert distribution(snapshot) == [
        {"category": None, "assets_found": 1, "size_bytes": 10},
        {"category": "backup", "assets_found": 1, "size_bytes": 5},
        {"category": "export", "assets_found": 2, "size_bytes": 50},
    ]
    assert distribution(None) is None
    assert distribution([]) == []


def test_effect_uses_union_and_retains_unknown_coefficients():
    details = {"potential_optimization_bytes": 2 * 10**9, "monthly_cost_per_gb": 4, "annual_kwh_per_gb": None}
    assert snapshot_effect(details, 3 * 10**9) == {"remaining_bytes": 10**9,
        "potential_monthly_savings": 8.0, "potential_annual_energy_savings_kwh": None}
    details["annual_kwh_per_gb"] = 0
    assert snapshot_effect(details, 3 * 10**9)["potential_annual_energy_savings_kwh"] == 0
    assert snapshot_effect(details, 1) is None
    assert snapshot_effect({}, 0) is None


def test_source_scope_compiles_owner_and_profile_authorization():
    user = SimpleNamespace(id=uuid4(), role="analyst")
    stmt = str(visible_sources(user).compile(dialect=postgresql.dialect()))
    assert "JOIN system_profiles" in stmt
    assert "data_sources.user_id =" in stmt and "system_profiles.user_id =" in stmt
    assert "system_profiles.is_template IS true" in stmt


def test_registry_ignores_archived_missing_and_deleted_in_active_totals():
    actor = SimpleNamespace(id=uuid4(), role="analyst")
    db = MagicMock()
    db.scalars.return_value.all.return_value = [SimpleNamespace(is_active=True), SimpleNamespace(is_active=False)]
    db.execute.return_value.all.return_value = [
        ("export", "ACTIVE", 2, 30), ("export", "ARCHIVED", 1, 20),
        ("backup", "DELETED", 1, 15), ("export", "MISSING", 1, 10),
        ("report", "UNVERIFIED", 1, 7), ("report", "ACTIVE", 1, 5),
    ]
    result, sources = registry_overview(db, actor)
    assert len(sources) == 2 and result["active_sources"] == 1
    assert result["assets_found"] == 3 and result["total_size_bytes"] == 35
    assert result["users"] is None
    assert sum(row["size_bytes"] for row in result["categories"]) == 35
    assert db.execute.call_count == 1


@pytest.mark.parametrize("total,cost,energy", [(2**63, None, None), (10, 10**8, None), (10, None, float("inf"))])
def test_out_of_range_estimates_rejected_before_storage(total, cost, energy):
    with pytest.raises(AssessmentRangeError):
        validate_storage_range({"total_size_bytes": total, "estimated_monthly_cost": cost,
                                "estimated_annual_energy_kwh": energy})


def test_zero_and_missing_estimates_are_distinct_valid_values():
    validate_storage_range({"total_size_bytes": 0, "estimated_monthly_cost": 0, "estimated_annual_energy_kwh": None})
