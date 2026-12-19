"""End-to-end API tests using the existing PostgreSQL rollback fixture pattern."""
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.main import app
from app.auth import get_db, create_access_token, password_hash
from app.database import engine
from app.models import User


@pytest.fixture
def ctx():
    connection = engine.connect()
    transaction = connection.begin()
    session = Session(bind=connection, join_transaction_mode='create_savepoint')
    app.dependency_overrides[get_db] = lambda: session
    try:
        with TestClient(app) as api:
            users = [User(email=f'w3-{uuid.uuid4().hex}@example.com', full_name='Tester', role=role,
                          password_hash=password_hash.hash('long-test-password'))
                     for role in ('analyst', 'analyst', 'admin')]
            session.add_all(users)
            session.commit()
            headers = [{'Authorization': f'Bearer {create_access_token(user)}'} for user in users]
            yield api, session, headers
    finally:
        app.dependency_overrides.clear()
        session.close()
        transaction.rollback()
        connection.close()


def profile(api, headers):
    r = api.post('/profiles', json={'name': f'W3-{uuid.uuid4().hex[:8]}', 'scenario_type': 'test'}, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()['id']


def test_ranking_persistence_snapshot_and_access(ctx):
    api, session, (owner, outsider, admin) = ctx
    pid = profile(api, owner)
    code = 'w3_' + uuid.uuid4().hex[:12]
    c = api.post('/criteria', json={'code': code, 'name': 'Capability', 'category': 'functional',
                                    'description': 'Test', 'value_type': 'boolean', 'direction': 'MAX'}, headers=admin)
    assert c.status_code == 201, c.text
    cid = c.json()['id']
    name = 'W3DB-' + uuid.uuid4().hex[:8]
    d = api.post('/dbms', json={'name': name, 'category': 'relational', 'description': 'Test',
                                 'license_type': 'open-source'}, headers=admin)
    assert d.status_code == 201, d.text
    did = d.json()['id']
    r = api.put(f'/dbms/{did}/values/{cid}', json={'value_bool': True}, headers=admin)
    assert r.status_code == 200, r.text
    r = api.put(f'/profiles/{pid}/requirements/{cid}', json={'target_bool': True, 'weight': '1', 'is_mandatory': True}, headers=owner)
    assert r.status_code == 200, r.text
    assert api.post('/evaluations', json={'profile_id': pid}, headers=outsider).status_code == 404
    assert api.post('/evaluations', json={'profile_id': pid}).status_code == 401
    r = api.post('/evaluations', json={'profile_id': pid}, headers=owner)
    assert r.status_code == 201, r.text
    data = r.json()
    assert data['status'] == 'completed'
    assert any(x['dbms_id'] == did and x['score'] == 100 for x in data['results'])
    assert data['snapshot']['requirements'][0]['code'] == code
    assert api.get(f'/evaluations/{data["id"]}', headers=outsider).status_code == 404
    assert api.get(f'/evaluations/{data["id"]}', headers=admin).status_code == 200
    assert any(x['id'] == data['id'] for x in api.get('/evaluations', headers=owner).json())
    assert all(x['id'] != data['id'] for x in api.get('/evaluations', headers=outsider).json())
    api.put(f'/dbms/{did}/values/{cid}', json={'value_bool': False}, headers=admin)
    historical = api.get(f'/evaluations/{data["id"]}', headers=owner).json()
    assert any(x['dbms_id'] == did and x['score'] == 100 for x in historical['results'])


def test_empty_profile_cannot_be_evaluated(ctx):
    api, _, (owner, outsider, admin) = ctx
    pid = profile(api, owner)
    r = api.post('/evaluations', json={'profile_id': pid}, headers=owner)
    assert r.status_code == 422


def test_ecology_api_and_history(ctx):
    api, _, (owner, outsider, admin) = ctx
    pid = profile(api, owner)
    r = api.post('/ecology/sources', json={'profile_id': pid, 'name': 'Demo metadata'}, headers=owner)
    assert r.status_code == 201, r.text
    sid = r.json()['id']
    assert api.get('/ecology/sources', headers=outsider).json() == []
    assert api.get(f'/ecology/sources/{sid}/assets', headers=outsider).status_code == 404
    assert api.post(f'/ecology/sources/{sid}/assessments', json={}, headers=outsider).status_code == 404
    assert api.post('/ecology/sources', json={'profile_id': pid, 'name': 'Unauthorized'}, headers=outsider).status_code == 404
    old = (datetime.now(timezone.utc) - timedelta(days=500)).isoformat()
    for path in ('reports/old.csv', 'backup/old.csv'):
        r = api.put(f'/ecology/sources/{sid}/assets', json={'path_or_name': path, 'size_bytes': 1000,
                    'content_hash': 'samehash', 'modified_at_source': old}, headers=owner)
        assert r.status_code == 200, r.text
    r = api.put(f'/ecology/sources/{sid}/assets', json={'path_or_name': 'recent.csv', 'size_bytes': 2000,
                'modified_at_source': datetime.now(timezone.utc).isoformat()}, headers=owner)
    assert r.status_code == 200, r.text
    assert api.put(f'/ecology/sources/{sid}/assets', json={'path_or_name': 'invalid', 'size_bytes': -1}, headers=owner).status_code == 422
    assert len(api.get(f'/ecology/sources/{sid}/assets', headers=owner).json()) == 3
    r = api.post(f'/ecology/sources/{sid}/assessments', json={'stale_days': 365}, headers=owner)
    assert r.status_code == 201, r.text
    assert r.json()['total_size_bytes'] == 4000
    assert r.json()['ecology_score'] == 0.5
    aid = r.json()['assessment_id']
    detail = api.get(f'/ecology/assessments/{aid}', headers=owner)
    assert detail.status_code == 200, detail.text
    assert len(detail.json()['recommendations']) == 3
    assert api.get(f'/ecology/assessments/{aid}', headers=outsider).status_code == 404
    assert len(api.get(f'/ecology/sources/{sid}/assessments', headers=owner).json()) == 1
    assert api.get(f'/ecology/assessments/{aid}', headers=admin).status_code == 200


def test_ecology_rejects_naive_dates_and_invalid_cost(ctx):
    api, _, (owner, outsider, admin) = ctx
    pid = profile(api, owner)
    sid = api.post('/ecology/sources', json={'profile_id': pid, 'name': 'Demo'}, headers=owner).json()['id']
    r = api.put(f'/ecology/sources/{sid}/assets', json={'path_or_name': 'bad', 'size_bytes': 1,
                'modified_at_source': '2025-01-01T00:00:00'}, headers=owner)
    assert r.status_code == 422
    assert api.post(f'/ecology/sources/{sid}/assessments', json={'monthly_cost_per_gb': -1}, headers=owner).status_code == 422


def test_workflow_draft_persistence_and_ownership(ctx):
    """Real PostgreSQL round-trip; the fixture rolls back all created rows."""
    api, session, (owner, outsider, admin) = ctx
    from app.models import SystemProfile, ProfileRequirement, Criterion
    from sqlalchemy import select
    code = 'workflow_' + uuid.uuid4().hex[:12]
    r = api.post('/criteria', json={'code': code, 'name': 'Workflow capability', 'category': 'functional',
                                    'description': 'Test', 'value_type': 'boolean', 'direction': 'MAX'}, headers=admin)
    assert r.status_code == 201, r.text
    criterion = session.scalar(select(Criterion).where(Criterion.code == code))
    template = SystemProfile(name='Workflow template ' + code, description='Test system',
                             scenario_type='test', is_template=True)
    session.add(template)
    session.flush()
    session.add(ProfileRequirement(profile_id=template.id, criterion_id=criterion.id,
                                   target_bool=True, weight=1, is_mandatory=True))
    session.commit()
    prefix = '/requirements-workflow'
    r = api.post(prefix + '/drafts', json={'template_id': str(template.id)}, headers=owner)
    assert r.status_code == 201, r.text
    data = r.json()
    path = prefix + '/drafts/' + data['id']
    assert data['draft']['answers'][code]['source'] == 'template'
    assert data['draft']['answers'][code]['status'] == 'inferred'
    assert api.get(path, headers=outsider).status_code == 404
    assert api.get(path, headers=admin).status_code == 404
    assert api.get(path).status_code == 401
    assert data['id'] not in [row['id'] for row in api.get(prefix + '/drafts', headers=outsider).json()]
    assert data['id'] in [row['id'] for row in api.get(prefix + '/drafts', headers=owner).json()]
    rev = data['draft']['revision']
    r = api.post(path + '/answers', json={'expected_revision': rev, 'code': code, 'value': True}, headers=owner)
    assert r.status_code == 200, r.text
    assert api.patch(path, json={'expected_revision': rev, 'name': 'stale'}, headers=owner).status_code == 409
    rev = r.json()['revision']
    r = api.put(path + '/policy', json={'expected_revision': rev, 'decisions': {code: {'weight': 7, 'mandatory': True}}}, headers=owner)
    assert r.status_code == 200, r.text
    rev = r.json()['revision']
    r = api.put(path + '/context', json={'expected_revision': rev, 'code': 'peak_users', 'value': 20}, headers=owner)
    assert r.status_code == 200, r.text
    ready = api.get(path + '/readiness', headers=owner).json()
    assert not ready['ready'] and ready['coverage'][code]['known'] == 0
    session.expire_all()
    restored = api.get(path, headers=owner).json()
    assert restored['revision'] == r.json()['revision']
    assert restored['answers'][code]['status'] == 'confirmed'
    assert restored['context']['peak_users']['value'] == 20


def test_ecology_dashboard_scope_actual_estimates_and_immutable_history(ctx):
    from sqlalchemy import select
    from app.models import AuditLog

    api, session, (owner, outsider, admin) = ctx
    pid = profile(api, owner)
    sid = api.post('/ecology/sources', headers=owner, json={'profile_id': pid, 'name': 'Dashboard test'}).json()['id']
    path = f'/ecology/sources/{sid}'
    assert api.get('/ecology/overview').status_code == 401
    empty = api.get('/ecology/overview', headers=outsider).json()
    assert empty['sources_found'] == empty['assets_found'] == empty['total_size_bytes'] == 0
    assert empty['users'] is None
    old = (datetime.now(timezone.utc) - timedelta(days=500)).isoformat()
    now = datetime.now(timezone.utc).isoformat()
    for name, date, category, digest in [('old.csv', old, 'export', 'same'), ('copy.csv', old, 'export', 'same'),
                                          ('recent.txt', now, 'report', None)]:
        response = api.put(path + '/assets', headers=owner, json={'path_or_name': name, 'asset_type': category,
                    'size_bytes': 10**9, 'modified_at_source': date, 'content_hash': digest})
        assert response.status_code == 200, response.text
    overview = api.get('/ecology/overview', headers=owner)
    assert overview.status_code == 200, overview.text
    result = overview.json()
    assert result['sources_found'] == 1 and result['assets_found'] == 3 and result['total_size_bytes'] == 3*10**9
    assert sum(row['size_bytes'] for row in result['categories']) == 3*10**9
    assert result['users'] is None
    admin_result = api.get('/ecology/overview', headers=admin).json()
    assert any(source['id'] == sid for source in admin_result['sources'])
    assert admin_result['users']['total'] >= 3
    params = {'stale_days': 365, 'monthly_cost_per_gb': 4, 'annual_kwh_per_gb': 2}
    response = api.post(path + '/assessments', headers=owner, json=params)
    assert response.status_code == 201, response.text
    aid = response.json()['assessment_id']
    result = api.get(f'/ecology/assessments/{aid}', headers=owner).json()
    assert result['assets_found'] == 3 and result['total_size_bytes'] == 3*10**9
    assert result['duplicate_size_bytes'] == 10**9 and result['stale_size_bytes'] == 2*10**9
    assert result['calculation_details']['potential_optimization_bytes'] == 2*10**9
    assert result['estimated_cost'] == 12 and result['estimated_energy_kwh'] == 6
    assert result['effect'] == {'remaining_bytes': 10**9, 'potential_monthly_savings': 8, 'potential_annual_energy_savings_kwh': 4}
    assert {c['category'] for c in result['categories']} == {'export', 'report'}
    assert api.get(f'/ecology/assessments/{aid}', headers=outsider).status_code == 404
    assert session.scalar(select(AuditLog).where(AuditLog.entity_type == 'ecology_assessments',
                    AuditLog.action == 'ECOLOGY_ASSESS', AuditLog.entity_id == uuid.UUID(aid))) is not None
    # Refuse results that cannot fit Numeric(12,4) and do not persist them.
    assert api.post(path + '/assessments', headers=owner, json={'monthly_cost_per_gb': 10**15}).status_code == 422
    assert len(api.get(path + '/assessments', headers=owner).json()) == 1
    # Change current registry, keep previous assessment entirely unchanged.
    assert api.put(path + '/assets', headers=owner, json={'path_or_name': 'recent.txt', 'asset_type': 'backup',
        'size_bytes': 2*10**9, 'modified_at_source': now}).status_code == 200
    assert api.get('/ecology/overview', headers=owner).json()['total_size_bytes'] == 4*10**9
    second = api.post(path + '/assessments', headers=owner, json={'stale_days': 600})
    assert second.status_code == 201, second.text
    second_detail = api.get(f"/ecology/assessments/{second.json()['assessment_id']}", headers=owner).json()
    assert second_detail['estimated_cost'] is None and second_detail['effect']['potential_monthly_savings'] is None
    assert api.get(f'/ecology/assessments/{aid}', headers=owner).json() == result
    history = api.get(path + '/assessments', headers=owner).json()
    assert len(history) == 2 and {h['stale_days'] for h in history} == {365, 600}
    assert api.get(path + '/assessments', headers=outsider).status_code == 404
