from copy import deepcopy
import pytest
from app.ranking import Candidate
from app.requirement_drafts import new_draft, set_answer
from app.requirements_ranking import Decision, evaluate_confirmed_draft
from app.ranking_explanation import (facts_from_result, validate_commentary,
                                     explain_ranking, ExplanationError)
from app.llm_client import LLMResponseError


def sample(partial=False):
    draft = set_answer(new_draft(description='Нужна SQL база'), 'sql', status='confirmed', value=True, source='user')
    cat = {'sql': {'value_type': 'boolean', 'direction': 'MAX', 'is_active': True}}
    candidates = [Candidate('A', {'sql': True}), Candidate('B', {'sql': None if partial else True}),
                  Candidate('C', {'sql': False})]
    return evaluate_confirmed_draft(draft, cat, {'sql': Decision(1, True)}, candidates)


def good(facts):
    import json
    from app.ranking_explanation_demo import DemoClient
    return DemoClient().chat_json([{}, {'content': json.dumps({'trusted_facts': facts})}])



class Client:
    def __init__(self, fn): self.fn = fn
    def chat_json(self, messages):
        import json
        return self.fn(json.loads(messages[1]['content'])['trusted_facts'])


def test_facts_scores_and_exclusion():
    f = facts_from_result(sample())
    assert [c['score'] for c in f['candidates']] == ['100', '100', '0']
    assert f['candidates'][-1]['failed_requirements'] == ['sql']


def test_ties_are_explicit():
    f = facts_from_result(sample())
    assert len(f['ties']) == 1
    assert len(f['ties'][0]['candidate_keys']) == 2


def test_partial_coverage():
    f = facts_from_result(sample(True))
    assert f['status'] == 'ranked_with_gaps'
    assert f['warnings'] and f['coverage']['sql']['missing'] == 1


def test_without_llm():
    r = explain_ranking(sample(), 'test')
    assert r['commentary'] is None
    assert r['commentary_status'] == 'not_requested'


def test_valid_llm_does_not_mutate_ranking():
    result = sample()
    before = deepcopy(result)
    out = explain_ranking(result, 'test', Client(good))
    assert out['commentary_status'] == 'generated'
    assert result == before
    assert out['facts'] == facts_from_result(before)


def test_reject_extra_fields():
    f = facts_from_result(sample()); raw = good(f); raw['new_score'] = 99
    with pytest.raises(LLMResponseError): validate_commentary(raw, f)


def test_reject_numeric_claims():
    f = facts_from_result(sample()); raw = good(f); raw['summary'] = 'Первый вариант набрал 100 баллов.'
    with pytest.raises(LLMResponseError): validate_commentary(raw, f)


def test_reject_missing_note():
    f = facts_from_result(sample()); raw = good(f); raw['notes'].pop()
    with pytest.raises(LLMResponseError): validate_commentary(raw, f)


def test_reject_duplicate_key():
    f = facts_from_result(sample()); raw = good(f); raw['notes'][1]['key'] = '0'
    with pytest.raises(LLMResponseError): validate_commentary(raw, f)


def test_reject_unknown_key():
    f = facts_from_result(sample()); raw = good(f); raw['notes'][1]['key'] = 'abc'
    with pytest.raises(LLMResponseError): validate_commentary(raw, f)


def test_reject_markup():
    f = facts_from_result(sample()); raw = good(f); raw['notes'][0]['text'] = '<script>небезопасно</script>'
    with pytest.raises(LLMResponseError): validate_commentary(raw, f)


def test_reject_unranked():
    with pytest.raises(ExplanationError): facts_from_result({'status':'error'})


def test_reject_bad_description():
    with pytest.raises(ExplanationError): explain_ranking(sample(), 'x'*8001, Client(good))


def test_propagates_provider_failure():
    class Fail:
        def chat_json(self, messages): raise LLMResponseError('Неверный JSON')
    with pytest.raises(LLMResponseError): explain_ranking(sample(), 'test', Fail())


def test_contextual_fields_and_formal_facts():
    result = sample()
    out = explain_ranking(result, 'Интернет-магазин', Client(good))
    commentary = out['commentary']
    assert set(commentary['contextual_analysis']) == set(commentary['notes'])
    assert commentary['disclaimer']
    assert commentary['suggested_criteria']
    assert out['facts'] == facts_from_result(result)


@pytest.mark.parametrize(
    'field',
    ['advantages', 'limitations', 'additional_checks']
)
def test_invalid_context_list(field):
    f = facts_from_result(sample())
    raw = good(f)

    raw['notes'][0][field] = 'Это строка, а не список'

    with pytest.raises(LLMResponseError):
        validate_commentary(raw, f)


