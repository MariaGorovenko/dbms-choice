"""Real PostgreSQL integration, rolled back after the test (no GigaChat calls)."""
import uuid
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from app.main import app
from app.auth import get_db, create_access_token, password_hash
from app.database import engine
from app.models import User, Criterion, DBMS, DBMSCriterion


def test_history_persistence_and_deletion_postgresql():
    connection = engine.connect()
    transaction = connection.begin()
    session = Session(bind=connection, join_transaction_mode='create_savepoint')
    app.dependency_overrides[get_db] = lambda: session
    root = '/requirements-workflow'
    try:
        users = [User(email=f'history-{uuid.uuid4().hex}@example.com', full_name='Tester', role='analyst',
                      password_hash=password_hash.hash('long-test-password')) for _ in range(2)]
        code = 'history_' + uuid.uuid4().hex[:12]
        criterion = Criterion(code=code, name='Original label', category='functional', description='Test',
                              value_type='boolean', direction='MAX', is_active=True)
        dbms = DBMS(name='History-' + uuid.uuid4().hex[:12], category='relational', description='Test', license_type='open-source', is_active=True)
        session.add_all([*users, criterion, dbms]); session.flush()
        value = DBMSCriterion(dbms_id=dbms.id, criterion_id=criterion.id, value_bool=True, source_url='https://example.com/old')
        session.add(value); session.commit()
        owner, outsider = [{'Authorization': f'Bearer {create_access_token(u)}'} for u in users]
        with TestClient(app) as api:
            def req(method, path, body=None, status=200, headers=owner):
                r = api.request(method, root+path, headers=headers, **({'json':body} if body is not None else {}))
                assert r.status_code == status, r.text
                return r.json()
            draft = req('POST','/drafts',{'name':'History test','description':'Test'},201)
            did = draft['id']; path = f'/drafts/{did}'; rev = draft['draft']['revision']
            a = req('POST',path+'/answers',{'expected_revision':rev,'code':code,'value':True})
            p = req('PUT',path+'/policy',{'expected_revision':a['revision'],'decisions':{code:{'weight':8,'mandatory':True}}})
            run1 = req('POST',path+'/run',{'expected_revision':p['revision'],'with_llm':False})
            assert req('GET','/summary')['reports'] == 1
            h1 = req('GET',f'/history?draft_id={did}')[0]
            old = req('GET',f'/history/{h1["id"]}')['snapshot']
            assert old['report'] == run1['report']
            assert old['catalog'][0]['name'] == 'Original label'
            assert old['sources'][0]['source_url'] == 'https://example.com/old'
            assert req('GET','/history',headers=outsider) == []
            req('GET',f'/history/{h1["id"]}',status=404,headers=outsider)
            req('DELETE',path+f'?expected_revision={run1["revision"]}',status=404,headers=outsider)
            criterion.name='New label'; value.value_bool=False; value.source_url='https://example.com/new'; session.commit()
            run2 = req('POST',path+'/run',{'expected_revision':run1['revision'],'with_llm':False})
            assert req('GET',f'/history/{h1["id"]}')['snapshot'] == old
            assert len(req('GET',f'/history?draft_id={did}')) == 2
            assert req('GET','/drafts?status=completed')[0]['id'] == did
            req('DELETE',path+f'?expected_revision={run1["revision"]}',status=409)
            assert req('DELETE',path+f'?expected_revision={run2["revision"]}')['mode'] == 'archived'
            req('GET',path,status=404)
            assert req('GET','/drafts') == []
            assert req('GET',f'/history/{h1["id"]}')['archived'] is True
            assert req('GET','/summary') == {'drafts':0,'completed':0,'reports':2}
            empty = req('POST','/drafts',{'description':'Empty'},201)
            assert req('DELETE',f'/drafts/{empty["id"]}?expected_revision={empty["draft"]["revision"]}')['mode'] == 'deleted'
            req('GET',f'/drafts/{empty["id"]}',status=404)
    finally:
        app.dependency_overrides.clear()
        session.close()
        transaction.rollback()
        connection.close()
