from typing import Any

from fastapi import APIRouter, Depends

from app.api.deps import get_current_user
from app.core.config import get_settings
from app.models.core import User

router = APIRouter(prefix="/system", tags=["System"])


@router.get("/status")
async def system_status(_: User = Depends(get_current_user)) -> dict[str, Any]:
    settings = get_settings()
    # Explicitly exclude secrets (secret_key, api_key, database credentials)
    return {
        "app_name": settings.app_name,
        "version": settings.app_version,
        "environment": settings.app_env,
        "privacy_mode": settings.privacy_mode,
        "llm_provider": settings.llm_provider,
        "llm_model": settings.llm_model,
        "embedding_provider": settings.embedding_provider,
        "embedding_model": settings.embedding_model,
        "embedding_dimension": settings.embedding_dimension,
        "qdrant_mode": settings.qdrant_mode,
        "chunk_size_tokens": settings.chunk_size_tokens,
        "chunk_overlap_tokens": settings.chunk_overlap_tokens,
        "memory_review_days": settings.memory_review_days,
        "host": settings.host,
        "port": settings.port,
    }
