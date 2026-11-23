from uuid import UUID
from types import SimpleNamespace
from unittest.mock import Mock
from fastapi import HTTPException
import pytest
from app.requirements_workflow import (_uuid, _invalidate, _update, PolicyBody,
                                       PolicyItem, AnswerBody, policy, answer)
from app.requirement_drafts import new_draft, set_answer


def test_invalid_id():
    with pytest.raises(HTTPException) as err: _uuid('wrong')
    assert err.value.status_code == 422


def test_uuid():
    assert isinstance(_uuid('12345678-1234-1234-1234-123456789abc'), UUID)


def test_invalidation_preserves_answers():
    draft = {'answers': {'sql_queries': True}, 'last_report': {'facts': {}}}
    result = _invalidate(draft)
    assert 'last_report' not in result
    assert 'last_report' in draft
    assert result['answers'] == draft['answers']


def test_revision_conflict():
    with pytest.raises(HTTPException) as err:
        _update(Mock(), SimpleNamespace(id=UUID(int=1)), str(UUID(int=2)), {'revision': 3}, {'revision': 4}, 2)
    assert err.value.status_code == 409


def test_revision_increment(monkeypatch):
    import app.requirements_workflow as wf
    saved = []
    monkeypatch.setattr(wf, 'save_draft', lambda *args, **kwargs: saved.append(kwargs))
    db = Mock()
    result = _update(db, SimpleNamespace(id=UUID(int=1)), str(UUID(int=2)),
                     {'revision': 0}, {'revision': 0, 'answers': {}}, 0)
    assert result['revision'] == 1
    assert saved[0]['expected_revision'] == 0
    db.commit.assert_called_once()


def test_policy_requires_confirmed(monkeypatch):
    import app.requirements_workflow as wf
    draft = new_draft(description='test')
    monkeypatch.setattr(wf, '_load', lambda *args: draft)
    monkeypatch.setattr(wf, 'catalog_from_db', lambda db: {'sql_queries': {'value_type': 'boolean', 'direction': 'MAX'}})
    with pytest.raises(HTTPException) as err:
        policy('draft', PolicyBody(expected_revision=0, decisions={'sql_queries': PolicyItem(weight=1, mandatory=True)}), Mock(), SimpleNamespace(id=UUID(int=1)))
    assert err.value.status_code == 422


def test_confirmed_answer_type_validation(monkeypatch):
    import app.requirements_workflow as wf
    draft = new_draft(description='test')
    monkeypatch.setattr(wf, '_load', lambda *args: draft)
    monkeypatch.setattr(wf, 'catalog_from_db', lambda db: {'sql_queries': {'value_type': 'boolean', 'direction': 'MAX'}})
    with pytest.raises(HTTPException) as err:
        answer('draft', AnswerBody(expected_revision=0, code='sql_queries', value='yes'), Mock(), SimpleNamespace(id=UUID(int=1)))
    assert err.value.status_code == 422


def test_revision_policy_model():
    item = PolicyItem(weight=2, mandatory=False)
    assert item.model_dump() == {'weight': 2.0, 'mandatory': False}


def test_policy_with_confirmed_requirement(monkeypatch):
    import app.requirements_workflow as wf

    draft = new_draft(description='Нужна поддержка SQL')

    draft = set_answer(
        draft,
        'sql_queries',
        status='confirmed',
        value=True,
        source='user',
    )

    revision = draft['revision']

    criterion = SimpleNamespace(
        code='sql_queries',
        name='Поддержка SQL',
        description='Поддержка SQL-запросов',
        value_type='boolean',
        direction='MAX',
        is_active=True,
        unit=None,
    )

    db = Mock()
    db.scalars.return_value.all.return_value = [criterion]

    user = SimpleNamespace(id=UUID(int=1))
    draft_id = str(UUID(int=2))

    saved = []

    monkeypatch.setattr(
        wf, '_load', lambda *args: draft
    )

    monkeypatch.setattr(
        wf,
        'save_draft',
        lambda *args, **kwargs: saved.append(kwargs),
    )

    body = PolicyBody(
        expected_revision=revision,
        decisions={
            'sql_queries': PolicyItem(
                weight=1,
                mandatory=True,
            )
        },
    )

    result = policy(draft_id, body, db, user)

    assert result['revision'] == revision + 1

    assert result['decision_policy'] == {
        'sql_queries': {
            'weight': 1.0,
            'mandatory': True,
        }
    }

    assert saved[0]['draft']['decision_policy'] == (
        result['decision_policy']
    )

    db.commit.assert_called_once()
