"""Authenticated orchestration of LLM requirements and deterministic DBMS ranking."""
from __future__ import annotations
from copy import deepcopy
from datetime import datetime, timezone
from typing import Literal
import math
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from app.auth import get_db, get_current_user
from app.requirement_drafts import new_draft, set_answer, confirm_answer, set_context
from app.requirement_drafts_store import RequirementDraftRecord, WorkflowEvaluation, append_evaluation, load_draft, save_draft
from app.requirements_ai import analyze_draft, catalog_from_db, CONTEXT_BY_CODE, _valid_value
from app.requirements_ranking import (Decision, RankingNotReady, evaluate_from_db,
                                      catalog_and_candidates_from_db, evaluate_confirmed_draft, _confirmed)
from app.models import SystemProfile, ProfileRequirement, Criterion
from app.ranking_explanation import explain_ranking
from app.llm_client import LLMClient, LLMError

router = APIRouter(prefix='/requirements-workflow', tags=['Requirements workflow'])

class CreateBody(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra='forbid')
    description: str | None = Field(default=None, min_length=1, max_length=8000)
    name: str | None = Field(default=None, min_length=1, max_length=150)
    template_id: UUID | None = None

    @model_validator(mode='after')
    def require_source(self):
        if self.description is None and self.template_id is None:
            raise ValueError('Description or template_id is required')
        return self

class RevisionBody(BaseModel):
    expected_revision: int = Field(ge=0)

class AnswerBody(RevisionBody):
    code: str = Field(min_length=1, max_length=100)
    value: str | bool | int | float | None = None
    status: Literal['confirmed', 'unknown', 'not_applicable'] = 'confirmed'

    @model_validator(mode='after')
    def check_value(self):
        if (self.status == 'confirmed') != (self.value is not None):
            raise ValueError('Confirmed answer requires a value; other statuses require null')
        return self

class DraftPatch(RevisionBody):
    model_config = ConfigDict(str_strip_whitespace=True, extra='forbid')
    name: str | None = Field(default=None, min_length=1, max_length=150)
    description: str | None = Field(default=None, min_length=1, max_length=8000)

    @model_validator(mode='after')
    def check_fields(self):
        if not self.model_fields_set.intersection({'name', 'description'}) or any(
                getattr(self, field) is None for field in self.model_fields_set & {'name', 'description'}):
            raise ValueError('Provide a non-null name or description')
        return self

class ContextBody(RevisionBody):
    code: str = Field(min_length=1, max_length=100)
    value: str | bool | int | float | None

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


def _update(db, user, draft_id: str, original: dict, updated: dict, revision: int, *, ranking: dict | None = None) -> dict:
    if original['revision'] != revision:
        raise HTTPException(409, 'Draft revision conflict')
    if updated['revision'] <= revision:
        updated = deepcopy(updated)
        updated['revision'] = revision + 1
    try:
        save_draft(db, user_id=user.id, record_id=_uuid(draft_id), draft=updated, expected_revision=revision)
        if ranking is not None:
            append_evaluation(db, draft_id=_uuid(draft_id), draft=updated, ranking=ranking)
        db.commit()
    except LookupError:
        db.rollback()
        raise HTTPException(404, 'Draft not found') from None
    except ValueError:
        db.rollback()
        raise HTTPException(409, 'Draft revision conflict') from None
    return updated


def _invalidate(draft: dict) -> dict:
    result = deepcopy(draft)
    result.pop('last_report', None)
    return result

def _name(draft: dict) -> str:
    return draft.get('name') or draft['description'][:150] or 'Новый подбор'


def _check_revision(draft: dict, revision: int):
    if draft['revision'] != revision:
        raise HTTPException(409, 'Draft revision conflict')


def _template_suggestions(db, template_id: UUID) -> list[dict]:
    rows = db.execute(select(ProfileRequirement, Criterion).join(
        Criterion, Criterion.id == ProfileRequirement.criterion_id).where(
        ProfileRequirement.profile_id == template_id, Criterion.is_active.is_(True)
    ).order_by(Criterion.code)).all()
    suggestions = []
    for req, criterion in rows:
        value = {'boolean': req.target_bool, 'text': req.target_text,
                 'numeric': req.target_numeric}[criterion.value_type]
        if criterion.value_type == 'numeric' and value is not None:
            value = float(value)
        if _valid_value(value, criterion.value_type) and (criterion.value_type != 'numeric' or value >= 0):
            suggestions.append({'code': criterion.code, 'value': value})
    return suggestions


