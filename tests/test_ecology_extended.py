from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from app.ecology_extended import extended_metrics

def test_four_group_score_and_unknowns():
    now = datetime(2026,12,19,tzinfo=timezone.utc)
    a = SimpleNamespace(path_or_name="test.csv", content_hash="a"*64, size_bytes=100,
        asset_type="export", owner_name="demo", created_at_source=now-timedelta(days=500),
        modified_at_source=now-timedelta(days=400), accessed_at_source=now-timedelta(days=400))
    base = {"total_size_bytes":100,"duplicate_size_bytes":0}
    result = extended_metrics([a],base,now=now,budget_gb=1,stale_days=365,
        compressed={("test.csv","a"*64,100):50})
    assert result["score"] == .75
    assert result["compression_ratio"] == .5 and result["mean_age_days"] == 500
    assert result["expired_share_of_covered"] is None
    a.modified_at_source = a.accessed_at_source = None
    result = extended_metrics([a],base,now=now,budget_gb=1,stale_days=365)
    assert result["score"] is None and result["components"]["freshness"] is None
    assert result["compression_ratio"] is None

def test_empty_score_is_unknown():
    assert extended_metrics([],{"total_size_bytes":0,"duplicate_size_bytes":0},
        now=datetime.now(timezone.utc),budget_gb=1,stale_days=365)["score"] is None
