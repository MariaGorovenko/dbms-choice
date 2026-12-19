"""Backup operation queue and result metadata."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0005_backup_operations"
down_revision = "0004_catalog_cache_revision"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("backup_records", sa.Column("pending_action", sa.String(20), nullable=True))
    op.add_column("backup_records", sa.Column("requested_by", postgresql.UUID(as_uuid=True),
              sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True))
    op.add_column("backup_records", sa.Column("details", postgresql.JSONB(), nullable=False,
              server_default=sa.text("'{}'::jsonb")))


def downgrade():
    op.drop_column("backup_records", "details")
    op.drop_column("backup_records", "requested_by")
    op.drop_column("backup_records", "pending_action")