def test_reject_context_score_override():
    f = facts_from_result(sample()); raw = good(f)
    raw['notes'][0]['score'] = 200
    with pytest.raises(LLMResponseError): validate_commentary(raw, f)


def test_reject_context_numeric_claim():
    f = facts_from_result(sample()); raw = good(f)
    raw['notes'][0]['advantages'] = ['Обрабатывает 100 запросов']
    with pytest.raises(LLMResponseError): validate_commentary(raw, f)


def test_provider_failure_fallback():
    from app.llm_client import LLMServiceError
    class Fail:
        def chat_json(self, messages): raise LLMServiceError('network')
    result = sample()
    out = explain_ranking(result, 'test', Fail(), fallback=True)
    assert out['commentary_status'] == 'unavailable'
    assert out['facts'] == facts_from_result(result)


@pytest.mark.parametrize(
    'field',
    ['advantages', 'limitations', 'additional_checks']
)
def test_empty_context_list_allowed(field):
    f = facts_from_result(sample())
    raw = good(f)

    raw['notes'][0][field] = []

    result = validate_commentary(raw, f)

    assert result['contextual_analysis']['0'][field] == []


def test_short_technical_terms_allowed():
    f = facts_from_result(sample())
    raw = good(f)

    raw['notes'][0]['advantages'] = [
        'ACID',
        'SQL',
        'OLTP',
        'UTF-8'
    ]

    result = validate_commentary(raw, f)

    assert result['contextual_analysis']['0']['advantages'] == [
        'ACID',
        'SQL',
        'OLTP',
        'UTF-8'
    ]


def test_oversized_context_list():
    f = facts_from_result(sample())
    raw = good(f)

    raw['notes'][0]['advantages'] = [
        'Поддержка транзакций'
    ] * 11

    with pytest.raises(LLMResponseError):
        validate_commentary(raw, f)


@pytest.mark.parametrize('field', ['summary', 'contextual_recommendation',
                                  'text', 'contextual_analysis', 'recommended_role'])
def test_technical_tokens_allowed_in_all_prose(field):
    f = facts_from_result(sample())
    raw = good(f)
    target = raw if field in raw else raw['notes'][0]
    target[field] = 'Уточнить поддержку IPv6, UTF-8 и 2PC.'
    validate_commentary(raw, f)


@pytest.mark.parametrize('text,reason', [
    ('SQL', 'длина'), ('x' * 901, 'длина'),
    ('Поддержка IPv6 и 100 запросов.', 'цифры'),
    ('Проверить IPv60 в системе.', 'цифры'),
    ('Проверить <SCRIPT> в системе.', 'разметка'),
    ('Документация HTTPS://example.org', 'разметка'),
    (None, 'строка'),
])
def test_field_diagnostic_without_raw_text(text, reason):
    f = facts_from_result(sample())
    raw = good(f)
    raw['notes'][0]['contextual_analysis'] = text
    with pytest.raises(LLMResponseError) as err:
        validate_commentary(raw, f)
    assert 'notes[key=0].contextual_analysis' in str(err.value)
    assert reason in str(err.value)
    if isinstance(text, str):
        assert text not in str(err.value)


def test_retry_receives_field_and_preserves_facts():
    result = sample()
    before = deepcopy(result)
    class Retry:
        calls = 0
        def chat_json(self, messages):
            import json
            self.calls += 1
            f = json.loads(messages[1]['content'])['trusted_facts']
            raw = good(f)
            if self.calls == 1:
                raw['notes'][0]['recommended_role'] = 'Лидер с 100 баллами'
            else:
                assert 'notes[key=0].recommended_role' in messages[-1]['content']
                assert 'Лидер с 100 баллами' not in messages[-1]['content']
                raw['notes'][0]['recommended_role'] = 'Кандидат для проверки UTF-8'
            return raw
    client = Retry()
    out = explain_ranking(result, 'test', client, fallback=True)
    assert client.calls == 2
    assert out['commentary_status'] == 'generated'
    assert out['facts'] == facts_from_result(before)
    assert result == before


def test_invalid_retry_still_fails_closed():
    def invalid(f):
        raw = good(f)
        raw['notes'][0]['limitations'] = ['Гарантирует 100 запросов']
        return raw
    result = sample()
    out = explain_ranking(result, 'test', Client(invalid), fallback=True)
    assert out['commentary_status'] == 'unavailable'
    assert out['commentary'] is None
    assert 'notes[key=0].limitations[0]' in out['commentary_error']
    assert out['facts'] == facts_from_result(result)
