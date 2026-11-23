from app.ranking_explanation import explain_ranking
from app.ranking_explanation_demo import DemoClient
from app.ranking import Candidate
from app.requirement_drafts import new_draft, set_answer
from app.requirements_ranking import Decision, evaluate_confirmed_draft


def result():
    draft = set_answer(new_draft(description='SQL'), 'sql_queries', status='confirmed', value=True, source='user')
    catalog = {'sql_queries': {'value_type': 'boolean', 'direction': 'MAX', 'is_active': True}}
    return evaluate_confirmed_draft(draft, catalog, {'sql_queries': Decision(1, True)}, [Candidate('A', {'sql_queries': True}), Candidate('B', {'sql_queries': False})])


class IncompleteThenCorrect:
    def __init__(self): self.calls = 0
    def chat_json(self, messages):
        self.calls += 1
        if self.calls == 1:
            return {'summary': 'Сравнение выполнено только по указанному требованию.', 'notes': []}
        return DemoClient().chat_json(messages[:2])


def test_retry_recovers_and_preserves_facts():
    client = IncompleteThenCorrect()
    out = explain_ranking(result(), 'SQL', client)
    assert client.calls == 2
    assert out['commentary_status'] == 'generated'
    assert len(out['commentary']['notes']) == 2
    assert out['facts']['candidates'][0]['score'] == '100'


def test_fallback_retains_facts_when_llm_fails_twice():
    class Broken:
        def chat_json(self, messages):
            return {'summary': 'Сравнение выполнено только по указанному требованию.', 'notes': []}
    out = explain_ranking(result(), 'SQL', Broken(), fallback=True)
    assert out['commentary_status'] == 'unavailable'
    assert out['commentary'] is None
    assert len(out['facts']['candidates']) == 2