@router.get('/catalog')
def workflow_catalog(db: Session = Depends(get_db), user=Depends(get_current_user)):
    return {'criteria': list(catalog_from_db(db).values()),
            'context_questions': list(CONTEXT_BY_CODE.values())}


@router.get('/templates')
def templates(db: Session = Depends(get_db), user=Depends(get_current_user)):
    rows = db.scalars(select(SystemProfile).where(SystemProfile.is_template.is_(True))
                      .order_by(SystemProfile.name, SystemProfile.id)).all()
    return [{'id': str(row.id), 'name': row.name, 'description': row.description,
             'scenario_type': row.scenario_type} for row in rows]


@router.get('/drafts')
def list_drafts(db: Session = Depends(get_db), user=Depends(get_current_user),
                limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0),
                status: Literal['draft', 'completed'] | None = None):
    stmt = select(RequirementDraftRecord).where(RequirementDraftRecord.user_id == user.id,
                                             RequirementDraftRecord.archived_at.is_(None))
    if status is not None:
        stmt = stmt.where(RequirementDraftRecord.state.has_key('last_report') if status == 'completed'
                          else ~RequirementDraftRecord.state.has_key('last_report'))
    rows = db.scalars(stmt.order_by(RequirementDraftRecord.updated_at.desc(), RequirementDraftRecord.id)
                      .offset(offset).limit(limit)).all()
    return [{'id': str(row.id), 'name': _name(row.state), 'description': row.state['description'],
             'template_id': row.state.get('template_id'), 'scenario_type': row.state.get('scenario_type'),
             'revision': row.revision, 'created_at': row.created_at, 'updated_at': row.updated_at,
             'status': 'completed' if row.state.get('last_report') else 'draft',
             'confirmed_count': sum(a['status'] == 'confirmed' for a in row.state['answers'].values())}
            for row in rows]


@router.post('/drafts', status_code=201)
def create(body: CreateBody, db: Session = Depends(get_db), user=Depends(get_current_user)):
    template = None
    if body.template_id is not None:
        template = db.scalar(select(SystemProfile).where(SystemProfile.id == body.template_id,
                                                        SystemProfile.is_template.is_(True)))
        if template is None:
            raise HTTPException(404, 'Template not found')
    description = body.description or (template.description or template.name if template else '')
    if not description.strip() or len(description) > 8000:
        raise HTTPException(422, 'Invalid description')
    draft = new_draft(description=description)
    draft['name'] = body.name or (template.name if template else _name(draft))
    if template is not None:
        # Snapshot template suggestions; no link to a mutable shared profile is necessary.
        draft['template_id'] = str(template.id)
        draft['scenario_type'] = template.scenario_type
        for item in _template_suggestions(db, template.id):
            draft = set_answer(draft, item['code'], status='inferred', value=item['value'], source='template')
    else:
        draft['scenario_type'] = 'custom'
    record = save_draft(db, user_id=user.id, draft=draft)
    db.commit()
    return {'id': str(record.id), 'draft': draft}


@router.get('/drafts/{draft_id}')
def get(draft_id: str, db: Session = Depends(get_db), user=Depends(get_current_user)):
    return _load(db, user, draft_id)

@router.patch('/drafts/{draft_id}')
def patch_draft(draft_id: str, body: DraftPatch, db: Session = Depends(get_db), user=Depends(get_current_user)):
    draft = _load(db, user, draft_id)
    _check_revision(draft, body.expected_revision)
    updated = deepcopy(draft)
    if body.name is not None:
        updated['name'] = body.name
    if body.description is not None and body.description != draft['description']:
        updated = _invalidate(updated)
        updated['description'] = body.description
        updated['answers'] = {code: value for code, value in updated['answers'].items()
                              if value['status'] != 'inferred'}
        for value in updated['answers'].values():
            value['evidence'] = ''
        updated['context'] = {code: value for code, value in updated['context'].items()
                              if value['source'] == 'user'}
        updated['questions'] = []
    return _update(db, user, draft_id, draft, updated, body.expected_revision)


