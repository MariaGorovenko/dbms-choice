from datetime import datetime, timezone, timedelta
import pytest
from app.ecology import AssetInfo, assess_assets

NOW = datetime(2026, 11, 23, tzinfo=timezone.utc)

def item(id, size, hash=None, days=None):
    date = NOW - timedelta(days=days) if days is not None else None
    return AssetInfo(id, f'file-{id}', size, hash, date, None)

def test_empty():
    r = assess_assets([], now=NOW)
    assert r['ecology_score'] == 1 and r['quality_score'] == 1

def test_exact_duplicate_keeps_one():
    r = assess_assets([item('a', 100, 'same', 1), item('b', 100, 'same', 1)], now=NOW)
    assert r['duplicate_size_bytes'] == 100
    assert r['ecology_score'] == 0.5

def test_same_hash_different_size_not_duplicate():
    r = assess_assets([item('a', 100, 'same', 1), item('b', 50, 'same', 1)], now=NOW)
    assert r['duplicate_size_bytes'] == 0

def test_stale_and_overlap_not_double_counted():
    r = assess_assets([item('a', 100, 'x', 400), item('b', 100, 'x', 400), item('c', 100, 'z', 1)], now=NOW)
    assert r['duplicate_size_bytes'] == 100
    assert r['stale_size_bytes'] == 200
    assert r['potential_optimization_bytes'] == 200
    assert r['ecology_score'] == pytest.approx(1/3, abs=1e-5)

def test_unknown_dates_not_stale():
    r = assess_assets([item('a', 100)], now=NOW)
    assert r['stale_size_bytes'] == 0 and r['quality_score'] == 0

def test_explicit_coefficients_only():
    r = assess_assets([item('a', 10**9, days=1)], now=NOW,
                      monthly_cost_per_gb=2.5, annual_kwh_per_gb=3)
    assert r['estimated_monthly_cost'] == 2.5
    assert r['estimated_annual_energy_kwh'] == 3
    assert assess_assets([item('a', 10**9, days=1)], now=NOW)['estimated_monthly_cost'] is None

def test_invalid_inputs():
    with pytest.raises(ValueError):
        assess_assets([item('a', -1)], now=NOW)
    with pytest.raises(ValueError):
        assess_assets([item('a', 1), item('a', 2)], now=NOW)
    with pytest.raises(ValueError):
        assess_assets([], now=NOW, stale_days=0)
