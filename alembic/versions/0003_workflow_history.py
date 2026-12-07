"""Preserve workflow calculation history and support safe draft removal.

Revision ID: 0003_workflow_history
Revises: 0002_requirement_drafts
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0003_workflow_history'
down_revision = '0002_requirement_drafts'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('requirement_drafts', sa.Column('archived_at', sa.DateTime(timezone=True), nullable=True))
    op.create_table('workflow_evaluations',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column('draft_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('requirement_drafts.id', ondelete='CASCADE'), nullable=False),
        sa.Column('revision', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('snapshot', postgresql.JSONB(), nullable=False),
        sa.UniqueConstraint('draft_id', 'revision', name='uq_workflow_evaluation_revision'))
    op.create_index('ix_workflow_evaluations_draft_id', 'workflow_evaluations', ['draft_id'])
    # Only the last saved report is recoverable. Do not attribute current metadata
    # or invent a calculation timestamp; updated_at is the recovery reference date.
    op.execute("""
        INSERT INTO workflow_evaluations (id, draft_id, revision, created_at, snapshot)
        SELECT gen_random_uuid(), id, revision, updated_at,
               jsonb_build_object('draft', state - 'last_report', 'report', state->'last_report',
                 'catalog', '[]'::jsonb, 'sources', '[]'::jsonb,
                 'recovered', true, 'algorithm_version', 'unknown')
        FROM requirement_drafts
        WHERE jsonb_typeof(state->'last_report') = 'object'
    """)


def downgrade():
    # Downgrade discards historical snapshots; take a database backup first.
    op.drop_index('ix_workflow_evaluations_draft_id', table_name='workflow_evaluations')
    op.drop_table('workflow_evaluations')
    op.drop_column('requirement_drafts', 'archived_at')