@router.put('/drafts/{draft_id}/context')
def update_context(draft_id: str, body: ContextBody, db: Session = Depends(get_db), user=Depends(get_current_user)):
    draft = _load(db, user, draft_id)
    _check_revision(draft, body.expected_revision)
    if body.code not in CONTEXT_BY_CODE:
        raise HTTPException(422, 'Unknown context code')
    if (isinstance(body.value, float) and not math.isfinite(body.value)) or (
            isinstance(body.value, str) and not body.value.strip()):
        raise HTTPException(422, 'Invalid context value')
    try:
        updated = set_context(draft, body.code, body.value, source='user')
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return _update(db, user, draft_id, draft, _invalidate(updated), body.expected_revision)


@router.get('/drafts/{draft_id}/readiness')
def check_readiness(draft_id: str, db: Session = Depends(get_db), user=Depends(get_current_user)):
    draft = _load(db, user, draft_id)
    catalog, candidates = catalog_and_candidates_from_db(db)
    confirmed = {code for code, value in draft['answers'].items() if value['status'] == 'confirmed'}
    active_catalog = {code: spec for code, spec in catalog.items() if spec['is_active']}
    coverage = {}
    matrix = []
    for code in sorted(confirmed):
        known = [c.values.get(code) is not None for c in candidates]
        coverage[code] = {'known': sum(known), 'total': len(candidates),
                          'missing': len(candidates) - sum(known), 'complete': bool(candidates) and all(known)}
        matrix.append({'code': code, 'available': {str(c.identifier): v for c, v in zip(candidates, known)}})
    policy_data = draft.get('decision_policy', {})
    missing_policy = sorted(confirmed - set(policy_data))
    extra_policy = sorted(set(policy_data) - confirmed)
    blockers = []
    warnings = [f'Неполные характеристики СУБД по критерию {code}: {item["known"]}/{item["total"]}'
                for code, item in coverage.items() if 0 < item['known'] < item['total']]
    try:
        _confirmed(draft, active_catalog)
        decisions = {code: Decision(**item) for code, item in policy_data.items()}
        result = evaluate_confirmed_draft(draft, catalog, decisions, candidates)
        warnings = result['warnings']
    except RankingNotReady as exc:
        blockers.append(str(exc))
    return {'revision': draft['revision'], 'ready': not blockers, 'blockers': blockers,
            'warnings': warnings, 'confirmed_count': len(confirmed),
            'mandatory_count': sum(bool(policy_data.get(code, {}).get('mandatory')) for code in confirmed),
            'missing_policy': missing_policy, 'extra_policy': extra_policy,
            'coverage': coverage, 'matrix': matrix,
            'candidates': [{'id': str(c.identifier), 'name': c.name} for c in candidates]}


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
    if body.code not in catalog and (body.status == 'confirmed' or body.code not in draft['answers']):
        raise HTTPException(422, 'Unknown or inactive criterion')
    try:
        if body.status == 'confirmed' and not _valid_value(body.value, catalog[body.code]['value_type']):
            raise ValueError(f'Invalid value for {body.code}')
        if (body.status == 'confirmed' and draft['answers'].get(body.code, {}).get('status') == 'inferred'
                and draft['answers'][body.code]['value'] == body.value):
            updated = confirm_answer(draft, body.code, value=body.value)
        else:
            updated = set_answer(draft, body.code, status=body.status, value=body.value,
                                 source='user', allowed_codes=set(catalog) | set(draft['answers']))
        # Validate this change independently, so obsolete criteria can be cleared.
        if body.status == 'confirmed':
            _confirmed({'answers': {body.code: updated['answers'][body.code]}}, catalog)
        if body.status != 'confirmed' and 'decision_policy' in updated:
            updated['decision_policy'].pop(body.code, None)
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
        report = explain_ranking(ranking, draft['description'], LLMClient() if body.with_llm else None, fallback=True, context=draft.get('context', {}))
    except LLMError:
        report = explain_ranking(ranking, draft['description'])
        report['commentary_status'] = 'unavailable'
    updated = deepcopy(draft)
    updated['last_report'] = report
    updated = _update(db, user, draft_id, draft, updated, body.expected_revision, ranking=ranking)
    return {'report': report, 'revision': updated['revision']}


