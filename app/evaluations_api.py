"""Authenticated ranking API and immutable historical evaluation snapshots."""
from datetime import datetime, timezone
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import get_db, get_current_user
from app.models import Evaluation, EvaluationResult, User, SystemProfile, ProfileRequirement, Criterion, DBMS, DBMSCriterion
from app.profiles import accessible_profile
from app.ranking_adapter import rank_profile
from app.explanations import explain_ranking

router = APIRouter(prefix='/evaluations', tags=['Evaluations'])
DB = Annotated[Session, Depends(get_db)]
Actor = Annotated[User, Depends(get_current_user)]
ALGORITHM_VERSION = 'weighted-v1'


class EvaluationRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    profile_id: UUID


def _snapshot(db: Session, profile_id: UUID, ranking) -> dict:
    """Capture both requirements and candidate characteristics for reproducibility."""
    rows = db.execute(select(ProfileRequirement, Criterion).join(Criterion, ProfileRequirement.criterion_id == Criterion.id).where(ProfileRequirement.profile_id == profile_id).order_by(Criterion.code)).all()
    requirements = [{
        'code': c.code, 'criterion_id': str(c.id), 'type': c.value_type, 'direction': c.direction,
        'target': str(getattr(r, 'target_numeric' if c.value_type == 'numeric' else 'target_bool' if c.value_type == 'boolean' else 'target_text')),
        'weight': str(r.weight), 'mandatory': r.is_mandatory
    } for r, c in rows]
    return {'method': ALGORITHM_VERSION, 'requirements': requirements,
            'candidates': [{'dbms_id': item.identifier, 'name': item.name, 'criteria': item.details} for item in ranking],
            'note': 'Snapshot stores criteria and observed values; no live recomputation is needed to display saved results.'}


def _visible(db: Session, evaluation_id: UUID, user: User) -> Evaluation:
    evaluation = db.get(Evaluation, evaluation_id)
    if evaluation is None:
        raise HTTPException(404, 'Evaluation not found')
    accessible_profile(db, evaluation.profile_id, user)
    if user.role != 'admin' and evaluation.user_id != user.id:
        raise HTTPException(404, 'Evaluation not found')
    return evaluation


def _detail(db: Session, evaluation: Evaluation) -> dict:
    records = db.scalars(select(EvaluationResult).where(EvaluationResult.evaluation_id == evaluation.id)
                         .order_by(EvaluationResult.is_eligible.desc(), EvaluationResult.rank.asc().nulls_last(), EvaluationResult.id)).all()
    return {'id': str(evaluation.id), 'profile_id': str(evaluation.profile_id),
            'user_id': str(evaluation.user_id) if evaluation.user_id else None,
            'status': evaluation.status, 'algorithm_version': evaluation.algorithm_version,
            'created_at': evaluation.created_at, 'completed_at': evaluation.completed_at,
            'snapshot': evaluation.requirements_snapshot,
            'results': [{'dbms_id': str(r.dbms_id), 'rank': r.rank, 'score': float(r.total_score) if r.total_score is not None else None,
                         'eligible': r.is_eligible, 'summary': r.explanation, 'details': r.score_details} for r in records]}


@router.post('', status_code=201)
def create_evaluation(data: EvaluationRequest, db: DB, user: Actor):
    accessible_profile(db, data.profile_id, user)
    try:
        ranking = rank_profile(db, data.profile_id)
        report = explain_ranking(ranking)
        snapshot = _snapshot(db, data.profile_id, ranking)
    except ValueError as exc:
        raise HTTPException(422, detail=str(exc)) from exc
    evaluation = Evaluation(profile_id=data.profile_id, user_id=user.id, algorithm_version=ALGORITHM_VERSION,
                            requirements_snapshot=snapshot, status='completed', completed_at=datetime.now(timezone.utc))
    db.add(evaluation)
    db.flush()
    for ranked, explained in zip(ranking, report['results']):
        db.add(EvaluationResult(evaluation_id=evaluation.id, dbms_id=UUID(ranked.identifier), rank=ranked.rank,
                                total_score=ranked.score, is_eligible=ranked.eligible,
                                explanation=explained['summary'], score_details=explained))
    db.commit()
    db.refresh(evaluation)
    return {'overview': report['overview'], 'leaders': report['leaders'], **_detail(db, evaluation)}


@router.get('')
def list_evaluations(db: DB, user: Actor, profile_id: UUID | None = None,
                     limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0)):
    stmt = select(Evaluation)
    if profile_id is not None:
        accessible_profile(db, profile_id, user)
        stmt = stmt.where(Evaluation.profile_id == profile_id)
    if user.role != 'admin':
        stmt = stmt.where(Evaluation.user_id == user.id)
    records = db.scalars(stmt.order_by(Evaluation.created_at.desc(), Evaluation.id.desc()).limit(limit).offset(offset)).all()
    return [{'id': str(e.id), 'profile_id': str(e.profile_id), 'status': e.status,
             'created_at': e.created_at, 'completed_at': e.completed_at,
             'algorithm_version': e.algorithm_version} for e in records]


@router.get('/{evaluation_id}')
def get_evaluation(evaluation_id: UUID, db: DB, user: Actor):
    return _detail(db, _visible(db, evaluation_id, user))
