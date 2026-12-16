"""Read-only reproducible course experiment; no new dependencies or DB writes."""
from __future__ import annotations

import argparse
import csv
from copy import deepcopy
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal
from html import escape
import json
from pathlib import Path
from dataclasses import asdict
import os

from app.ranking import Candidate
from app.requirement_drafts import new_draft, set_answer, set_context
from app.requirements_ranking import (Decision, RankingNotReady, evaluate_confirmed_draft,
                                      catalog_and_candidates_from_db)
from app.ranking_explanation import explain_ranking
from app.requirements_ai import analyze_draft
from app.extended_criteria import NEW_CRITERIA
from app.llm_client import LLMClient, LLMError
from app.ranking_explanation_demo import DemoClient

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'data/catalog/verified_catalog.json'
SCENARIO = ROOT / 'data/experiment/shop.json'


def dump(path, data):
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2, default=str) + '\n', encoding='utf-8')


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def documentary_input():
    from hashlib import sha256
    raw = DATA.read_bytes()
    data = json.loads(raw)
    catalog = {s['code']: dict(s, is_active=True) for s in data['criteria']}
    rows = {name: {} for name in data['scope']}
    for item in data['records']:
        if item['value'] is not None:
            rows[item['dbms']][item['criterion']] = item['value']
    return {'source': 'verified_json', 'dataset_sha256': sha256(raw).hexdigest(),
            'catalog': catalog, 'candidates': [asdict(Candidate(n, v, n)) for n, v in sorted(rows.items())],
            'evidence': data['records'], 'scope': data['scope']}


def database_input():
    """Reject catalog drift rather than silently mixing different configurations."""
    from app.database import SessionLocal
    from app.requirements_ai import catalog_from_db
    expected = documentary_input()
    from sqlalchemy import text
    with SessionLocal() as db:
        if db.get_bind().dialect.name == 'postgresql':
            db.execute(text('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY'))
        catalog, candidates = catalog_and_candidates_from_db(db)
        elicitation = catalog_from_db(db)
    actual = {c.name: c for c in candidates}
    if set(actual) != {c['name'] for c in expected['candidates']}:
        raise ValueError('DBMS list differs from verified dataset')
    if set(catalog) != set(expected['catalog']):
        raise ValueError('Criterion list differs from verified dataset')
    for code, spec in expected['catalog'].items():
        for field in ('name', 'description', 'category', 'value_type', 'direction', 'unit', 'is_active'):
            if catalog[code].get(field) != spec.get(field):
                raise ValueError(f'Criterion drift: {code}/{field}')
    for c in expected['candidates']:
        for code in catalog:
            if actual[c['name']].values.get(code) != c['values'].get(code):
                raise ValueError(f'Value drift: {c["name"]}/{code}')
    for row in expected['evidence']:
        if row['value'] is None:
            continue
        cid = actual[row['dbms']].identifier
        matches = [s for s in catalog[row['criterion']]['sources'] if s['candidate_id'] == cid]
        if len(matches) != 1 or matches[0]['source_url'] != row['source_url']:
            raise ValueError(f'Source drift: {row["dbms"]}/{row["criterion"]}')
    for code in catalog:
        catalog[code].update({k: elicitation[code][k] for k in ('question', 'example')})
    return dict(expected, source='postgresql', catalog=catalog, candidates=[asdict(c) for c in candidates])


def make_draft(scenario, policy):
    draft = new_draft(description=scenario['description'])
    for code, value in scenario['context'].items():
        draft = set_context(draft, code, value)
    for code, item in policy.items():
        draft = set_answer(draft, code, status='confirmed', value=item['target'], source='user')
    return draft


