from types import SimpleNamespace
from unittest.mock import Mock
from uuid import UUID
from app import requirements_workflow as wf
from app.ranking_explanation_demo import DemoClient
from app.ranking import Candidate
from app.requirement_drafts import new_draft, set_answer
from app.requirements_ranking import Decision, evaluate_confirmed_draft


def test_run_persists_contextual_report(monkeypatch):
    draft = set_answer(new_draft(description='Интернет-магазин'), 'sql_queries',
                       status='confirmed', value=True, source='user')
    draft['decision_policy'] = {'sql_queries': {'weight': 1, 'mandatory': True}}
    result = evaluate_confirmed_draft(draft, {'sql_queries': {'value_type': 'boolean', 'direction': 'MAX'}},
                                     {'sql_queries': Decision(1, True)}, [Candidate('PostgreSQL', {'sql_queries': True})])
    monkeypatch.setattr(wf, '_load', lambda *args: draft)
    monkeypatch.setattr(wf, 'evaluate_from_db', lambda *args: result)
    monkeypatch.setattr(wf, 'LLMClient', DemoClient)
    saved = []
    monkeypatch.setattr(wf, 'save_draft', lambda *args, **kwargs: saved.append(kwargs))
    out = wf.run(str(UUID(int=2)), wf.RunBody(expected_revision=draft['revision']), Mock(), SimpleNamespace(id=UUID(int=1)))
    assert out['revision'] == draft['revision'] + 1
    assert out['report']['commentary_status'] == 'generated'
    assert out['report']['commentary']['contextual_analysis']['0']['recommended_role']
    assert saved[0]['draft']['last_report'] == out['report']
