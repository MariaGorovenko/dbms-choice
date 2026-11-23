import copy
import pytest
from app.requirement_drafts import new_draft, set_answer
from app.requirements_ai import analyze_draft, validate_response, catalog_from_db
from app.llm_client import LLMResponseError

CAT={'acid_transactions':{'name':'ACID','value_type':'boolean'},'monthly_total_cost':{'name':'Cost','value_type':'numeric'},'json_support':{'name':'JSON','value_type':'boolean'}}
DESC='Нужны транзакции. Бюджет 30000 рублей в месяц.'

def draft(): return new_draft(description=DESC)
def raw(suggestions=None, questions=None, context=None):
    return {'suggestions':suggestions or [],'questions':questions or [],'context':context or []}
class Fake:
    def __init__(self, response): self.response=response
    def chat_json(self, messages):
        assert 'catalog' in messages[1]['content']
        return self.response

def test_grounded_suggestion_is_inferred():
    d, report=analyze_draft(draft(),CAT,Fake(raw([{'code':'acid_transactions','value':True,'evidence':'Нужны транзакции'}])))
    assert d['answers']['acid_transactions']['status']=='inferred'
    assert d['answers']['acid_transactions']['source']=='llm'
    assert draft()['answers']=={}

def test_unrecognized_code_ignored():
    d,report=analyze_draft(draft(),CAT,Fake(raw([{'code':'fake','value':True,'evidence':'Нужны транзакции'}])))
    assert not d['answers'] and report['ignored']

def test_type_mismatch_ignored():
    d,_=analyze_draft(draft(),CAT,Fake(raw([{'code':'monthly_total_cost','value':'30000','evidence':'Бюджет 30000'}])))
    assert not d['answers']

def test_ungrounded_evidence_ignored():
    d,_=analyze_draft(draft(),CAT,Fake(raw([{'code':'acid_transactions','value':True,'evidence':'не сказано'}])))
    assert not d['answers']

def test_confirmed_cannot_be_overwritten():
    d=set_answer(draft(),'acid_transactions',status='confirmed',value=False,source='user')
    updated,_=analyze_draft(d,CAT,Fake(raw([{'code':'acid_transactions','value':True,'evidence':'Нужны транзакции'}])))
    assert updated['answers']['acid_transactions']['value'] is False

def test_question_and_context():
    d,_=analyze_draft(draft(),CAT,Fake(raw(questions=[{'code':'peak_users','text':'Сколько пользователей одновременно?'}],context=[{'code':'system_purpose','value':'магазин'}])))
    assert d['questions'][0]['code']=='peak_users'
    assert d['context']['system_purpose']['source']=='llm'

def test_question_for_confirmed_ignored():
    d=set_answer(draft(),'acid_transactions',status='confirmed',value=True)
    updated,_=analyze_draft(d,CAT,Fake(raw(questions=[{'code':'acid_transactions','text':'Нужны ли транзакции?'}])))
    assert not updated['questions']

def test_invalid_structure_rejected():
    with pytest.raises(LLMResponseError): validate_response({'suggestions':[]},draft(),CAT)

def test_too_many_questions_rejected():
    with pytest.raises(LLMResponseError): validate_response(raw(questions=[{'code':'peak_users','text':'Сколько пользователей?'}]*6),draft(),CAT)

def test_no_description_rejected_before_call():
    with pytest.raises(ValueError): analyze_draft(new_draft(description=''),CAT,Fake(raw()))

def test_duplicate_suggestion_ignored():
    item={'code':'acid_transactions','value':True,'evidence':'Нужны транзакции'}
    d,r=analyze_draft(draft(),CAT,Fake(raw([item,item])))
    assert len(r['suggestions'])==1

def test_no_database_or_ranking_side_effects():
    d=draft(); original=copy.deepcopy(d)
    analyze_draft(d,CAT,Fake(raw()))
    assert d==original
