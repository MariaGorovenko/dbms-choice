from sqlalchemy import ForeignKeyConstraint
from app.database import Base
import app.models  # noqa: F401
import app.requirement_drafts_store  # noqa: F401

EXPECTED = {
    'users', 'audit_logs', 'dbms', 'criteria', 'dbms_criteria',
    'system_profiles', 'profile_requirements', 'evaluations',
    'evaluation_results', 'data_sources', 'data_assets',
    'data_scans', 'ecology_assessments',
    'ecology_recommendations', 'retention_policies',
    'backup_records', 'requirement_drafts', 'workflow_evaluations', 'catalog_cache_revision',
}


def test_all_19_tables_registered():
    assert set(Base.metadata.tables) == EXPECTED


def test_all_foreign_keys_resolve():
    for table in Base.metadata.tables.values():
        for fk in table.foreign_keys:
            assert fk.column.table.name in EXPECTED


def test_schema_can_be_sorted_for_creation():
    assert len(Base.metadata.sorted_tables) == len(EXPECTED)