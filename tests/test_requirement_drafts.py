import pytest
from app.requirement_drafts import (new_draft, set_context, set_answer, confirm_answer,
                                    add_question, readiness, confirmed_values)


def test_new_draft():
    d = new_draft(description='магазин')
    assert d['description'] == 'магазин' and d['revision'] == 0


def test_context_keeps_source():
    d = set_context(new_draft(), 'team', 'small')
    assert d['context']['team']['source'] == 'user'


def test_llm_cannot_confirm():
    with pytest.raises(ValueError):
        set_answer(new_draft(), 'sql_queries', status='confirmed', value=True, source='llm')


def test_inference_then_confirmation():
    d = set_answer(new_draft(), 'sql_queries', status='inferred', value=True, source='llm', allowed_codes={'sql_queries'})
    assert not readiness(d, {'sql_queries'})['ready_for_review']
    d2 = confirm_answer(d, 'sql_queries')
    assert readiness(d2, {'sql_queries'})['ready_for_review']
    assert confirmed_values(d2, {'sql_queries': 'boolean'}) == {'sql_queries': True}
    assert d['answers']['sql_queries']['status'] == 'inferred'


def test_unknown_and_na():
    d = set_answer(new_draft(), 'latency', status='unknown')
    d = set_answer(d, 'cost', status='not_applicable')
    assert not readiness(d, {'latency', 'cost'})['ready_for_review']
    assert confirmed_values(d, {'latency':'numeric', 'cost':'numeric'}) == {}


def test_no_invented_criteria():
    with pytest.raises(ValueError):
        set_answer(new_draft(), 'fake', status='inferred', value=True, allowed_codes={'sql_queries'})


def test_question_deduplication():
    d = add_question(new_draft(), 'sql_queries', 'Нужны ли SQL-запросы?')
    d2 = add_question(d, 'sql_queries', 'Нужны ли SQL-запросы?')
    assert len(d2['questions']) == 1 and d2['revision'] == d['revision']


def test_strict_type():
    d = set_answer(new_draft(), 'sql_queries', status='confirmed', value=1)
    with pytest.raises(ValueError):
        confirmed_values(d, {'sql_queries': 'boolean'})


def test_no_auto_profile_write():
    d = set_answer(new_draft(), 'sql_queries', status='confirmed', value=True)
    assert 'profile_requirements' not in d
    assert d['answers']['sql_queries']['value'] is True
