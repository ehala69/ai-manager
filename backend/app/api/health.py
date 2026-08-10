from fastapi import APIRouter
from sqlalchemy import text

from app.db.session import SessionLocal
from app.schemas import HealthOut
from app.services.queue import queue_service

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthOut)
def health() -> dict:
    checks = {"database": False, "redis": False}
    try:
        with SessionLocal() as db:
            db.execute(text("select 1"))
            checks["database"] = True
    except Exception:
        checks["database"] = False
    checks["redis"] = queue_service.ping()
    status = "ok" if checks["database"] else "degraded"
    return {"status": status, "checks": checks}
