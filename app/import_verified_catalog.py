"""Reviewed catalog import. Default: read-only preview; --apply: one transaction.

Run from project root: python -m app.import_verified_catalog --help
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import date
from pathlib import Path
import hashlib
import json
from urllib.parse import urlsplit

from sqlalchemy import select, text
from app import audit  # noqa: F401 -- register audit hooks
from app.models import Criterion, DBMS, DBMSCriterion
from app.seed import CAPABILITIES, CRITERIA, DBMS_DATA
from app.extended_criteria import NEW_CRITERIA
from app.ranking import Candidate, number
from app.requirements_ranking import (
    Decision, catalog_and_candidates_from_db, evaluate_confirmed_draft,
)

DEFAULT_FILE = Path(__file__).resolve().parents[1] / 'data/catalog/verified_catalog.json'
NAMES = {item[0] for item in DBMS_DATA}
FIELDS = ('value_bool', 'value_numeric', 'value_text')
SPEC_FIELDS = ('name', 'category', 'description', 'value_type', 'direction', 'unit')
SPECS = {c: dict(zip(SPEC_FIELDS, (n, cat, d, t, direction, None)))
         for c, n, cat, d, t, direction in CRITERIA}
SPECS.update({s.code: {f: getattr(s, f) for f in SPEC_FIELDS} for s in NEW_CRITERIA})


def need(condition, message):
    if not condition:
        raise ValueError(message)


def valid_url(value):
    if not isinstance(value, str) or any(ch.isspace() for ch in value):
        return False
    try:
        url = urlsplit(value)
        return url.scheme == 'https' and bool(url.hostname) and not url.username and not url.password
    except ValueError:
        return False


def validate(data):
    """Validate entire matrix against the exact project catalog; reject partial or duplicate rows."""
    need(data['schema_version'] == 1, 'Unsupported schema_version')
    review = date.fromisoformat(data['review_date'])
    need(set(data['scope']) == NAMES, 'Unexpected DBMS scope')
    need(all(isinstance(s, str) and s.strip() for s in data['scope'].values()), 'Missing DBMS scope')
    specs = data['criteria']
    need(len(specs) == len(SPECS) and {s['code'] for s in specs} == set(SPECS), 'Invalid criterion list')
    for spec in specs:
        need(all(spec[f] == SPECS[spec['code']][f] for f in SPEC_FIELDS),
             f'Definition differs from source code: {spec["code"]}')
    seen = set()
    for row in data['records']:
        name, code, value = row['dbms'], row['criterion'], row['value']
        key = (name, code)
        need(name in NAMES and code in SPECS and key not in seen, f'Unknown or duplicate pair: {key}')
        seen.add(key)
        need(row['scope'] == data['scope'][name], f'Scope mismatch: {key}')
        need(date.fromisoformat(row['checked_on']) == review, f'Date mismatch: {key}')
        need(isinstance(row['justification'], str) and bool(row['justification'].strip()), f'No rationale: {key}')
        need(row['source_url'] is None or valid_url(row['source_url']), f'Invalid source: {key}')
        if value is None:
            need(row['assessment'] == 'unresolved', f'Missing value status: {key}')
            continue
        # This release is intentionally documentary, not a benchmark importer.
        need(SPECS[code]['value_type'] == 'boolean' and type(value) is bool, f'Expected boolean: {key}')
        need(row['assessment'] == ('documented_capability' if value else 'scope_based_assessment'), f'Invalid evidence type: {key}')
        need(valid_url(row['source_url']), f'No documentary source: {key}')
    need(seen == {(n, c) for n in NAMES for c in SPECS}, 'Incomplete matrix')
    return data


def read_dataset(path=DEFAULT_FILE):
    raw = Path(path).read_bytes()
    return validate(json.loads(raw)), hashlib.sha256(raw).hexdigest()


def current_value(obj):
    if obj is None:
        return None
    values = [getattr(obj, f) for f in FIELDS if getattr(obj, f) is not None]
    need(len(values) == 1, 'Invalid DBMSCriterion: exactly one value expected')
    return values[0]


def classify(row, obj, *, replace_seed_values=False):
    """Never remove a row or overwrite independently sourced/measured data."""
    val = row['value']
    if obj is not None:
        kind = SPECS[row['criterion']]['value_type']
        field = {'boolean': 'value_bool', 'numeric': 'value_numeric', 'text': 'value_text'}[kind]
        actual = current_value(obj)
        if getattr(obj, field) is None:
            return 'conflict'
        if kind == 'boolean' and type(actual) is not bool:
            return 'conflict'
        if kind == 'numeric':
            try:
                if number(actual) < 0:
                    return 'conflict'
            except ValueError:
                return 'conflict'
        if kind == 'text' and (not isinstance(actual, str) or not actual.strip()):
            return 'conflict'
    if val is None:
        return 'unknown_preserve' if obj is not None else 'unknown'
    if obj is None:
        return 'insert'
    actual = current_value(obj)
    if type(actual) is not bool:
        return 'conflict'
    if actual == val:
        if obj.source_url and obj.source_url.strip():
            return 'unchanged' if obj.source_url == row['source_url'] else 'preserve_other_source'
        return 'preserve_measured' if obj.measured_at is not None else 'add_source'
    seed = CAPABILITIES.get(row['dbms'], {}).get(row['criterion'])
    if (replace_seed_values and type(seed) is bool and actual == seed
            and not (obj.source_url or '').strip() and obj.measured_at is None):
        return 'correct_seed'
    return 'conflict'


def totals(rows):
    return {'filled': sum(r['actual'] is not None for r in rows),
            'sourced': sum(r['actual'] is not None and bool((r['source_url'] or '').strip()) for r in rows),
            'possible': len(rows)}


def smoke(catalog, candidates):
    """Not the thesis experiment: a minimal check of the real workflow and exclusions."""
    codes = ('sql_queries', 'foreign_keys', 'acid_transactions', 'materialized_views')
    draft = {'answers': {c: {'status': 'confirmed', 'source': 'user', 'value': True} for c in codes}}
    decisions = {c: Decision(1, c != 'materialized_views') for c in codes}
    result = evaluate_confirmed_draft(draft, catalog, candidates=sorted(candidates, key=lambda c: c.name), decisions=decisions)
    return {'status': result['status'], 'coverage': result['coverage'],
            'results': [{'dbms': r.name, 'eligible': r.eligible, 'score': str(r.score),
                         'failed': r.failed_requirements, 'missing': r.missing_criteria}
                        for r in result['results']]}


def dataset_smoke(data):
    cat = {s['code']: s for s in data['criteria']}
    candidates = [Candidate(n, {r['criterion']: r['value'] for r in data['records']
                               if r['dbms'] == n and r['value'] is not None}) for n in sorted(NAMES)]
    return smoke(cat, candidates)


def reconcile(db, data, *, apply=False, replace_seed_values=False):
    """Plan then optionally flush changes. Caller controls commit/rollback."""
    validate(data)
    if db.get_bind().dialect.name == 'postgresql':
        if apply:
            db.execute(text("SET LOCAL lock_timeout = '5s'"))
            db.execute(text('LOCK TABLE dbms, criteria, dbms_criteria IN SHARE ROW EXCLUSIVE MODE'))
        else:
            db.execute(text('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY'))
    systems = {x.name: x for x in db.scalars(select(DBMS)).all()}
    criteria = {x.code: x for x in db.scalars(select(Criterion)).all()}
    missing_names, missing_codes = sorted(NAMES - systems.keys()), sorted(SPECS.keys() - criteria.keys())
    need(not missing_names and not missing_codes,
         f'Missing DBMS: {missing_names}; missing criteria: {missing_codes}. Run seed / extend_catalog only if needed.')
    for code, spec in SPECS.items():
        need(all(getattr(criteria[code], f) == spec[f] for f in SPEC_FIELDS), f'Local definition differs: {code}')
        need(criteria[code].is_active, f'Inactive criterion: {code}')
    need(all(systems[n].is_active for n in NAMES), 'At least one target DBMS is inactive')
    existing = {(x.dbms_id, x.criterion_id): x for x in db.scalars(select(DBMSCriterion)).all()}
    plan, operations = [], []
    for row in data['records']:
        name, code = row['dbms'], row['criterion']
        key = (systems[name].id, criteria[code].id)
        obj = existing.get(key)
        action = classify(row, obj, replace_seed_values=replace_seed_values)
        plan.append({'dbms': name, 'criterion': code, 'action': action, 'actual': current_value(obj),
                     'source_url': obj.source_url if obj else None,
                     'measured_at': obj.measured_at.isoformat() if obj and obj.measured_at else None,
                     'proposed_value': row['value'], 'proposed_source_url': row['source_url']})
        operations.append((row, key, obj, action))
    counts = Counter(p['action'] for p in plan)
    before = totals(plan)
    projected = [dict(p, actual=p['proposed_value'], source_url=p['proposed_source_url'])
                 if p['action'] in {'insert', 'correct_seed', 'add_source'} else p for p in plan]
    report = {'mode': 'apply' if apply else 'dry-run', 'replace_seed_values': replace_seed_values,
              'before': before, 'projected': totals(projected), 'actions': dict(counts),
              'blocked': bool(counts['conflict']), 'pairs': plan,
              'other_dbms': sorted(systems.keys() - NAMES), 'other_criteria': sorted(criteria.keys() - SPECS.keys()),
              'dataset_smoke': dataset_smoke(data)}
    if not apply or report['blocked']:
        return report
    for row, key, obj, action in operations:
        if action == 'insert':
            db.add(DBMSCriterion(dbms_id=key[0], criterion_id=key[1], value_bool=row['value'], source_url=row['source_url']))
        elif action == 'correct_seed':
            obj.value_bool = row['value']
            obj.source_url = row['source_url']
        elif action == 'add_source':
            obj.source_url = row['source_url']
    db.flush()
    # Read persisted rows through the real recommendation adapter before commit.
    catalog, candidates = catalog_and_candidates_from_db(db)
    selected = [c for c in candidates if c.name in NAMES]
    need({c.name for c in selected} == NAMES, 'Missing candidates after import')
    after = {(x.dbms_id, x.criterion_id): x for x in db.scalars(select(DBMSCriterion)).all()}
    for row, key, _, action in operations:
        obj = after.get(key)
        if row['value'] is not None:
            need(obj is not None and current_value(obj) is row['value'], f'Import verification failed: {key}')
        if action in {'insert', 'correct_seed', 'add_source'}:
            need(obj.source_url == row['source_url'] and obj.measured_at is None, f'Source verification failed: {key}')
    report['after'] = totals([{'actual': current_value(after.get(key)),
                               'source_url': after[key].source_url if key in after else None}
                              for _, key, _, _ in operations])
    report['database_smoke'] = smoke(catalog, selected)
    need(report['database_smoke'] == report['dataset_smoke'], 'Ranking differs from reviewed dataset on smoke requirements')
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--file', type=Path, default=DEFAULT_FILE)
    parser.add_argument('--apply', action='store_true', help='Commit validated changes (default dry-run)')
    parser.add_argument('--replace-seed-values', action='store_true', help='Allow corrections ONLY of unsourced, unmeasured original seed values')
    parser.add_argument('--offline', action='store_true', help='Validate dataset and smoke test without connecting to PostgreSQL')
    parser.add_argument('--report', type=Path, help='Write detailed JSON report, including all 125 pairs')
    args = parser.parse_args()
    if args.offline and args.apply:
        parser.error('--offline and --apply are mutually exclusive')
    data, digest = read_dataset(args.file)
    if args.offline:
        report = {'mode': 'offline', 'reviewed_pairs': len(data['records']),
                  'known': sum(r['value'] is not None for r in data['records']), 'dataset_smoke': dataset_smoke(data)}
    else:
        from app.database import SessionLocal
        with SessionLocal() as db:
            try:
                report = reconcile(db, data, apply=args.apply, replace_seed_values=args.replace_seed_values)
                if args.apply and not report['blocked']:
                    db.commit()
                    report['committed'] = True
                else:
                    db.rollback()
                    report['committed'] = False
            except Exception:
                db.rollback()
                raise
    report['dataset_sha256'] = digest
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str) + '\n', encoding='utf-8')
    print(json.dumps({k: v for k, v in report.items() if k != 'pairs'}, ensure_ascii=False, indent=2, default=str))
    for row in report.get('pairs', []):
        if row['action'] in {'conflict', 'correct_seed', 'unknown_preserve', 'preserve_other_source', 'preserve_measured'}:
            print(f"{row['action']}: {row['dbms']} / {row['criterion']}: {row['actual']} -> {row['proposed_value']}")
    return 2 if report.get('blocked') else 0


if __name__ == '__main__':
    raise SystemExit(main())
