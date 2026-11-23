"""Authenticated orchestration of LLM requirements and deterministic DBMS ranking."""
from __future__ import annotations
from copy import deepcopy
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from app.auth import get_db, get_current_user
from app.requirement_drafts import new_draft, set_answer, confirm_answer
from app.requirement_drafts_store import RequirementDraftRecord, load_draft, save_draft
from app.requirements_ai import analyze_draft, catalog_from_db
from app.requirements_ranking import Decision, RankingNotReady, evaluate_from_db
from app.ranking_explanation import explain_ranking
from app.llm_client import LLMClient, LLMError

router = APIRouter(prefix='/requirements-workflow', tags=['Requirements workflow'])

class CreateBody(BaseModel):
    description: str = Field(min_length=1, max_length=8000)

class RevisionBody(BaseModel):
    expected_revision: int = Field(ge=0)

class AnswerBody(RevisionBody):
    code: str = Field(min_length=1, max_length=100)
    value: str | bool | int | float

class PolicyItem(BaseModel):
    weight: float = Field(gt=0, le=1000)
    mandatory: bool

class PolicyBody(RevisionBody):
    decisions: dict[str, PolicyItem]

class RunBody(RevisionBody):
    with_llm: bool = True


def _uuid(value: str) -> UUID:
    try: return UUID(value)
    except ValueError: raise HTTPException(422, 'Invalid draft ID') from None


def _load(db, user, draft_id: str) -> dict:
    try: return load_draft(db, user_id=user.id, record_id=_uuid(draft_id))
    except LookupError: raise HTTPException(404, 'Draft not found') from None


def _update(db, user, draft_id: str, original: dict, updated: dict, revision: int) -> dict:
    if original['revision'] != revision:
        raise HTTPException(409, 'Draft revision conflict')
    if updated['revision'] <= revision:
        updated = deepcopy(updated)
        updated['revision'] = revision + 1
    try:
        save_draft(db, user_id=user.id, record_id=_uuid(draft_id), draft=updated, expected_revision=revision)
        db.commit()
    except ValueError:
        db.rollback()
        raise HTTPException(409, 'Draft revision conflict') from None
    return updated


def _invalidate(draft: dict) -> dict:
    result = deepcopy(draft)
    result.pop('last_report', None)
    return result

@router.post('/drafts', status_code=201)
def create(body: CreateBody, db: Session = Depends(get_db), user=Depends(get_current_user)):
    draft = new_draft(description=body.description)
    record = save_draft(db, user_id=user.id, draft=draft)
    db.commit()
    return {'id': str(record.id), 'draft': draft}

@router.get('/drafts/{draft_id}')
def get(draft_id: str, db: Session = Depends(get_db), user=Depends(get_current_user)):
    return _load(db, user, draft_id)

@router.post('/drafts/{draft_id}/analyze')
def analyze(draft_id: str, body: RevisionBody, db: Session = Depends(get_db), user=Depends(get_current_user)):
    draft = _load(db, user, draft_id)
    if draft['revision'] != body.expected_revision: raise HTTPException(409, 'Draft revision conflict')
    try:
        updated, report = analyze_draft(draft, catalog_from_db(db), LLMClient())
    except (LLMError, ValueError) as exc:
        raise HTTPException(503, f'LLM analysis unavailable: {exc}') from exc
    updated = _update(db, user, draft_id, draft, _invalidate(updated), body.expected_revision)
    return {'draft': updated, 'analysis': report}

@router.post('/drafts/{draft_id}/answers')
def answer(draft_id: str, body: AnswerBody, db: Session = Depends(get_db), user=Depends(get_current_user)):
    draft = _load(db, user, draft_id)
    if draft['revision'] != body.expected_revision: raise HTTPException(409, 'Draft revision conflict')
    catalog = catalog_from_db(db)
    if body.code not in catalog: raise HTTPException(422, 'Unknown or inactive criterion')
    try:
        if draft['answers'].get(body.code, {}).get('status') == 'inferred':
            updated = confirm_answer(draft, body.code, value=body.value)
        else:
            updated = set_answer(draft, body.code, status='confirmed', value=body.value,
                                 source='user', allowed_codes=set(catalog))
        # Type checking is performed by the same adapter as the deterministic ranking.
        from app.requirements_ranking import _confirmed
        _confirmed(updated, catalog)
    except (ValueError, RankingNotReady) as exc:
        raise HTTPException(422, str(exc)) from exc
    return _update(db, user, draft_id, draft, _invalidate(updated), body.expected_revision)

@router.put('/drafts/{draft_id}/policy')
def policy(draft_id: str, body: PolicyBody, db: Session = Depends(get_db), user=Depends(get_current_user)):
    draft = _load(db, user, draft_id)
    if draft['revision'] != body.expected_revision: raise HTTPException(409, 'Draft revision conflict')
    from app.requirements_ranking import prepare_requirements
    catalog = catalog_from_db(db)
    decisions = {code: Decision(weight=item.weight, mandatory=item.mandatory) for code,item in body.decisions.items()}
    try: prepare_requirements(draft, catalog, decisions)
    except RankingNotReady as exc: raise HTTPException(422, str(exc)) from exc
    updated = _invalidate(draft)
    updated['decision_policy'] = {code: item.model_dump() for code,item in body.decisions.items()}
    return _update(db, user, draft_id, draft, updated, body.expected_revision)

@router.post('/drafts/{draft_id}/run')
def run(draft_id: str, body: RunBody, db: Session = Depends(get_db), user=Depends(get_current_user)):
    draft = _load(db, user, draft_id)
    if draft['revision'] != body.expected_revision: raise HTTPException(409, 'Draft revision conflict')
    if not draft.get('decision_policy'): raise HTTPException(422, 'Decision policy not configured')
    decisions = {code: Decision(**item) for code,item in draft['decision_policy'].items()}
    try: ranking = evaluate_from_db(db, draft, decisions)
    except RankingNotReady as exc: raise HTTPException(422, str(exc)) from exc
    # An LLM failure never destroys the deterministic result.
    try:
        report = explain_ranking(ranking, draft['description'], LLMClient() if body.with_llm else None, fallback=True)
    except LLMError:
        report = explain_ranking(ranking, draft['description'])
        report['commentary_status'] = 'unavailable'
    updated = deepcopy(draft)
    updated['last_report'] = report
    updated = _update(db, user, draft_id, draft, updated, body.expected_revision)
    return {'report': report, 'revision': updated['revision']}
