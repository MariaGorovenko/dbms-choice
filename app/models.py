"""DBMS Choice: approved PostgreSQL schema (16 tables)."""
import uuid
from datetime import datetime
from sqlalchemy import (Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer,
                        BigInteger, Numeric, String, Text, UniqueConstraint, func, text)
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.database import Base


def uid():
    return mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)


def fk(table, *, nullable=False, ondelete="RESTRICT"):
    return mapped_column(UUID(as_uuid=True), ForeignKey(f"{table}.id", ondelete=ondelete), nullable=nullable)


def created():
    return mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


def updated():
    return mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class User(Base):
    __tablename__ = "users"
    id = uid()
    email = mapped_column(String(255), unique=True, nullable=False)
    password_hash = mapped_column(Text, nullable=False)
    full_name = mapped_column(String(255), nullable=False)
    role = mapped_column(String(20), server_default="analyst", nullable=False)
    is_active = mapped_column(Boolean, server_default=text("true"), nullable=False)
    created_at = created()
    updated_at = updated()
    __table_args__ = (CheckConstraint("role IN ('admin','analyst')", name="ck_users_role"),)


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id = uid()
    user_id = fk("users", nullable=True, ondelete="SET NULL")
    action = mapped_column(String(50), nullable=False)
    entity_type = mapped_column(String(50), nullable=False)
    entity_id = mapped_column(UUID(as_uuid=True), nullable=True)
    old_values = mapped_column(JSONB, nullable=True)
    new_values = mapped_column(JSONB, nullable=True)
    created_at = created()
    __table_args__ = (Index("ix_audit_logs_user_created", "user_id", "created_at"),)


class DBMS(Base):
    __tablename__ = "dbms"
    id = uid()
    name = mapped_column(String(100), unique=True, nullable=False)
    category = mapped_column(String(50), nullable=False)
    description = mapped_column(Text, nullable=False)
    license_type = mapped_column(String(100), nullable=False)
    official_url = mapped_column(Text, nullable=True)
    is_active = mapped_column(Boolean, server_default=text("true"), nullable=False)
    created_at = created()
    updated_at = updated()


class Criterion(Base):
    __tablename__ = "criteria"
    id = uid()
    code = mapped_column(String(100), unique=True, nullable=False)
    name = mapped_column(String(150), nullable=False)
    category = mapped_column(String(50), nullable=False)
    description = mapped_column(Text, nullable=False)
    value_type = mapped_column(String(20), nullable=False)
    unit = mapped_column(String(30), nullable=True)
    direction = mapped_column(String(10), nullable=False)
    is_active = mapped_column(Boolean, server_default=text("true"), nullable=False)
    __table_args__ = (
        CheckConstraint("value_type IN ('numeric','text','boolean')", name="ck_criteria_value_type"),
        CheckConstraint("direction IN ('MAX','MIN','TARGET')", name="ck_criteria_direction"),
    )


class DBMSCriterion(Base):
    __tablename__ = "dbms_criteria"
    id = uid()
    dbms_id = fk("dbms", ondelete="CASCADE")
    criterion_id = fk("criteria")
    value_numeric = mapped_column(Numeric, nullable=True)
    value_text = mapped_column(Text, nullable=True)
    value_bool = mapped_column(Boolean, nullable=True)
    source_url = mapped_column(Text, nullable=True)
    measured_at = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at = updated()
    __table_args__ = (
        UniqueConstraint("dbms_id", "criterion_id", name="uq_dbms_criteria_pair"),
        CheckConstraint("(CASE WHEN value_numeric IS NOT NULL THEN 1 ELSE 0 END + CASE WHEN value_text IS NOT NULL THEN 1 ELSE 0 END + CASE WHEN value_bool IS NOT NULL THEN 1 ELSE 0 END) = 1", name="ck_dbms_criteria_one_value"),
    )


class SystemProfile(Base):
    __tablename__ = "system_profiles"
    id = uid()
    user_id = fk("users", nullable=True, ondelete="SET NULL")  # NULL for built-in templates
    name = mapped_column(String(150), nullable=False)
    description = mapped_column(Text, nullable=True)
    scenario_type = mapped_column(String(50), nullable=False)
    is_template = mapped_column(Boolean, server_default=text("false"), nullable=False)
    created_at = created()
    updated_at = updated()
    __table_args__ = (Index("ix_system_profiles_user", "user_id"),)