def cases(base):
    def changed(**updates):
        p = deepcopy(base)
        for code, fields in updates.items():
            p.setdefault(code, {}).update(fields)
        return p
    yield 'baseline', 'Базовый сценарий', deepcopy(base), []
    yield 'equal_weights', 'Равные веса', {k: dict(v, weight=1) for k,v in base.items()}, []
    yield 'document_priority', 'Приоритет документного API', changed(document_native={'weight':10}, materialized_views={'weight':1}), []
    yield 'report_priority', 'Приоритет отчётности', changed(document_native={'weight':1}, materialized_views={'weight':10}), []
    for code, item in base.items():
        if item['mandatory']:
            yield 'relax_'+code, 'Снять обязательность '+code, changed(**{code:{'mandatory':False}}), []
    yield 'relax_all', 'Снять все обязательные ограничения', {k:dict(v,mandatory=False) for k,v in base.items()}, []
    yield 'require_replication', 'Репликация обязательна', changed(replication={'mandatory':True}), []
    yield 'require_document', 'Документный API обязателен', changed(document_native={'mandatory':True}), []
    yield 'require_materialized', 'Материализованные представления обязательны', changed(materialized_views={'mandatory':True}), []
    yield 'natural_pitr', 'Добавить PITR с естественными пропусками', changed(point_in_time_recovery={'target':True,'weight':9,'mandatory':False}), []
    yield 'natural_pitr_required', 'PITR обязателен при естественных пропусках', changed(point_in_time_recovery={'target':True,'weight':9,'mandatory':True}), []
    yield 'missing_optional', 'Скрыть известное необязательное значение', deepcopy(base), [('PostgreSQL','materialized_views')]
    yield 'missing_required', 'Скрыть известное обязательное значение', deepcopy(base), [('PostgreSQL','acid_transactions')]
    yield 'missing_column', 'Скрыть все значения полнотекстового поиска', deepcopy(base), [('*','full_text_search')]
    yield 'unmeasured_latency', 'Добавить неизмеренную задержку p95', changed(p95_query_latency={'target':200,'weight':8,'mandatory':False}), []
    yield 'unmeasured_energy', 'Добавить неизмеренное энергопотребление', changed(energy_kwh={'target':100,'weight':8,'mandatory':False}), []
    for d in range(1,11):
        for m in range(1,11):
            yield f'grid_{d}_{m}', 'Сетка весов', changed(document_native={'weight':d}, materialized_views={'weight':m}), []


def evaluate(scenario, snapshot, policy, masks):
    draft = make_draft(scenario, policy)
    candidates = [Candidate(**c) for c in deepcopy(snapshot['candidates'])]
    for name, code in masks:
        for c in candidates:
            if name in ('*',c.name):
                c.values.pop(code, None)
    decisions = {code: Decision(item['weight'],item['mandatory']) for code,item in policy.items()}
    entry = {'policy':policy,'masked_pairs':masks,'draft':draft}
    try:
        result = evaluate_confirmed_draft(draft,snapshot['catalog'],decisions,candidates)
    except RankingNotReady as exc:
        entry.update(status='blocked', reason=str(exc), winners=[])
        return entry, None
    report = explain_ranking(result,draft['description'])
    facts = report['facts']
    eligible = [c for c in facts['candidates'] if c['eligible']]
    # Core uses Decimal and sequential addition. Group at 0.01 points for reporting;
    # retain the unrounded original facts and order for full auditability.
    rounded = {c['name']:Decimal(c['score']).quantize(Decimal('0.01')) for c in eligible}
    best = max(rounded.values(),default=None)
    winners = sorted(n for n,s in rounded.items() if s==best)
    entry.update(status=facts['status'],report=report,winners=winners,
                 eligible_count=len(eligible),display_scores={n:str(v) for n,v in rounded.items()})
    return entry, result


class FixtureExtractor:
    """Deterministic fixture, explicitly not evidence of real model accuracy."""
    def chat_json(self, messages):
        return {'suggestions':[{'code':'sql_queries','value':True,'evidence':'SQL обязателен'},
                               {'code':'acid_transactions','value':True,'evidence':'транзакции ACID обязательны'}],
                'context':[], 'questions':[]}


def llm_check(scenario, snapshot, result, mode):
    if mode=='none':
        return {'mode':mode,'status':'not_requested'}
    initial = new_draft(description=scenario['description'])
    catalog = deepcopy(snapshot['catalog'])
    for s in NEW_CRITERIA:
        catalog[s.code].update(question=s.question,example=s.example)
    output = {'mode':mode,'model':os.getenv('LLM_MODEL','GigaChat-2') if mode=='live' else 'fixture',
              'reference':{k:v['target'] for k,v in scenario['requirements'].items()}}
    try:
        client = LLMClient() if mode=='live' else FixtureExtractor()
        updated, report = analyze_draft(initial,catalog,client)
        proposals = {k:v['value'] for k,v in updated['answers'].items() if v['status']=='inferred'}
        confirmed = [k for k,v in updated['answers'].items() if v['status']=='confirmed']
        ref = output['reference']
        matches = sorted(k for k,v in proposals.items() if k in ref and type(v) is type(ref[k]) and v==ref[k])
        output['extraction'] = {'status':'generated','draft':updated,'validation':report,'matches':matches,
                                'reference_recall':len(matches)/len(ref),
                                'reference_agreement':len(matches)/len(proposals) if proposals else None,
                                'other_or_different':sorted(set(proposals)-set(matches)),
                                'automatically_confirmed':confirmed}
        if confirmed:
            raise AssertionError('LLM confirmed a requirement')
    except (LLMError, ValueError) as exc:
        output['extraction']={'status':'unavailable','error_type':type(exc).__name__}
    baseline = explain_ranking(result,scenario['description'])
    try:
        client = LLMClient() if mode=='live' else DemoClient()
        report = explain_ranking(result,scenario['description'],client,fallback=True,
                                 context=make_draft(scenario,scenario['requirements'])['context'])
        same = report['facts']==baseline['facts']
        if not same:
            raise AssertionError('LLM changed ranking facts')
        output['interpretation']={'facts_unchanged':same,'report':report}
    except (LLMError, ValueError) as exc:
        output['interpretation']={'status':'unavailable','error_type':type(exc).__name__}
    return output


