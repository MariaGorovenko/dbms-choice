"""Initial schema: 16 approved tables.

Revision ID: 0001_initial_schema
Revises:
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('backup_records',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('backup_type', sa.String(length=20), nullable=False),
    sa.Column('parent_backup_id', sa.UUID(), nullable=True),
    sa.Column('storage_path', sa.Text(), nullable=False),
    sa.Column('checksum', sa.String(length=128), nullable=False),
    sa.Column('size_bytes', sa.BigInteger(), nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('verified_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('restored_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint("backup_type = 'INCREMENTAL' OR parent_backup_id IS NULL", name='ck_backup_records_parent'),
    sa.CheckConstraint("backup_type IN ('FULL','INCREMENTAL')", name='ck_backup_records_type'),
    sa.CheckConstraint('parent_backup_id IS NULL OR parent_backup_id <> id', name='ck_backup_records_no_self_parent'),
    sa.CheckConstraint('size_bytes >= 0', name='ck_backup_records_size'),
    sa.ForeignKeyConstraint(['parent_backup_id'], ['backup_records.id'], ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id')
    )

    op.create_table('criteria',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('code', sa.String(length=100), nullable=False),
    sa.Column('name', sa.String(length=150), nullable=False),
    sa.Column('category', sa.String(length=50), nullable=False),
    sa.Column('description', sa.Text(), nullable=False),
    sa.Column('value_type', sa.String(length=20), nullable=False),
    sa.Column('unit', sa.String(length=30), nullable=True),
    sa.Column('direction', sa.String(length=10), nullable=False),
    sa.Column('is_active', sa.Boolean(), server_default=sa.text('true'), nullable=False),
    sa.CheckConstraint("direction IN ('MAX','MIN','TARGET')", name='ck_criteria_direction'),
    sa.CheckConstraint("value_type IN ('numeric','text','boolean')", name='ck_criteria_value_type'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('code')
    )

    op.create_table('dbms',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('name', sa.String(length=100), nullable=False),
    sa.Column('category', sa.String(length=50), nullable=False),
    sa.Column('description', sa.Text(), nullable=False),
    sa.Column('license_type', sa.String(length=100), nullable=False),
    sa.Column('official_url', sa.Text(), nullable=True),
    sa.Column('is_active', sa.Boolean(), server_default=sa.text('true'), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('name')
    )

    op.create_table('users',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('email', sa.String(length=255), nullable=False),
    sa.Column('password_hash', sa.Text(), nullable=False),
    sa.Column('full_name', sa.String(length=255), nullable=False),
    sa.Column('role', sa.String(length=20), server_default='analyst', nullable=False),
    sa.Column('is_active', sa.Boolean(), server_default=sa.text('true'), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("role IN ('admin','analyst')", name='ck_users_role'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('email')
    )

    op.create_table('audit_logs',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('user_id', sa.UUID(), nullable=True),
    sa.Column('action', sa.String(length=50), nullable=False),
    sa.Column('entity_type', sa.String(length=50), nullable=False),
    sa.Column('entity_id', sa.UUID(), nullable=True),
    sa.Column('old_values', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('new_values', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id')
    )

    op.create_index('ix_audit_logs_user_created', 'audit_logs', ['user_id', 'created_at'], unique=False)

    op.create_table('dbms_criteria',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('dbms_id', sa.UUID(), nullable=False),
    sa.Column('criterion_id', sa.UUID(), nullable=False),
    sa.Column('value_numeric', sa.Numeric(), nullable=True),
    sa.Column('value_text', sa.Text(), nullable=True),
    sa.Column('value_bool', sa.Boolean(), nullable=True),
    sa.Column('source_url', sa.Text(), nullable=True),
    sa.Column('measured_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint('(CASE WHEN value_numeric IS NOT NULL THEN 1 ELSE 0 END + CASE WHEN value_text IS NOT NULL THEN 1 ELSE 0 END + CASE WHEN value_bool IS NOT NULL THEN 1 ELSE 0 END) = 1', name='ck_dbms_criteria_one_value'),
    sa.ForeignKeyConstraint(['criterion_id'], ['criteria.id'], ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['dbms_id'], ['dbms.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('dbms_id', 'criterion_id', name='uq_dbms_criteria_pair')
    )

    op.create_table('system_profiles',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('user_id', sa.UUID(), nullable=True),
    sa.Column('name', sa.String(length=150), nullable=False),
    sa.Column('description', sa.Text(), nullable=True),
    sa.Column('scenario_type', sa.String(length=50), nullable=False),
    sa.Column('is_template', sa.Boolean(), server_default=sa.text('false'), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id')
    )

    op.create_index('ix_system_profiles_user', 'system_profiles', ['user_id'], unique=False)

    op.create_table('data_sources',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('profile_id', sa.UUID(), nullable=False),
    sa.Column('user_id', sa.UUID(), nullable=True),
    sa.Column('name', sa.String(length=150), nullable=False),
    sa.Column('source_type', sa.String(length=50), nullable=False),
    sa.Column('connection_config', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('is_active', sa.Boolean(), server_default=sa.text('true'), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('last_scanned_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['profile_id'], ['system_profiles.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id')
    )

    op.create_index('ix_data_sources_profile', 'data_sources', ['profile_id'], unique=False)

    op.create_table('evaluations',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('profile_id', sa.UUID(), nullable=False),
    sa.Column('user_id', sa.UUID(), nullable=True),
    sa.Column('algorithm_version', sa.String(length=30), nullable=False),
    sa.Column('requirements_snapshot', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint("status IN ('pending','running','completed','failed')", name='ck_evaluations_status'),
    sa.ForeignKeyConstraint(['profile_id'], ['system_profiles.id'], ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id')
    )

    op.create_index('ix_evaluations_profile_created', 'evaluations', ['profile_id', 'created_at'], unique=False)

    op.create_table('profile_requirements',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('profile_id', sa.UUID(), nullable=False),
    sa.Column('criterion_id', sa.UUID(), nullable=False),
    sa.Column('target_numeric', sa.Numeric(), nullable=True),
    sa.Column('target_text', sa.Text(), nullable=True),
    sa.Column('target_bool', sa.Boolean(), nullable=True),
    sa.Column('weight', sa.Numeric(precision=6, scale=5), nullable=False),
    sa.Column('is_mandatory', sa.Boolean(), server_default=sa.text('false'), nullable=False),
    sa.CheckConstraint('(CASE WHEN target_numeric IS NOT NULL THEN 1 ELSE 0 END + CASE WHEN target_text IS NOT NULL THEN 1 ELSE 0 END + CASE WHEN target_bool IS NOT NULL THEN 1 ELSE 0 END) = 1', name='ck_profile_requirements_one_value'),
    sa.CheckConstraint('weight >= 0 AND weight <= 1', name='ck_profile_requirements_weight'),
    sa.ForeignKeyConstraint(['criterion_id'], ['criteria.id'], ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['profile_id'], ['system_profiles.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('profile_id', 'criterion_id', name='uq_profile_requirements_pair')
    )

    op.create_table('data_assets',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('source_id', sa.UUID(), nullable=False),
    sa.Column('path_or_name', sa.Text(), nullable=False),
    sa.Column('asset_type', sa.String(length=30), nullable=False),
    sa.Column('size_bytes', sa.BigInteger(), nullable=False),
    sa.Column('content_hash', sa.String(length=128), nullable=True),
    sa.Column('owner_name', sa.Text(), nullable=True),
    sa.Column('created_at_source', sa.DateTime(timezone=True), nullable=True),
    sa.Column('modified_at_source', sa.DateTime(timezone=True), nullable=True),
    sa.Column('accessed_at_source', sa.DateTime(timezone=True), nullable=True),
    sa.Column('discovered_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('status', sa.String(length=30), server_default='ACTIVE', nullable=False),
    sa.CheckConstraint('size_bytes >= 0', name='ck_data_assets_size'),
    sa.ForeignKeyConstraint(['source_id'], ['data_sources.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('source_id', 'path_or_name', name='uq_data_assets_source_path')
    )

    op.create_table('data_scans',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('source_id', sa.UUID(), nullable=False),
    sa.Column('initiated_by', sa.UUID(), nullable=True),
    sa.Column('scan_type', sa.String(length=20), nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('assets_found', sa.Integer(), server_default='0', nullable=False),
    sa.Column('total_size_bytes', sa.BigInteger(), server_default='0', nullable=False),
    sa.Column('scan_details', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('started_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint('assets_found >= 0 AND total_size_bytes >= 0', name='ck_data_scans_counts'),
    sa.ForeignKeyConstraint(['initiated_by'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['source_id'], ['data_sources.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )

    op.create_index('ix_data_scans_source_started', 'data_scans', ['source_id', 'started_at'], unique=False)

    op.create_table('evaluation_results',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('evaluation_id', sa.UUID(), nullable=False),
    sa.Column('dbms_id', sa.UUID(), nullable=False),
    sa.Column('rank', sa.Integer(), nullable=True),
    sa.Column('total_score', sa.Numeric(precision=8, scale=5), nullable=True),
    sa.Column('is_eligible', sa.Boolean(), nullable=False),
    sa.Column('explanation', sa.Text(), nullable=False),
    sa.Column('score_details', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.CheckConstraint('rank IS NULL OR rank > 0', name='ck_evaluation_results_rank'),
    sa.ForeignKeyConstraint(['dbms_id'], ['dbms.id'], ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['evaluation_id'], ['evaluations.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('evaluation_id', 'dbms_id', name='uq_evaluation_results_pair')
    )

    op.create_table('retention_policies',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('source_id', sa.UUID(), nullable=False),
    sa.Column('name', sa.String(length=150), nullable=False),
    sa.Column('asset_type', sa.String(length=30), nullable=True),
    sa.Column('retention_days', sa.Integer(), nullable=False),
    sa.Column('action', sa.String(length=20), nullable=False),
    sa.Column('requires_confirmation', sa.Boolean(), server_default=sa.text('true'), nullable=False),
    sa.Column('is_active', sa.Boolean(), server_default=sa.text('true'), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("action IN ('ARCHIVE','DELETE')", name='ck_retention_policies_action'),
    sa.CheckConstraint('retention_days > 0', name='ck_retention_policies_days'),
    sa.ForeignKeyConstraint(['source_id'], ['data_sources.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )

    op.create_table('ecology_assessments',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('scan_id', sa.UUID(), nullable=False),
    sa.Column('total_size_bytes', sa.BigInteger(), nullable=False),
    sa.Column('duplicate_size_bytes', sa.BigInteger(), nullable=False),
    sa.Column('stale_size_bytes', sa.BigInteger(), nullable=False),
    sa.Column('quality_score', sa.Numeric(precision=6, scale=5), nullable=True),
    sa.Column('ecology_score', sa.Numeric(precision=6, scale=5), nullable=True),
    sa.Column('estimated_cost', sa.Numeric(precision=12, scale=4), nullable=True),
    sa.Column('estimated_energy_kwh', sa.Numeric(precision=12, scale=4), nullable=True),
    sa.Column('calculation_details', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint('(quality_score IS NULL OR quality_score BETWEEN 0 AND 1) AND (ecology_score IS NULL OR ecology_score BETWEEN 0 AND 1)', name='ck_ecology_assessments_scores'),
    sa.CheckConstraint('total_size_bytes >= 0 AND duplicate_size_bytes >= 0 AND stale_size_bytes >= 0 AND duplicate_size_bytes <= total_size_bytes AND stale_size_bytes <= total_size_bytes', name='ck_ecology_assessments_sizes'),
    sa.ForeignKeyConstraint(['scan_id'], ['data_scans.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )

    op.create_table('ecology_recommendations',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('assessment_id', sa.UUID(), nullable=False),
    sa.Column('asset_id', sa.UUID(), nullable=True),
    sa.Column('recommendation_type', sa.String(length=50), nullable=False),
    sa.Column('description', sa.Text(), nullable=False),
    sa.Column('estimated_savings_bytes', sa.BigInteger(), nullable=True),
    sa.Column('status', sa.String(length=20), server_default='PROPOSED', nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('resolved_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint('estimated_savings_bytes IS NULL OR estimated_savings_bytes >= 0', name='ck_ecology_recommendations_savings'),
    sa.ForeignKeyConstraint(['assessment_id'], ['ecology_assessments.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['asset_id'], ['data_assets.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id')
    )


def downgrade():
    op.drop_table('ecology_recommendations')
    op.drop_table('ecology_assessments')
    op.drop_table('retention_policies')
    op.drop_table('evaluation_results')
    op.drop_table('data_scans')
    op.drop_table('data_assets')
    op.drop_table('profile_requirements')
    op.drop_table('evaluations')
    op.drop_table('data_sources')
    op.drop_table('system_profiles')
    op.drop_table('dbms_criteria')
    op.drop_table('audit_logs')
    op.drop_table('users')
    op.drop_table('dbms')
    op.drop_table('criteria')
    op.drop_table('backup_records')
