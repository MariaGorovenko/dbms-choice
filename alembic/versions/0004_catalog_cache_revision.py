"""Transactional catalog cache invalidation, including offline imports.

Revision ID: 0004_catalog_cache_revision
Revises: 0003_workflow_history
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0004_catalog_cache_revision"
down_revision = "0003_workflow_history"
branch_labels = None
depends_on = None

TABLES = ("dbms", "criteria", "dbms_criteria")


def upgrade():
    op.create_table(
        "catalog_cache_revision",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("version", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.CheckConstraint("id = 1", name="ck_catalog_cache_revision_singleton"),
    )
    op.execute("INSERT INTO catalog_cache_revision (id) VALUES (1)")
    op.execute("""
        CREATE FUNCTION dbms_choice_bump_catalog_revision() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            UPDATE catalog_cache_revision SET version = gen_random_uuid() WHERE id = 1;
            RETURN NULL;
        END;
        $$
    """)
    for table in TABLES:
        op.execute(f"""
            CREATE TRIGGER dbms_choice_catalog_revision
            AFTER INSERT OR UPDATE OR DELETE OR TRUNCATE ON {table}
            FOR EACH STATEMENT EXECUTE FUNCTION dbms_choice_bump_catalog_revision()
        """)


def downgrade():
    for table in reversed(TABLES):
        op.execute(f"DROP TRIGGER dbms_choice_catalog_revision ON {table}")
    op.execute("DROP FUNCTION dbms_choice_bump_catalog_revision()")
    op.drop_table("catalog_cache_revision")
