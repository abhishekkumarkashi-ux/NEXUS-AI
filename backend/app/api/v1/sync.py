from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.core import User
from app.schemas.sync import (
    SidebarSuggestionItem,
    SyncBatchRequest,
    SyncBatchResponse,
    SyncEventRequest,
    SyncEventResponse,
    SyncStatusResponse,
)
from app.services import sync_service

router = APIRouter(prefix="/vaults/{vault_id}", tags=["Sync"])


@router.post("/sync/event", response_model=SyncEventResponse)
async def sync_event(
    vault_id: str,
    payload: SyncEventRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> SyncEventResponse:
    return await sync_service.process_sync_event(db, current_user, vault_id, payload)


@router.post("/sync/batch", response_model=SyncBatchResponse)
async def sync_batch(
    vault_id: str,
    payload: SyncBatchRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> SyncBatchResponse:
    return await sync_service.process_sync_batch(db, current_user, vault_id, payload.events)


@router.get("/sync/status", response_model=SyncStatusResponse)
async def sync_status(
    vault_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> SyncStatusResponse:
    return await sync_service.get_sync_status(db, current_user, vault_id)


@router.get("/suggestions", response_model=list[SidebarSuggestionItem])
async def get_sidebar_suggestions(
    vault_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[SidebarSuggestionItem]:
    return await sync_service.list_sidebar_suggestions(db, current_user, vault_id)
