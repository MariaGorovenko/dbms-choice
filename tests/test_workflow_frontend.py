"""API contracts for the five-step frontend wizard (no real LLM calls)."""
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import UUID

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import requirements_workflow as wf
from app.requirement_drafts import new_draft, set_answer, set_context
from app.ranking import Candidate
from app.requirements_ranking import Decision, evaluate_confirmed_draft

OWNER = UUID(int=1)
DRAFT_ID = str(UUID(int=2))
TEMPLATE_ID = UUID(int=3)
CAT = {'sql': {'code': 'sql', 'name': 'SQL', 'value_type': 'boolean',
               'direction': 'MAX', 'is_active': True},
       'cost': {'code': 'cost', 'name': 'Cost', 'value_type': 'numeric',
                'direction': 'MIN', 'is_active': True}}
CANDIDATES = [Candidate('A', {'sql': True}, 'a'), Candidate('B', {'sql': False}, 'b')]
PREFIX = '/requirements-workflow'
DRAFT = f'{PREFIX}/drafts/{DRAFT_ID}'


@pytest.fixture
def api(monkeypatch):
    state = {'draft': new_draft(description='test')}
    db = Mock()
    app = FastAPI()
    app.include_router(wf.router)
    app.dependency_overrides[wf.get_db] = lambda: db
    app.dependency_overrides[wf.get_current_user] = lambda: SimpleNamespace(id=OWNER)

    def load(db, *, user_id, record_id):
        if user_id != OWNER or str(record_id) != DRAFT_ID:
            raise LookupError()
        return state['draft']

    def save(db, *, user_id, draft, record_id=None, expected_revision=None):
        assert user_id == OWNER
        if record_id is not None and state['draft']['revision'] != expected_revision:
            raise ValueError('conflict')
        state['draft'] = draft
        return SimpleNamespace(id=UUID(DRAFT_ID))

    monkeypatch.setattr(wf, 'load_draft', load)
    monkeypatch.setattr(wf, 'save_draft', save)
    monkeypatch.setattr(wf, 'catalog_from_db', lambda db: CAT)
    monkeypatch.setattr(wf, 'catalog_and_candidates_from_db', lambda db: (CAT, CANDIDATES))
    monkeypatch.setattr(wf, 'evaluate_from_db', lambda db, draft, decisions:
                        evaluate_confirmed_draft(draft, CAT, decisions, CANDIDATES))
    return TestClient(app), state, db, app


def confirm(client, state, code='sql', value=True):
    return client.post(DRAFT + '/answers', json={'expected_revision': state['draft']['revision'],
                                               'code': code, 'value': value})


def set_policy(client, state, decisions):
    return client.put(DRAFT + '/policy', json={'expected_revision': state['draft']['revision'],
                                             'decisions': decisions})


def test_catalog_and_templates(api):
    client, _, db, _ = api
    db.scalars.return_value.all.return_value = [SimpleNamespace(id=TEMPLATE_ID, name='Shop',
                                                               description='Orders', scenario_type='shop')]
    assert len(client.get(PREFIX + '/catalog').json()['criteria']) == 2
    assert client.get(PREFIX + '/templates').json()[0]['id'] == str(TEMPLATE_ID)


def test_create_custom_and_legacy_request(api):
    client, _, _, _ = api
    response = client.post(PREFIX + '/drafts', json={'description': 'Shop'})
    assert response.status_code == 201
    assert response.json()['id'] == DRAFT_ID
    assert response.json()['draft']['scenario_type'] == 'custom'
    assert client.post(PREFIX + '/drafts', json={}).status_code == 422


def test_template_is_only_suggestion(api):
    client, _, db, _ = api
    db.scalar.return_value = SimpleNamespace(id=TEMPLATE_ID, name='Shop', description='Orders', scenario_type='shop')
    db.execute.return_value.all.return_value = [(SimpleNamespace(target_bool=True, target_numeric=None, target_text=None),
                                                SimpleNamespace(code='sql', value_type='boolean'))]
    response = client.post(PREFIX + '/drafts', json={'template_id': str(TEMPLATE_ID)})
    assert response.status_code == 201
    draft = response.json()['draft']
    assert draft['answers']['sql']['status'] == 'inferred'
    assert draft['answers']['sql']['source'] == 'template'
    assert not draft.get('decision_policy')
    assert not client.get(DRAFT + '/readiness').json()['ready']


def test_template_not_found(api):
    client, _, db, _ = api
    db.scalar.return_value = None
    assert client.post(PREFIX + '/drafts', json={'template_id': str(TEMPLATE_ID)}).status_code == 404


def test_list_uses_external_id_and_owner_filter(api):
    client, state, db, _ = api
    db.scalars.return_value.all.return_value = [SimpleNamespace(id=UUID(DRAFT_ID), state=state['draft'], revision=0,
                                                               created_at=None, updated_at=None)]
    response = client.get(PREFIX + '/drafts')
    assert response.json()[0]['id'] == DRAFT_ID
    stmt = db.scalars.call_args.args[0]
    assert 'requirement_drafts.user_id' in str(stmt.whereclause)
    assert OWNER in stmt.compile().params.values()


