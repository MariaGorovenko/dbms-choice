"""PostgreSQL persistence for draft questionnaires (not final ProfileRequirement rows)."""
from __future__ import annotations
from copy import deepcopy
from datetime import datetime, timezone
from uuid import UUID, uuid4
from sqlalchemy import DateTime, ForeignKey, Integer, String, UniqueConstraint, select
from sqlalchemy.dialects.postgresql import JSONB, UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, Session
from app.database import Base

class RequirementDraftRecord(Base):
    __tablename__ = 'requirement_drafts'
    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), ForeignKey('users.id', ondelete='CASCADE'), nullable=False, index=True)
    profile_id: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True), ForeignKey('system_profiles.id', ondelete='SET NULL'), nullable=True)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    state: Mapped[dict] = mapped_column(JSONB, nullable=False)
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))


def save_draft(db: Session, *, user_id: UUID, draft: dict, record_id: UUID | None = None,
               expected_revision: int | None = None) -> RequirementDraftRecord:
    """Commit is caller's responsibility. Optimistic revision check for updates."""
    if record_id is None:
        record = RequirementDraftRecord(user_id=user_id, profile_id=UUID(draft['profile_id']) if draft.get('profile_id') else None,
                                        state=draft, revision=draft['revision'])
        db.add(record)
    else:
        record = db.scalar(select(RequirementDraftRecord).where(
            RequirementDraftRecord.id == record_id, RequirementDraftRecord.user_id == user_id, RequirementDraftRecord.archived_at.is_(None)).with_for_update().execution_options(populate_existing=True))
        if record is None:
            raise LookupError('draft not found for user')
        if expected_revision is None or record.revision != expected_revision:
            raise ValueError('draft revision conflict')
        if draft['revision'] <= expected_revision:
            raise ValueError('new draft revision must increase')
        record.state = draft
        record.revision = draft['revision']
        record.profile_id = UUID(draft['profile_id']) if draft.get('profile_id') else None
        record.updated_at = datetime.now(timezone.utc)
    db.flush()
    return record


def load_draft(db: Session, *, user_id: UUID, record_id: UUID) -> dict:
    record = db.scalar(select(RequirementDraftRecord).where(
        RequirementDraftRecord.id == record_id, RequirementDraftRecord.user_id == user_id, RequirementDraftRecord.archived_at.is_(None)))
    if record is None:
        raise LookupError('draft not found for user')
    return record.state


class WorkflowEvaluation(Base):
    """Append-only calculation snapshot, separate from legacy profile evaluations."""
    __tablename__ = 'workflow_evaluations'
    __table_args__ = (UniqueConstraint('draft_id', 'revision', name='uq_workflow_evaluation_revision'),)
    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    draft_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), ForeignKey('requirement_drafts.id', ondelete='CASCADE'), nullable=False, index=True)
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    snapshot: Mapped[dict] = mapped_column(JSONB, nullable=False)


def append_evaluation(db: Session, *, draft_id: UUID, draft: dict, ranking: dict) -> WorkflowEvaluation:
    snapshot = {'draft': {k: v for k, v in draft.items() if k != 'last_report'},
                'report': draft['last_report'], 'catalog': ranking.get('catalog_snapshot', []),
                'sources': ranking.get('source_snapshot', []), 'recovered': False,
                'algorithm_version': 'workflow-v1'}
    record = WorkflowEvaluation(draft_id=draft_id, revision=draft['revision'], snapshot=deepcopy(snapshot))
    db.add(record)
    db.flush()
    return record