class ProfileRequirement(Base):
    __tablename__ = "profile_requirements"
    id = uid()
    profile_id = fk("system_profiles", ondelete="CASCADE")
    criterion_id = fk("criteria")
    target_numeric = mapped_column(Numeric, nullable=True)
    target_text = mapped_column(Text, nullable=True)
    target_bool = mapped_column(Boolean, nullable=True)
    weight = mapped_column(Numeric(6, 5), nullable=False)
    is_mandatory = mapped_column(Boolean, server_default=text("false"), nullable=False)
    __table_args__ = (
        UniqueConstraint("profile_id", "criterion_id", name="uq_profile_requirements_pair"),
        CheckConstraint("weight >= 0 AND weight <= 1", name="ck_profile_requirements_weight"),
        CheckConstraint("(CASE WHEN target_numeric IS NOT NULL THEN 1 ELSE 0 END + CASE WHEN target_text IS NOT NULL THEN 1 ELSE 0 END + CASE WHEN target_bool IS NOT NULL THEN 1 ELSE 0 END) = 1", name="ck_profile_requirements_one_value"),
    )


class Evaluation(Base):
    __tablename__ = "evaluations"
    id = uid()
    profile_id = fk("system_profiles")
    user_id = fk("users", nullable=True, ondelete="SET NULL")
    algorithm_version = mapped_column(String(30), nullable=False)
    requirements_snapshot = mapped_column(JSONB, nullable=False)
    status = mapped_column(String(20), nullable=False)
    created_at = created()
    completed_at = mapped_column(DateTime(timezone=True), nullable=True)
    __table_args__ = (Index("ix_evaluations_profile_created", "profile_id", "created_at"),
                      CheckConstraint("status IN ('pending','running','completed','failed')", name="ck_evaluations_status"))


class EvaluationResult(Base):
    __tablename__ = "evaluation_results"
    id = uid()
    evaluation_id = fk("evaluations", ondelete="CASCADE")
    dbms_id = fk("dbms")
    rank = mapped_column(Integer, nullable=True)
    total_score = mapped_column(Numeric(8, 5), nullable=True)
    is_eligible = mapped_column(Boolean, nullable=False)
    explanation = mapped_column(Text, nullable=False)
    score_details = mapped_column(JSONB, nullable=False)
    __table_args__ = (UniqueConstraint("evaluation_id", "dbms_id", name="uq_evaluation_results_pair"),
                      CheckConstraint("rank IS NULL OR rank > 0", name="ck_evaluation_results_rank"))


class DataSource(Base):
    __tablename__ = "data_sources"
    id = uid()
    profile_id = fk("system_profiles", ondelete="CASCADE")
    user_id = fk("users", nullable=True, ondelete="SET NULL")
    name = mapped_column(String(150), nullable=False)
    source_type = mapped_column(String(50), nullable=False)
    connection_config = mapped_column(JSONB, nullable=False)
    is_active = mapped_column(Boolean, server_default=text("true"), nullable=False)
    created_at = created()
    last_scanned_at = mapped_column(DateTime(timezone=True), nullable=True)
    __table_args__ = (Index("ix_data_sources_profile", "profile_id"),)


class DataAsset(Base):
    __tablename__ = "data_assets"
    id = uid()
    source_id = fk("data_sources", ondelete="CASCADE")
    path_or_name = mapped_column(Text, nullable=False)
    asset_type = mapped_column(String(30), nullable=False)
    size_bytes = mapped_column(BigInteger, nullable=False)
    content_hash = mapped_column(String(128), nullable=True)
    owner_name = mapped_column(Text, nullable=True)
    created_at_source = mapped_column(DateTime(timezone=True), nullable=True)
    modified_at_source = mapped_column(DateTime(timezone=True), nullable=True)
    accessed_at_source = mapped_column(DateTime(timezone=True), nullable=True)
    discovered_at = created()
    status = mapped_column(String(30), server_default="ACTIVE", nullable=False)
    __table_args__ = (UniqueConstraint("source_id", "path_or_name", name="uq_data_assets_source_path"),
                      CheckConstraint("size_bytes >= 0", name="ck_data_assets_size"))


class DataScan(Base):
    __tablename__ = "data_scans"
    id = uid()
    source_id = fk("data_sources", ondelete="CASCADE")
    initiated_by = fk("users", nullable=True, ondelete="SET NULL")
    scan_type = mapped_column(String(20), nullable=False)
    status = mapped_column(String(20), nullable=False)
    assets_found = mapped_column(Integer, server_default="0", nullable=False)
    total_size_bytes = mapped_column(BigInteger, server_default="0", nullable=False)
    scan_details = mapped_column(JSONB, nullable=False)
    started_at = created()
    completed_at = mapped_column(DateTime(timezone=True), nullable=True)
    __table_args__ = (Index("ix_data_scans_source_started", "source_id", "started_at"),
                      CheckConstraint("assets_found >= 0 AND total_size_bytes >= 0", name="ck_data_scans_counts"))


