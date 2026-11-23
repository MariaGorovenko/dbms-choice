from app.extended_criteria import NEW_CRITERIA, EXISTING_CODES, ALL_EXPECTED_CODES, CONTEXT_QUESTIONS, validate_catalog
from app.extend_catalog import extend_catalog


def test_catalog_valid_and_25_total():
    assert validate_catalog()
    assert len(NEW_CRITERIA) == 18
    assert len(ALL_EXPECTED_CODES) == 25


def test_no_collision_with_existing():
    assert not ({x.code for x in NEW_CRITERIA} & EXISTING_CODES)


def test_guidance_and_evidence():
    assert all(x.question and x.example and x.evidence_policy for x in NEW_CRITERIA)
    assert {x.evidence_policy for x in NEW_CRITERIA} <= {"official_docs", "provider_specific", "deployment_specific", "scenario_estimate", "benchmark_required"}


def test_numeric_measurements_are_not_seeded():
    for x in NEW_CRITERIA:
        if x.value_type == "numeric":
            assert x.unit and x.evidence_policy in {"scenario_estimate", "benchmark_required"}


def test_context_not_in_scoring_catalog():
    assert {x["code"] for x in CONTEXT_QUESTIONS}.isdisjoint(ALL_EXPECTED_CODES)


class FakeDb:
    def __init__(self, codes=()):
        self.codes = list(codes)
        self.added = []
        self.commits = 0
    def scalars(self, statement):
        return self
    def all(self):
        return self.codes
    def add(self, item):
        self.added.append(item)
    def commit(self):
        self.commits += 1


def test_dry_run_does_not_write():
    db = FakeDb()
    result = extend_catalog(db)
    assert result["missing"] == 18 and result["inserted"] == 0
    assert db.added == [] and db.commits == 0


def test_apply_adds_only_missing_and_preserves_existing():
    db = FakeDb([NEW_CRITERIA[0].code])
    result = extend_catalog(db, apply=True)
    assert result["inserted"] == 17 and len(db.added) == 17 and db.commits == 1
    assert NEW_CRITERIA[0].code not in {x.code for x in db.added}
