from decimal import Decimal
import pytest
from app.requirement_drafts import new_draft, set_answer, confirm_answer
from app.ranking import Candidate
from app.requirements_ranking import Decision, RankingNotReady, evaluate_confirmed_draft, prepare_requirements

CAT = {'sql': {'value_type': 'boolean', 'direction': 'MAX', 'is_active': True},
       'cost': {'value_type': 'numeric', 'direction': 'MIN', 'is_active': True}}
CANDS = [Candidate('A', {'sql': True, 'cost': 50}), Candidate('B', {'sql': False, 'cost': 40})]

def draft(status='confirmed'):
    d = new_draft(description='SQL нужен')
    d = set_answer(d, 'sql', status='inferred', value=True, source='llm')
    return confirm_answer(d, 'sql') if status == 'confirmed' else d

def test_confirmed_requirement_ranked():
    result = evaluate_confirmed_draft(draft(), CAT, {'sql': Decision('1', True)}, CANDS)
    assert result['results'][0].name == 'A'
    assert result['results'][1].eligible is False
    assert result['status'] == 'ranked'

def test_unconfirmed_cannot_rank():
    with pytest.raises(RankingNotReady, match='Нет подтверждённых'):
        evaluate_confirmed_draft(draft('inferred'), CAT, {}, CANDS)

def test_llm_cannot_confirm():
    d = draft(); d['answers']['sql']['source'] = 'llm'
    with pytest.raises(RankingNotReady, match='LLM'):
        prepare_requirements(d, CAT, {'sql': Decision(1, True)})

def test_explicit_policy_required():
    with pytest.raises(RankingNotReady, match='Веса'):
        prepare_requirements(draft(), CAT, {})

def test_unmeasured_blocks():
    with pytest.raises(RankingNotReady, match='Нет проверенных'):
        evaluate_confirmed_draft(draft(), CAT, {'sql': Decision(1, True)}, [Candidate('A', {}), Candidate('B', {})])

def test_partial_coverage_warning():
    result = evaluate_confirmed_draft(draft(), CAT, {'sql': Decision(1, True)}, [Candidate('A', {'sql': True}), Candidate('B', {})])
    assert result['status'] == 'ranked_with_gaps'
    assert result['coverage']['sql']['known'] == 1
    assert result['results'][1].eligible is False

def test_context_never_scores():
    d = draft(); d['context'] = {'team_expertise': {'value':'нет админа','source':'llm'}}
    result = evaluate_confirmed_draft(d, CAT, {'sql': Decision(1, True)}, CANDS)
    assert result['context_used_for_scoring'] is False

def test_bad_numeric_target_rejected():
    d = set_answer(new_draft(), 'cost', status='confirmed', value=-10)
    with pytest.raises(RankingNotReady, match='Неверное число'):
        prepare_requirements(d, CAT, {'cost': Decision(1, False)})

def test_invalid_weights_rejected():
    with pytest.raises(RankingNotReady):
        prepare_requirements(draft(), CAT, {'sql': Decision('NaN', True)})

def test_two_requirements_and_weights():
    d = set_answer(draft(), 'cost', status='confirmed', value=45)
    result = evaluate_confirmed_draft(d, CAT, {'sql': Decision(Decimal('.7'), True), 'cost': Decision(Decimal('.3'), False)}, CANDS)
    assert result['results'][0].name == 'A'
    assert len(result['requirements']) == 2

def test_inactive_criterion_rejected():
    cat = {**CAT, 'sql': {**CAT['sql'], 'is_active': False}}
    with pytest.raises(RankingNotReady, match='Неактивный'):
        prepare_requirements(draft(), cat, {'sql': Decision(1, True)})


def test_relative_ui_weights_preserve_ranking():
    d = set_answer(draft(), 'cost', status='confirmed', value=45)
    relative = evaluate_confirmed_draft(d, CAT, {'sql': Decision(7, True), 'cost': Decision(3, False)}, CANDS)
    original = evaluate_confirmed_draft(d, CAT, {'sql': Decision(Decimal('.7'), True), 'cost': Decision(Decimal('.3'), False)}, CANDS)
    assert relative['results'] == original['results']
    assert [r.weight for r in relative['requirements']] == [r.weight for r in original['requirements']]