def test_other_owner_cannot_read(api):
    client, _, _, app = api
    app.dependency_overrides[wf.get_current_user] = lambda: SimpleNamespace(id=UUID(int=99))
    assert client.get(DRAFT).status_code == 404
    assert client.patch(DRAFT, json={'expected_revision': 0, 'name': 'new'}).status_code == 404


def test_description_invalidates_suggestions_not_confirmations(api):
    client, state, _, _ = api
    draft = set_answer(state['draft'], 'sql', status='confirmed', value=True)
    draft = set_answer(draft, 'cost', status='inferred', value=100, source='llm')
    draft = set_context(draft, 'peak_users', 100, source='llm')
    draft = set_context(draft, 'team_expertise', 'DBA')
    draft['last_report'] = {'facts': {}}
    draft['questions'] = [{'code': 'cost', 'text': 'Budget?'}]
    state['draft'] = draft
    response = client.patch(DRAFT, json={'expected_revision': draft['revision'], 'description': 'new'})
    assert response.status_code == 200
    updated = response.json()
    assert updated['answers']['sql']['status'] == 'confirmed'
    assert 'cost' not in updated['answers'] and 'peak_users' not in updated['context']
    assert 'team_expertise' in updated['context'] and not updated['questions']
    assert 'last_report' not in updated


def test_rename_preserves_report_and_conflict(api):
    client, state, _, _ = api
    state['draft']['last_report'] = {'facts': {}}
    response = client.patch(DRAFT, json={'expected_revision': 0, 'name': 'new'})
    assert response.json()['last_report'] == {'facts': {}}
    assert client.patch(DRAFT, json={'expected_revision': 0, 'name': 'old'}).status_code == 409
    assert client.get(DRAFT).json()['name'] == 'new'


@pytest.mark.parametrize('status', ['unknown', 'not_applicable'])
def test_remove_confirmed_requirement(api, status):
    client, state, _, _ = api
    assert confirm(client, state).status_code == 200
    assert set_policy(client, state, {'sql': {'weight': 8, 'mandatory': True}}).status_code == 200
    state['draft']['last_report'] = {'facts': {}}
    response = client.post(DRAFT + '/answers', json={'expected_revision': state['draft']['revision'],
                                                     'code': 'sql', 'status': status, 'value': None})
    assert response.status_code == 200
    assert response.json()['answers']['sql']['status'] == status
    assert not response.json()['decision_policy'] and 'last_report' not in response.json()
    assert not client.get(DRAFT + '/readiness').json()['ready']


def test_false_is_confirmed_and_inferred_rejected(api):
    client, state, _, _ = api
    assert confirm(client, state, value=False).json()['answers']['sql']['value'] is False
    assert client.post(DRAFT + '/answers', json={'expected_revision': state['draft']['revision'],
                                                 'code': 'sql', 'status': 'inferred', 'value': True}).status_code == 422


def test_context_changes_only_qualitative_data(api):
    client, state, _, _ = api
    state['draft']['last_report'] = {'facts': {}}
    response = client.put(DRAFT + '/context', json={'expected_revision': 0, 'code': 'peak_users', 'value': 500})
    assert response.status_code == 200
    assert response.json()['context']['peak_users'] == {'source': 'user', 'value': 500}
    assert not response.json()['answers'] and 'last_report' not in response.json()
    assert client.put(DRAFT + '/context', json={'expected_revision': 1, 'code': 'bad', 'value': 1}).status_code == 422


def test_readiness_and_run_without_llm(api):
    client, state, db, _ = api
    assert confirm(client, state).status_code == 200
    assert client.get(DRAFT + '/readiness').json()['missing_policy'] == ['sql']
    assert set_policy(client, state, {'sql': {'weight': 10, 'mandatory': True}}).status_code == 200
    db.reset_mock()
    ready = client.get(DRAFT + '/readiness').json()
    assert ready['ready'] and ready['coverage']['sql']['known'] == 2
    assert ready['matrix'][0]['available'] == {'a': True, 'b': True}
    db.commit.assert_not_called()
    revision = state['draft']['revision']
    run = client.post(DRAFT + '/run', json={'expected_revision': revision, 'with_llm': False})
    assert run.status_code == 200
    assert run.json()['report']['facts']['candidates'][0]['eligible']
    assert run.json()['report']['commentary_status'] == 'not_requested'
    assert client.get(DRAFT).json()['last_report'] == run.json()['report']
    assert client.post(DRAFT + '/run', json={'expected_revision': revision}).status_code == 409


def test_readiness_blocks_unmeasured_criterion(api):
    client, state, _, _ = api
    assert confirm(client, state, 'cost', 100).status_code == 200
    assert set_policy(client, state, {'cost': {'weight': 5, 'mandatory': False}}).status_code == 200
    ready = client.get(DRAFT + '/readiness').json()
    assert not ready['ready'] and ready['coverage']['cost']['known'] == 0
    assert ready['blockers']