def csv_write(path, fields, rows):
    with Path(path).open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=fields); writer.writeheader(); writer.writerows(rows)


def svg_text(x,y,text,**attrs):
    extra=' '.join(f'{k.replace("_","-")}="{escape(str(v),quote=True)}"' for k,v in attrs.items())
    return f'<text x="{x}" y="{y}" {extra}>{escape(str(text))}</text>'


def svg_file(path,width,height,items):
    Path(path).write_text(f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}"><rect width="100%" height="100%" fill="white"/><g font-family="Arial, sans-serif" font-size="14" fill="#202a36">'+''.join(items)+'</g></svg>',encoding='utf-8')


def figures(out, runs):
    baseline=runs['baseline']['report']['facts']['candidates']
    items=[svg_text(22,30,'Базовый сценарий: оценка соответствия требованиям',font_size=20,font_weight='bold')]
    for i,c in enumerate(baseline):
        y=62+i*47; score=float(c['score']); label=f'{score:.2f}' if c['eligible'] else 'Исключена'
        items += [svg_text(22,y+19,c['name']),f'<rect x="155" y="{y}" width="460" height="25" rx="4" fill="#e7edf2"/>',
                  f'<rect x="155" y="{y}" width="{score*4.6:.2f}" height="25" rx="4" fill="#26788b"/>',svg_text(629,y+19,label)]
    for tick in range(0,101,25):
        items.append(svg_text(155+tick*4.6,310,tick,font_size=12,text_anchor='middle'))
    svg_file(out/'baseline.svg',760,335,items)
    colors={'PostgreSQL':'#26788b','MySQL':'#e4a04c','MySQL + PostgreSQL':'#aaa8b5'}
    items=[svg_text(20,30,'Чувствительность к весам двух предпочтений',font_size=20,font_weight='bold')]
    for d in range(1,11):
        items.append(svg_text(130+(d-1)*40+20,66,d,text_anchor='middle'))
        for m in range(1,11):
            key=' + '.join(runs[f'grid_{d}_{m}']['winners']); x=130+(d-1)*40; y=79+(10-m)*40
            items.append(f'<rect x="{x}" y="{y}" width="39" height="39" fill="{colors.get(key,"#d2d2d2")}"/>')
    for m in range(1,11): items.append(svg_text(118,79+(10-m)*40+25,m,text_anchor='end'))
    items.extend([svg_text(330,505,'Вес документного API',text_anchor='middle'),svg_text(22,55,'Вес МП',font_size=12)])
    for i,(key,color) in enumerate(colors.items()):
        y=100+i*35; items.extend([f'<rect x="560" y="{y}" width="18" height="18" fill="{color}"/>',svg_text(586,y+14,key if ' + ' not in key else 'Равенство')])
    items.append(svg_text(20,540,'МП — материализованные представления. Остальные параметры фиксированы.',font_size=12))
    svg_file(out/'sensitivity.svg',790,560,items)
    selected=['baseline','equal_weights','document_priority','report_priority','relax_all','require_replication','require_document','natural_pitr','missing_optional','missing_required']
    palette=['#26788b','#e4a04c','#8e9da9','#795da7','#49966f']
    names=['PostgreSQL','MySQL','SQLite','ClickHouse','MongoDB']
    items=[svg_text(20,30,'Оценки и допустимость при изменении условий',font_size=20,font_weight='bold')]
    for i,name in enumerate(names):
        x=22+i*150;items.extend([f'<rect x="{x}" y="45" width="12" height="12" fill="{palette[i]}"/>',svg_text(x+18,56,name,font_size=12)])
    for i,key in enumerate(selected):
        y=80+i*63
        short={'natural_pitr':'PITR с естественными пропусками','missing_optional':'Скрыть необязательное значение','missing_required':'Скрыть обязательное значение'}
        items.append(svg_text(18,y+13,short.get(key,runs[key]['label']),font_size=12))
        by={c['name']:c for c in runs[key]['report']['facts']['candidates']}
        for j,name in enumerate(names):
            c=by[name]; x=315+j*91; val=float(c['score']); lab=f'{val:.1f}' if c['eligible'] else 'искл.'
            items.extend([f'<rect x="{x}" y="{y}" width="80" height="24" fill="#e7edf2"/>',f'<rect x="{x}" y="{y}" width="{val*.8:.2f}" height="24" fill="{palette[j]}"/>',svg_text(x,y+40,lab,font_size=12)])
    svg_file(out/'comparison.svg',810,730,items)


