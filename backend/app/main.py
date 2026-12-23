from contextlib import asynccontextmanager
from typing import Any

from fastapi import Depends, FastAPI, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.router import api_router
from app.core.config import get_settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import configure_logging
from app.core.middleware import RateLimitMiddleware, SecurityHeadersMiddleware
from app.db.session import get_db


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings = get_settings()
    configure_logging(settings.log_level)
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description="Adaptive Personal Knowledge Operating System API",
        docs_url="/docs",
        redoc_url="/redoc",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(RateLimitMiddleware)

    register_exception_handlers(app)
    app.include_router(api_router, prefix=settings.api_v1_prefix)

    @app.get("/health", tags=["Health"])
    async def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "app": settings.app_name,
            "version": settings.app_version,
            "env": settings.app_env,
        }

    async def _check_readiness(db: AsyncSession) -> JSONResponse:
        try:
            await db.execute(text("SELECT 1"))
            await db.execute(text("SELECT 1 FROM users LIMIT 1"))
            await db.execute(text("SELECT history_json FROM chat_archive_items LIMIT 1"))
            return JSONResponse(
                status_code=status.HTTP_200_OK,
                content={
                    "status": "ready",
                    "database": "connected",
                    "schema": "initialized",
                    "app": settings.app_name,
                    "privacy_mode": settings.privacy_mode,
                },
            )
        except Exception:
            return JSONResponse(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                content={
                    "status": "not_ready",
                    "database": "unavailable",
                    "app": settings.app_name,
                },
            )

    @app.get("/health/ready", tags=["Health"])
    async def health_ready(db: AsyncSession = Depends(get_db)) -> JSONResponse:
        return await _check_readiness(db)

    @app.get("/readyz", tags=["Health"])
    async def readyz(db: AsyncSession = Depends(get_db)) -> JSONResponse:
        return await _check_readiness(db)

    return app


app = create_app()
