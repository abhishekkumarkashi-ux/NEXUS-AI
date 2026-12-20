from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.core import User
from app.models.memory import Memory, MemoryReview
from app.schemas.memory import (
    MemoryCategory,
    MemoryCreate,
    MemoryDetailResponse,
    MemoryExtractionResponse,
    MemoryResponse,
    MemoryReviewResolveRequest,
    MemoryReviewResponse,
    MemoryStatus,
    MemorySweepResponse,
    MemoryUpdate,
)
from app.services import memory_service

router = APIRouter(prefix="/memories", tags=["Adaptive Memory"])


@router.get("", response_model=list[MemoryResponse])
async def list_memories(
    vault_id: str | None = None,
    category: MemoryCategory | None = None,
    status_filter: MemoryStatus | None = None,
    project_id: str | None = None,
    is_pinned: bool | None = None,
    min_score: float | None = Query(default=None, ge=0.0, le=1.0),
    query: str | None = Query(default=None, max_length=1000),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[Memory]:
    return await memory_service.list_memories(
        db,
        current_user,
        vault_id=vault_id,
        category=category,
        status=status_filter,
        project_id=project_id,
        is_pinned=is_pinned,
        min_score=min_score,
        query=query,
    )


@router.post("", response_model=MemoryResponse, status_code=status.HTTP_201_CREATED)
async def create_memory(
    payload: MemoryCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Memory:
    return await memory_service.create_memory(
        db,
        user=current_user,
        vault_id=payload.vault_id,
        project_id=payload.project_id,
        category=payload.category,
        title=payload.title,
        content=payload.content,
        summary=payload.summary,
        importance=payload.importance,
        confidence=payload.confidence,
        source_reliability=payload.source_reliability,
        is_pinned=payload.is_pinned,
        tags_json=payload.tags_json,
        source_note_id=payload.source_note_id,
        source_excerpt=payload.source_excerpt,
    )


@router.post("/extract/{note_id}", response_model=MemoryExtractionResponse)
async def extract_memories(
    note_id: str,
    project_id: str | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MemoryExtractionResponse:
    return await memory_service.extract_memories_from_note(
        db, current_user, note_id, project_id=project_id
    )


@router.post("/sweep/{vault_id}", response_model=MemorySweepResponse)
async def sweep_memories(
    vault_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MemorySweepResponse:
    return await memory_service.run_decay_and_review_sweep(db, current_user, vault_id)


@router.get("/reviews/pending", response_model=list[MemoryReviewResponse])
async def pending_reviews(
    vault_id: str | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[MemoryReview]:
    return await memory_service.list_pending_reviews(db, current_user, vault_id=vault_id)


@router.post("/reviews/{review_id}/resolve", response_model=MemoryReviewResponse)
async def resolve_review(
    review_id: str,
    payload: MemoryReviewResolveRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MemoryReview:
    return await memory_service.resolve_review(db, current_user, review_id, payload)


@router.get("/{memory_id}", response_model=MemoryDetailResponse)
async def get_memory(
    memory_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MemoryDetailResponse:
    return await memory_service.get_memory_detail(db, current_user, memory_id)


@router.get("/{memory_id}/history", response_model=list[MemoryResponse])
async def get_memory_history(
    memory_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[Memory]:
    return await memory_service.get_memory_history(db, current_user, memory_id)


@router.patch("/{memory_id}", response_model=MemoryResponse)
async def update_memory(
    memory_id: str,
    payload: MemoryUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Memory:
    return await memory_service.update_memory(
        db, current_user, memory_id, payload.model_dump(exclude_unset=True)
    )


@router.post("/{memory_id}/reinforce", response_model=MemoryResponse)
async def reinforce_memory(
    memory_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Memory:
    return await memory_service.reinforce_memory(db, current_user, memory_id)
