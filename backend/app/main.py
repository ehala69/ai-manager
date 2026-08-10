from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import auth, dashboard, health
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.db import models  # noqa: F401


def create_app() -> FastAPI:
    configure_logging()
    settings = get_settings()
    app = FastAPI(title="AI Manager API", version="0.1.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(dashboard.router)
    return app


app = create_app()