def run(scenario,snapshot,out,mode='none'):
    out=Path(out); out.mkdir(parents=True,exist_ok=False)
    from hashlib import sha256
    import platform
    dump(out/'input_snapshot.json',snapshot); dump(out/'scenario.json',scenario)
    dump(out/'manifest.json',{'python':platform.python_version(),'llm_mode':mode,
         'source':snapshot['source'],'dataset_sha256':snapshot['dataset_sha256'],
         'source_sha256':{name:sha256((ROOT/'app'/name).read_bytes()).hexdigest() for name in
            ('course_experiment.py','ranking.py','requirements_ranking.py','ranking_explanation.py','requirement_drafts.py','requirements_ai.py','llm_client.py')},
         'scenario_sha256':sha256((out/'scenario.json').read_bytes()).hexdigest(),
         'snapshot_sha256':sha256((out/'input_snapshot.json').read_bytes()).hexdigest()})
    runs={}; base_result=None
    for key,label,policy,masks in cases(scenario['requirements']):
        entry,result=evaluate(scenario,snapshot,policy,masks); entry['label']=label; runs[key]=entry
        if key=='baseline': base_result=result
    if base_result is None: raise ValueError('Baseline unexpectedly blocked')
    dump(out/'runs.json',runs)
    rows=[]
    for key,entry in runs.items():
        if entry['status']=='blocked':
            rows.append(dict(case=key,status='blocked',reason=entry['reason'])); continue
        for c in entry['report']['facts']['candidates']:
            rows.append(dict(case=key,status=entry['status'],dbms=c['name'],eligible=c['eligible'],score=c['score'],
                             score_display=entry['display_scores'].get(c['name'],''),rank=c['rank'],
                             failed=';'.join(c['failed_requirements']),missing=';'.join(c['missing_criteria']),
                             leader=c['name'] in entry['winners']))
    csv_write(out/'results.csv',['case','status','dbms','eligible','score','score_display','rank','failed','missing','leader','reason'],rows)
    baseline=runs['baseline']['report']['facts']
    csv_write(out/'baseline_details.csv',['dbms','criterion','target','actual','matched','mandatory','normalized_score','weighted_contribution'],
              [dict(dbms=c['name'],criterion=code,**detail) for c in baseline['candidates'] for code,detail in c['details'].items()])
    grid=[dict(document_weight=d,materialized_weight=m,winners=' + '.join(runs[f'grid_{d}_{m}']['winners'])) for d in range(1,11) for m in range(1,11)]
    csv_write(out/'sensitivity.csv',['document_weight','materialized_weight','winners'],grid)
    summary={'source':snapshot['source'],'dataset_sha256':snapshot['dataset_sha256'],'case_count':len(runs),
             'grid_counts':dict(Counter(r['winners'] for r in grid)),
             'cases':{k:{f:v[f] for f in ('label','status','winners','eligible_count','display_scores','reason') if f in v} for k,v in runs.items() if not k.startswith('grid_')},
             'created_at':datetime.now(timezone.utc).isoformat()}
    dump(out/'summary.json',summary); figures(out,runs)
    dump(out/'llm.json',llm_check(scenario,snapshot,base_result,mode))
    return summary


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source',choices=['db','json','snapshot'],default='db')
    parser.add_argument('--snapshot',type=Path)
    parser.add_argument('--scenario',type=Path,default=SCENARIO)
    parser.add_argument('--output',type=Path,required=True,help='New output directory (never overwritten)')
    parser.add_argument('--llm',choices=['none','fixture','live'],default='none')
    args=parser.parse_args()
    if args.source=='snapshot' and not args.snapshot: parser.error('--snapshot required')
    snapshot=database_input() if args.source=='db' else read(args.snapshot) if args.source=='snapshot' else documentary_input()
    print(json.dumps(run(read(args.scenario),snapshot,args.output,args.llm),ensure_ascii=False,indent=2))

if __name__=='__main__': main()