class EcologyAssessment(Base):
    __tablename__ = "ecology_assessments"
    id = uid()
    scan_id = fk("data_scans", ondelete="CASCADE")
    total_size_bytes = mapped_column(BigInteger, nullable=False)
    duplicate_size_bytes = mapped_column(BigInteger, nullable=False)
    stale_size_bytes = mapped_column(BigInteger, nullable=False)
    quality_score = mapped_column(Numeric(6, 5), nullable=True)
    ecology_score = mapped_column(Numeric(6, 5), nullable=True)
    estimated_cost = mapped_column(Numeric(12, 4), nullable=True)
    estimated_energy_kwh = mapped_column(Numeric(12, 4), nullable=True)
    calculation_details = mapped_column(JSONB, nullable=False)
    created_at = created()
    __table_args__ = (CheckConstraint("total_size_bytes >= 0 AND duplicate_size_bytes >= 0 AND stale_size_bytes >= 0 AND duplicate_size_bytes <= total_size_bytes AND stale_size_bytes <= total_size_bytes", name="ck_ecology_assessments_sizes"),
                      CheckConstraint("(quality_score IS NULL OR quality_score BETWEEN 0 AND 1) AND (ecology_score IS NULL OR ecology_score BETWEEN 0 AND 1)", name="ck_ecology_assessments_scores"))


class EcologyRecommendation(Base):
    __tablename__ = "ecology_recommendations"
    id = uid()
    assessment_id = fk("ecology_assessments", ondelete="CASCADE")
    asset_id = fk("data_assets", nullable=True, ondelete="SET NULL")
    recommendation_type = mapped_column(String(50), nullable=False)
    description = mapped_column(Text, nullable=False)
    estimated_savings_bytes = mapped_column(BigInteger, nullable=True)
    status = mapped_column(String(20), server_default="PROPOSED", nullable=False)
    created_at = created()
    resolved_at = mapped_column(DateTime(timezone=True), nullable=True)
    __table_args__ = (CheckConstraint("estimated_savings_bytes IS NULL OR estimated_savings_bytes >= 0", name="ck_ecology_recommendations_savings"),)


class RetentionPolicy(Base):
    __tablename__ = "retention_policies"
    id = uid()
    source_id = fk("data_sources", ondelete="CASCADE")
    name = mapped_column(String(150), nullable=False)
    asset_type = mapped_column(String(30), nullable=True)
    retention_days = mapped_column(Integer, nullable=False)
    action = mapped_column(String(20), nullable=False)
    requires_confirmation = mapped_column(Boolean, server_default=text("true"), nullable=False)
    is_active = mapped_column(Boolean, server_default=text("true"), nullable=False)
    created_at = created()
    __table_args__ = (CheckConstraint("retention_days > 0", name="ck_retention_policies_days"),
                      CheckConstraint("action IN ('ARCHIVE','DELETE')", name="ck_retention_policies_action"))


class BackupRecord(Base):
    __tablename__ = "backup_records"
    id = uid()
    backup_type = mapped_column(String(20), nullable=False)
    parent_backup_id = fk("backup_records", nullable=True, ondelete="RESTRICT")
    storage_path = mapped_column(Text, nullable=False)
    checksum = mapped_column(String(128), nullable=False)
    size_bytes = mapped_column(BigInteger, nullable=False)
    status = mapped_column(String(20), nullable=False)
    created_at = created()
    verified_at = mapped_column(DateTime(timezone=True), nullable=True)
    restored_at = mapped_column(DateTime(timezone=True), nullable=True)
    pending_action = mapped_column(String(20), nullable=True)
    requested_by = fk("users", nullable=True, ondelete="SET NULL")
    details = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    __table_args__ = (CheckConstraint("size_bytes >= 0", name="ck_backup_records_size"),
                      CheckConstraint("backup_type IN ('FULL','INCREMENTAL')", name="ck_backup_records_type"),
                      CheckConstraint("backup_type = 'INCREMENTAL' OR parent_backup_id IS NULL", name="ck_backup_records_parent"),
                      CheckConstraint("parent_backup_id IS NULL OR parent_backup_id <> id", name="ck_backup_records_no_self_parent"))


class CatalogCacheRevision(Base):
    """Single database-backed revision; changes invalidate reference caches."""
    __tablename__ = "catalog_cache_revision"
    id = mapped_column(Integer, primary_key=True)
    version = mapped_column(UUID(as_uuid=True), nullable=False, server_default=text("gen_random_uuid()"))
    __table_args__ = (CheckConstraint("id = 1", name="ck_catalog_cache_revision_singleton"),)
