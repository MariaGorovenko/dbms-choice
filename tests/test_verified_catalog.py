"""Offline catalog tests and a transactional ORM integration on isolated SQLite.
Production PostgreSQL import is verified by the CLI before commit; this test
never connects to the configured production database.
"""
from copy import deepcopy
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine, select, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session

from app.import_verified_catalog import read_dataset, validate, classify, reconcile, dataset_smoke
from app.models import DBMS, Criterion, DBMSCriterion, User, AuditLog
from app.seed import CAPABILITIES, DBMS_DATA


@compiles(JSONB, 'sqlite')
def sqlite_jsonb(type_, compiler, **kw):
    return 'JSON'


@pytest.fixture
def data():
    return read_dataset()[0]


@pytest.fixture
def db(data):
    engine = create_engine('sqlite://')
    for model in (User, AuditLog, DBMS, Criterion, DBMSCriterion):
        model.__table__.create(engine)
    with Session(engine, autoflush=False) as session:
        systems = {n: DBMS(name=n, category=c, description=d, license_type=l, official_url=u)
                   for n, c, d, l, u in DBMS_DATA}
        specs = {s['code']: Criterion(**{k: v for k, v in s.items() if k != 'evidence_policy'})
                 for s in data['criteria']}
        session.add_all([*systems.values(), *specs.values()]); session.flush()
        for name, values in CAPABILITIES.items():
            for code, value in values.items():
                session.add(DBMSCriterion(dbms_id=systems[name].id, criterion_id=specs[code].id, value_bool=value))
        session.commit()
        yield session
    engine.dispose()


def row(data, name='MySQL', code='document_native'):
    return next(r for r in data['records'] if (r['dbms'], r['criterion']) == (name, code))


def value(v, source=None, measured=None):
    return SimpleNamespace(value_bool=v, value_numeric=None, value_text=None,
                           source_url=source, measured_at=measured)


def test_matrix(data):
    assert len(data['records']) == 125
    assert sum(r['value'] is not None for r in data['records']) == 89
    assert sum(r['value'] is None for r in data['records']) == 36
    assert all(r['source_url'] for r in data['records'] if r['value'] is not None)
    assert all(r['value'] is None for r in data['records'] if r['criterion'] in
               {'storage_cost', 'energy_kwh', 'monthly_total_cost', 'p95_query_latency'})
    assert sum(row(data, n, c)['value'] != v for n, vals in CAPABILITIES.items() for c, v in vals.items()) == 1


@pytest.mark.parametrize('mutation', ['duplicate', 'missing', 'int_bool', 'source', 'numeric', 'definition'])
def test_invalid(data, mutation):
    d = deepcopy(data)
    if mutation == 'duplicate': d['records'].append(d['records'][0])
    if mutation == 'missing': d['records'].pop()
    if mutation == 'int_bool': row(d)['value'] = 1
    if mutation == 'source': row(d)['source_url'] = 'http://example.com'
    if mutation == 'numeric': row(d, code='energy_kwh').update(value=True, assessment='documented_capability', source_url='https://example.com')
    if mutation == 'definition': d['criteria'][0]['direction'] = 'MIN'
    with pytest.raises(ValueError): validate(d)


def test_policy(data):
    r = row(data)
    assert classify(r, None) == 'insert'
    assert classify(r, value(False)) == 'conflict'
    assert classify(r, value(False), replace_seed_values=True) == 'correct_seed'
    assert classify(r, value(False, 'https://example.com'), replace_seed_values=True) == 'conflict'
    assert classify(r, value(False, measured=datetime.now(timezone.utc)), replace_seed_values=True) == 'conflict'
    assert classify(r, value(True)) == 'add_source'
    assert classify(r, value(True, r['source_url'])) == 'unchanged'
    assert classify(r, value(True, 'https://example.com')) == 'preserve_other_source'
    assert classify(row(data, code='energy_kwh'), value(True)) == 'conflict'
    numeric = SimpleNamespace(value_bool=None, value_numeric=10, value_text=None, source_url=None, measured_at=None)
    assert classify(row(data, code='energy_kwh'), numeric) == 'unknown_preserve'


def test_smoke(data):
    r = dataset_smoke(data)
    assert r['status'] == 'ranked'
    assert [(x['dbms'], x['eligible'], x['score']) for x in r['results']] == [
        ('PostgreSQL', True, '100.00'), ('MySQL', True, '75.00'), ('SQLite', True, '75.00'),
        ('ClickHouse', False, '0'), ('MongoDB', False, '0')]


def test_transaction_preview_apply_repeat(db, data):
    count = lambda model: db.scalar(select(func.count()).select_from(model))
    n_audit = count(AuditLog)
    preview = reconcile(db, data, replace_seed_values=True)
    assert preview['before'] == {'filled': 25, 'sourced': 0, 'possible': 125}
    assert preview['projected'] == {'filled': 89, 'sourced': 89, 'possible': 125}
    assert preview['actions'] == {'add_source': 24, 'unknown': 36, 'insert': 64, 'correct_seed': 1}
    assert count(DBMSCriterion) == 25 and count(AuditLog) == n_audit
    assert reconcile(db, data, apply=True)['blocked']
    assert count(DBMSCriterion) == 25
    db.rollback()
    applied = reconcile(db, data, apply=True, replace_seed_values=True)
    assert applied['after'] == preview['projected']
    assert applied['database_smoke'] == applied['dataset_smoke']
    db.commit()
    assert count(DBMSCriterion) == 89 and count(AuditLog) == n_audit + 89
    assert all(x.measured_at is None for x in db.scalars(select(DBMSCriterion)).all())
    repeat = reconcile(db, data, apply=True, replace_seed_values=True)
    assert repeat['actions'] == {'unchanged': 89, 'unknown': 36}
    db.commit()
    assert count(AuditLog) == n_audit + 89


def test_preserve_independent_values_and_unknown(db, data):
    mysql = db.scalar(select(DBMS).where(DBMS.name == 'MySQL'))
    c = db.scalar(select(Criterion).where(Criterion.code == 'document_native'))
    obj = db.scalar(select(DBMSCriterion).where(DBMSCriterion.dbms_id == mysql.id, DBMSCriterion.criterion_id == c.id))
    obj.source_url = 'https://example.com/custom'
    energy = db.scalar(select(Criterion).where(Criterion.code == 'energy_kwh'))
    custom = DBMSCriterion(dbms_id=mysql.id, criterion_id=energy.id, value_numeric=10, source_url='https://example.com/measurement')
    db.add(custom); db.commit()
    report = reconcile(db, data, apply=True, replace_seed_values=True)
    assert report['blocked'] and report['actions']['conflict'] == 1 and report['actions']['unknown_preserve'] == 1
    assert obj.value_bool is False and custom.value_numeric == 10
    db.rollback()
