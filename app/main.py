from fastapi import FastAPI, HTTPException
from redis import Redis
from sqlalchemy import text
from app.config import settings
from app.database import engine
from app.auth import router as auth_router
from app.admin_users import router as admin_users_router
from app.audit_api import router as audit_router
from app.backup_api import router as backup_router
from app.catalog import router as catalog_router
from app.profiles import router as profiles_router
from app.evaluations_api import router as evaluations_router
from app.ecology_api import router as ecology_router
from app.retention_api import router as retention_router
import app.audit  # noqa: F401 - register SQLAlchemy audit listeners
from app.requirements_workflow import router as requirements_workflow_router

app = FastAPI(title="DBMS Choice", version="0.5.0")
app.include_router(auth_router)
app.include_router(admin_users_router)
app.include_router(audit_router)
app.include_router(backup_router)
app.include_router(catalog_router)
app.include_router(profiles_router)
app.include_router(evaluations_router)
app.include_router(ecology_router)
app.include_router(retention_router)
app.include_router(requirements_workflow_router)


@app.get("/")
def index():
    return {"service": "DBMS Choice", "docs": "/docs"}


@app.get("/health")
def health():
    status = {"database": "error", "redis": "error"}
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        status["database"] = "ok"
    except Exception:
        pass
    try:
        with Redis.from_url(settings.redis_url, socket_connect_timeout=2, socket_timeout=2) as client:
            client.ping()
        status["redis"] = "ok"
    except Exception:
        pass
    if "error" in status.values():
        raise HTTPException(status_code=503, detail=status)
    return {"status": "ok", **status}