@router.delete('/drafts/{draft_id}')
def remove_draft(draft_id: str, expected_revision: int = Query(ge=0),
                 db: Session = Depends(get_db), user=Depends(get_current_user)):
    # Same row lock as save_draft: concurrent edits/calculations cannot race deletion.
    record = db.scalar(select(RequirementDraftRecord).where(
        RequirementDraftRecord.id == _uuid(draft_id), RequirementDraftRecord.user_id == user.id,
        RequirementDraftRecord.archived_at.is_(None)).with_for_update().execution_options(populate_existing=True))
    if record is None:
        raise HTTPException(404, 'Draft not found')
    if record.revision != expected_revision:
        raise HTTPException(409, 'Draft revision conflict')
    has_history = db.scalar(select(WorkflowEvaluation.id).where(WorkflowEvaluation.draft_id == record.id).limit(1)) is not None
    if has_history or record.state.get('last_report'):
        record.archived_at = datetime.now(timezone.utc)
        record.revision += 1
        record.state = {**record.state, 'revision': record.revision}
        record.updated_at = record.archived_at
        mode = 'archived'
    else:
        db.delete(record)
        mode = 'deleted'
    db.commit()
    return {'mode': mode}


def _history_query(user):
    return select(WorkflowEvaluation, RequirementDraftRecord).join(
        RequirementDraftRecord, RequirementDraftRecord.id == WorkflowEvaluation.draft_id
    ).where(RequirementDraftRecord.user_id == user.id)


def _history_summary(record, draft):
    snapshot = record.snapshot
    state = snapshot['draft']
    facts = snapshot['report']['facts']
    eligible = [c for c in facts['candidates'] if c['eligible']]
    return {'id': str(record.id), 'draft_id': str(record.draft_id), 'revision': record.revision,
            'created_at': record.created_at, 'name': _name(state), 'scenario_type': state.get('scenario_type'),
            'archived': draft.archived_at is not None, 'recovered': snapshot['recovered'],
            'status': facts['status'], 'eligible_count': len(eligible),
            'candidate_count': len(facts['candidates']), 'commentary_status': snapshot['report']['commentary_status']}


@router.get('/history')
def list_history(db: Session = Depends(get_db), user=Depends(get_current_user),
                 limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0),
                 draft_id: UUID | None = None):
    stmt = _history_query(user)
    if draft_id is not None:
        stmt = stmt.where(WorkflowEvaluation.draft_id == draft_id)
    rows = db.execute(stmt.order_by(WorkflowEvaluation.created_at.desc(), WorkflowEvaluation.id.desc())
                      .offset(offset).limit(limit)).all()
    return [_history_summary(record, draft) for record, draft in rows]


@router.get('/history/{evaluation_id}')
def get_history(evaluation_id: UUID, db: Session = Depends(get_db), user=Depends(get_current_user)):
    row = db.execute(_history_query(user).where(WorkflowEvaluation.id == evaluation_id)).first()
    if row is None:
        raise HTTPException(404, 'Evaluation not found')
    record, draft = row
    return {**_history_summary(record, draft), 'snapshot': record.snapshot}


@router.get('/summary')
def selection_summary(db: Session = Depends(get_db), user=Depends(get_current_user)):
    active = RequirementDraftRecord.archived_at.is_(None)
    owner = RequirementDraftRecord.user_id == user.id
    report = RequirementDraftRecord.state.has_key('last_report')
    counts = db.execute(select(func.count().filter(active & ~report), func.count().filter(active & report))
                        .select_from(RequirementDraftRecord).where(owner)).one()
    history_count = db.scalar(select(func.count()).select_from(WorkflowEvaluation).join(
        RequirementDraftRecord, RequirementDraftRecord.id == WorkflowEvaluation.draft_id).where(owner))
    return {'drafts': counts[0], 'completed': counts[1], 'reports': history_count}
