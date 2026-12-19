"""Queue and permissions test; savepoint prevents the real worker seeing jobs."""
from uuid import uuid4
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from app.auth import get_db, create_access_token, password_hash
from app.database import engine
from app.main import app
from app.models import User


def test_backup_queue_admin_permissions():
    conn=engine.connect()
    tx=conn.begin()
    db=Session(bind=conn,join_transaction_mode="create_savepoint")
    app.dependency_overrides[get_db]=lambda: db
    try:
        # Existing jobs may legitimately be queued on the user's local system.
        from sqlalchemy import select
        from app.models import BackupRecord
        if db.scalar(select(BackupRecord.id).where(BackupRecord.status.in_(("QUEUED","RUNNING"))).limit(1)):
            import pytest
            pytest.skip("Finish actual backup operation before running tests")
        users=[User(email=f"{uuid4()}@example.com",full_name=role,role=role,
                    password_hash=password_hash.hash("synthetic-test-password")) for role in ("admin","analyst")]
        db.add_all(users); db.commit()
        admin, analyst=({"Authorization":f"Bearer {create_access_token(u)}"} for u in users)
        with TestClient(app) as api:
            assert api.get("/admin/backups").status_code==401
            assert api.get("/admin/backups",headers=analyst).status_code==403
            assert api.post("/admin/backups",headers=analyst,json={"backup_type":"FULL"}).status_code==403
            assert api.post("/admin/backups",headers=admin,json={"backup_type":"FULL","path":"/etc"}).status_code==422
            result=api.post("/admin/backups",headers=admin,json={"backup_type":"FULL"})
            assert result.status_code==202,result.text
            row=result.json()
            assert row["status"]=="QUEUED" and row["pending_action"]=="BACKUP"
            assert api.post("/admin/backups",headers=admin,json={"backup_type":"FULL"}).status_code==409
            assert any(r["id"]==row["id"] for r in api.get("/admin/backups",headers=admin).json())
    finally:
        app.dependency_overrides.clear();db.close();tx.rollback();conn.close()
