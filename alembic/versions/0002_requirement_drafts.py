"""Store structured requirement collection drafts.

Revision ID: 0002_requirement_drafts
Revises: 0001_initial_schema
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0002_requirement_drafts'
down_revision = '0001_initial_schema'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('requirement_drafts',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column('user_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('profile_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('system_profiles.id', ondelete='SET NULL'), nullable=True),
        sa.Column('state', postgresql.JSONB(), nullable=False),
        sa.Column('revision', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index('ix_requirement_drafts_user_id', 'requirement_drafts', ['user_id'])


def downgrade():
    op.drop_index('ix_requirement_drafts_user_id', table_name='requirement_drafts')
    op.drop_table('requirement_drafts')
