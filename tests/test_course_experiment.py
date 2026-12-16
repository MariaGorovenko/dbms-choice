"""Experiment integration against the original ranking engine."""
from copy import deepcopy
from collections import Counter
import pytest
from app.course_experiment import (SCENARIO, documentary_input, read, cases, evaluate,
                                   run, llm_check, database_input)
from app.import_verified_catalog import reconcile
from test_verified_catalog import db, data  # isolated ORM fixtures


@pytest.fixture
def sample():
    return read(SCENARIO), documentary_input()


def calculate(sample):
    scenario, snapshot=sample
    return {key:evaluate(scenario,snapshot,policy,masks)[0] for key,_,policy,masks in cases(scenario['requirements'])}


def test_baseline_and_sensitivity(sample):
    r=calculate(sample)
    assert len(r)==118
    assert r['baseline']['display_scores']=={'PostgreSQL':'94.29','MySQL':'91.43','SQLite':'62.86'}
    assert r['equal_weights']['winners']==['MySQL','PostgreSQL']
    assert r['document_priority']['winners']==['MySQL']
    assert r['report_priority']['winners']==['PostgreSQL']
    assert Counter(tuple(v['winners']) for k,v in r.items() if k.startswith('grid_'))=={
        ('MySQL','PostgreSQL'):10,('PostgreSQL',):45,('MySQL',):45}


def test_constraints(sample):
    r=calculate(sample)
    assert r['relax_all']['eligible_count']==5
    assert r['require_replication']['eligible_count']==2
    assert r['require_document']['winners']==['MySQL']
    assert r['require_materialized']['winners']==['PostgreSQL']


def test_missing_values_are_not_written(sample):
    original=deepcopy(sample[1]);r=calculate(sample)
    assert sample[1]==original
    assert r['missing_optional']['winners']==['MySQL']
    assert r['missing_required']['eligible_count']==2
    assert r['natural_pitr']['status']=='ranked_with_gaps'
    assert r['natural_pitr']['report']['facts']['coverage']['point_in_time_recovery']['known']==3
    for key in ('missing_column','unmeasured_latency','unmeasured_energy'):
        assert r[key]['status']=='blocked'


def test_fixture_llm(sample):
    scenario,snapshot=sample
    _,res=evaluate(scenario,snapshot,scenario['requirements'],[])
    report=llm_check(scenario,snapshot,res,'fixture')
    assert report['extraction']['automatically_confirmed']==[]
    assert report['extraction']['matches']==['acid_transactions','sql_queries']
    assert report['interpretation']['facts_unchanged']
    assert report['interpretation']['report']['commentary_status']=='generated'


def test_artifacts_and_replay(sample,tmp_path):
    scenario,snapshot=sample
    out=tmp_path/'run';summary=run(scenario,snapshot,out)
    assert summary['case_count']==118
    for name in ('input_snapshot.json','scenario.json','manifest.json','runs.json','results.csv','baseline_details.csv','sensitivity.csv','summary.json','llm.json','baseline.svg','comparison.svg','sensitivity.svg'):
        assert (out/name).stat().st_size>0
    replay=run(read(out/'scenario.json'),read(out/'input_snapshot.json'),tmp_path/'replay')
    assert replay['cases']==summary['cases'] and replay['grid_counts']==summary['grid_counts']
    with pytest.raises(FileExistsError): run(scenario,snapshot,out)


def test_database_snapshot(db,data,monkeypatch,sample):
    from app import database
    reconcile(db,data,apply=True,replace_seed_values=True)
    db.commit()
    class SessionWrapper:
        def __enter__(self): return db
        def __exit__(self,*args): pass
    monkeypatch.setattr(database,'SessionLocal',SessionWrapper)
    actual=database_input()
    assert actual['source']=='postgresql'  # adapter mode; this test uses isolated SQLite
    scenario,snapshot=sample
    p=scenario['requirements']
    assert evaluate(scenario,actual,p,[])[0]['display_scores']==evaluate(scenario,snapshot,p,[])[0]['display_scores']
    from app.models import DBMSCriterion
    from sqlalchemy import select
    row=db.scalars(select(DBMSCriterion)).first()
    row.source_url='https://example.org/drift';db.commit()
    with pytest.raises(ValueError,match='Source drift'): database_input()
