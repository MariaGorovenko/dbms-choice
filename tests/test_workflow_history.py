from copy import deepcopy
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import UUID

import pytest
from fastapi import HTTPException
from sqlalchemy.dialects import postgresql
from app import requirements_workflow as wf
from app.requirement_drafts_store import append_evaluation, load_draft, save_draft, WorkflowEvaluation
from app.requirements_ranking import Decision, evaluate_from_db
from app.ranking import Candidate
from app.requirement_drafts import new_draft, set_answer

OWNER = SimpleNamespace(id=UUID(int=1))
DRAFT = UUID(int=2)
REPORT = {'facts': {'status': 'ranked', 'candidates': [{'eligible': True}]}, 'commentary_status': 'not_requested'}


def state(revision=3):
    return {'description': 'Shop', 'name': 'Shop', 'revision': revision, 'answers': {},
            'last_report': deepcopy(REPORT)}


def test_append_copies_everything():
    db = Mock()
    draft = state()
    ranking = {'catalog_snapshot': [{'code': 'sql', 'name': 'SQL'}], 'source_snapshot': [{'source_url': 'https://example.com'}]}
    row = append_evaluation(db, draft_id=DRAFT, draft=draft, ranking=ranking)
    draft['name'] = 'changed'; draft['last_report']['facts']['status'] = 'changed'
    ranking['catalog_snapshot'][0]['name'] = 'changed'
    assert row.snapshot['draft']['name'] == 'Shop'
    assert 'last_report' not in row.snapshot['draft']
    assert row.snapshot['report'] == REPORT
    assert row.snapshot['catalog'][0]['name'] == 'SQL'
    assert row.revision == 3 and row.draft_id == DRAFT
    db.flush.assert_called_once(); db.commit.assert_not_called()


def test_update_saves_history_in_same_transaction(monkeypatch):
    db = Mock(); calls = []
    monkeypatch.setattr(wf, 'save_draft', lambda *a, **kw: calls.append(('draft', kw['draft']['revision'])))
    monkeypatch.setattr(wf, 'append_evaluation', lambda *a, **kw: calls.append(('snapshot', kw['draft']['revision'])))
    db.commit.side_effect = lambda: calls.append(('commit', None))
    result = wf._update(db, OWNER, str(DRAFT), state(), state(), 3, ranking={})
    assert result['revision'] == 4 and calls == [('draft', 4), ('snapshot', 4), ('commit', None)]


def test_failed_version_does_not_append(monkeypatch):
    db = Mock(); save = Mock(side_effect=ValueError('conflict')); append = Mock()
    monkeypatch.setattr(wf, 'save_draft', save); monkeypatch.setattr(wf, 'append_evaluation', append)
    with pytest.raises(HTTPException) as exc:
        wf._update(db, OWNER, str(DRAFT), state(), state(), 3, ranking={})
    assert exc.value.status_code == 409
    db.rollback.assert_called_once(); db.commit.assert_not_called(); append.assert_not_called()


def test_repeated_calculation_is_append_only():
    db = Mock()
    rows = [append_evaluation(db, draft_id=DRAFT, draft=state(i), ranking={}) for i in (3, 4)]
    assert [r.revision for r in rows] == [3, 4]
    assert all(isinstance(r, WorkflowEvaluation) for r in rows)
    assert db.add.call_count == 2


def test_delete_empty_draft():
    db = Mock(); record = SimpleNamespace(id=DRAFT, revision=3, state={'revision': 3})
    db.scalar.side_effect = [record, None]
    assert wf.remove_draft(str(DRAFT), 3, db, OWNER) == {'mode': 'deleted'}
    db.delete.assert_called_once_with(record); db.commit.assert_called_once()
    stmt = db.scalar.call_args_list[0].args[0]
    assert OWNER.id in stmt.compile().params.values()
    assert 'archived_at IS NULL' in str(stmt.whereclause)
    assert 'FOR UPDATE' in str(stmt.compile(dialect=postgresql.dialect()))


def test_archive_previously_calculated_even_if_report_invalidated():
    db = Mock(); record = SimpleNamespace(id=DRAFT, revision=3, state={'revision': 3})
    db.scalar.side_effect = [record, UUID(int=4)]
    assert wf.remove_draft(str(DRAFT), 3, db, OWNER) == {'mode': 'archived'}
    assert record.archived_at is not None and record.revision == record.state['revision'] == 4
    db.delete.assert_not_called(); db.commit.assert_called_once()


@pytest.mark.parametrize('record, expected', [(None, 404), (SimpleNamespace(revision=9), 409)])
def test_delete_rejects_missing_or_stale(record, expected):
    db = Mock(); db.scalar.return_value = record
    with pytest.raises(HTTPException) as exc:
        wf.remove_draft(str(DRAFT), 3, db, OWNER)
    assert exc.value.status_code == expected
    db.delete.assert_not_called(); db.commit.assert_not_called()


def test_archived_draft_is_not_readable_or_editable():
    db = Mock(); db.scalar.return_value = None
    with pytest.raises(LookupError):
        load_draft(db, user_id=OWNER.id, record_id=DRAFT)
    with pytest.raises(LookupError):
        save_draft(db, user_id=OWNER.id, draft=state(), record_id=DRAFT, expected_revision=2)
    for call in db.scalar.call_args_list:
        assert 'archived_at IS NULL' in str(call.args[0].whereclause)


def test_history_detail_owner_filter_and_archived_visibility():
    db = Mock(); record = SimpleNamespace(id=UUID(int=4), draft_id=DRAFT, revision=3,
        created_at=datetime.now(timezone.utc), snapshot={'draft': state(), 'report': REPORT, 'recovered': True})
    db.execute.return_value.first.return_value = (record, SimpleNamespace(archived_at=record.created_at))
    result = wf.get_history(record.id, db, OWNER)
    assert result['archived'] and result['recovered'] and result['eligible_count'] == 1
    stmt = db.execute.call_args.args[0]
    assert OWNER.id in stmt.compile().params.values()
    assert 'archived_at IS NULL' not in str(stmt.whereclause)
    db.execute.return_value.first.return_value = None
    with pytest.raises(HTTPException) as exc:
        wf.get_history(record.id, db, OWNER)
    assert exc.value.status_code == 404


def test_ranking_captures_metadata_without_affecting_scores(monkeypatch):
    import app.requirements_ranking as rr
    catalog = {'sql': {'code':'sql', 'name':'SQL', 'value_type':'boolean', 'direction':'MAX',
                        'sources':[{'code':'sql','candidate_id':'A','source_url':'example'}]}}
    monkeypatch.setattr(rr, 'catalog_and_candidates_from_db', lambda db: (catalog,[Candidate('A',{'sql':True},'A')]))
    draft = set_answer(new_draft(description='test'), 'sql', status='confirmed', value=True, source='user')
    result = evaluate_from_db(Mock(), draft, {'sql': Decision(8,True)})
    assert result['results'][0].score == 100
    assert result['catalog_snapshot'][0]['name'] == 'SQL'
    assert 'sources' not in result['catalog_snapshot'][0]
    assert result['source_snapshot'] == catalog['sql']['sources']
