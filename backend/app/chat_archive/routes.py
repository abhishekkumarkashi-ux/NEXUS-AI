from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.chat_archive import service
from app.chat_archive.history import summarize
from app.chat_archive.schemas import (
    ChatAckRequest,
    ChatAckResponse,
    ChatArchiveStatusResponse,
    ChatCaptureRequest,
    ChatCaptureResponse,
    ImportExportResponse,
    PendingArchiveItemResponse,
    PlatformId,
    PlatformInfoResponse,
)
from app.chat_archive.security import MAX_IMPORT_BYTES
from app.db.session import get_db
from app.models.core import User
from app.services.workspace_service import get_user_vault_or_404

router = APIRouter(prefix="/chat-archive", tags=["Chat Archive"])


@router.get("/summary")
async def history_summary(
    vault_id: str,
    query: str = Query(default="", max_length=4000),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    await get_user_vault_or_404(db, vault_id, current_user)
    return {"summary": await summarize(db, current_user.id, vault_id, query)}


@router.post("/capture", response_model=ChatCaptureResponse)
async def capture_conversation(
    payload: ChatCaptureRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ChatCaptureResponse:
    result = await service.capture_conversation(db, current_user, payload)
    if payload.request_reply and payload.capture_status == "complete" and result.status != "unchanged":
        result.conversation_id = await service.reply_to_capture(db, current_user, payload, result)
    return result


@router.get("/pending", response_model=list[PendingArchiveItemResponse])
async def get_pending(
    vault_id: str,
    limit: int = Query(default=20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[PendingArchiveItemResponse]:
    return await service.get_pending_items(db, current_user, vault_id, limit=limit)


@router.post("/ack", response_model=ChatAckResponse)
async def ack_delivery(
    payload: ChatAckRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ChatAckResponse:
    return await service.acknowledge_delivery(db, current_user, payload)


@router.get("/status", response_model=ChatArchiveStatusResponse)
async def get_status(
    vault_id: str,
    platform: PlatformId | None = None,
    query: str | None = Query(default=None, max_length=200),
    delivery_status: str | None = None,
    sort_by: str = Query(default="updated_at", pattern="^(updated_at|captured_at)$"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ChatArchiveStatusResponse:
    return await service.get_status(
        db,
        current_user,
        vault_id,
        platform=platform,
        query=query,
        delivery_status=delivery_status,
        sort_by=sort_by,
    )


@router.get("/platforms", response_model=list[PlatformInfoResponse])
async def list_platforms(_: User = Depends(get_current_user)) -> list[PlatformInfoResponse]:
    return service.list_supported_platforms()


@router.post("/retry/{item_id}", response_model=ChatAckResponse)
async def retry_archive(
    item_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ChatAckResponse:
    return await service.retry_item(db, current_user, item_id)


@router.delete("/{item_id}")
async def delete_archive(
    item_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    return await service.delete_item(db, current_user, item_id)


@router.post("/import", response_model=ImportExportResponse)
async def import_export(
    vault_id: str = Form(...),
    platform_hint: PlatformId = Form("chatgpt"),
    commit: bool = Form(False),
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ImportExportResponse:
    raw = await file.read(MAX_IMPORT_BYTES + 1)
    return await service.import_export_file(
        db,
        current_user,
        vault_id=vault_id,
        filename=file.filename or "export.json",
        raw_bytes=raw,
        platform_hint=platform_hint,
        commit=commit,
    )
