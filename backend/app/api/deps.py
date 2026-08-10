from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.core.security import require_role
from app.db.session import get_db


def db_session(db: Session = Depends(get_db)) -> Session:
    return db


def current_user(request: Request) -> dict:
    return require_role(request, {"admin", "manager", "viewer"})


def manager_user(request: Request) -> dict:
    return require_role(request, {"admin", "manager"})


def admin_user(request: Request) -> dict:
    return require_role(request, {"admin"})
