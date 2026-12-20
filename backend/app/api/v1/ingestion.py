from fastapi import APIRouter, Depends, File, Form, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.core import User
from app.models.knowledge import Chunk
from app.schemas.ingestion import (
    ChunkResponse,
    IngestionResultResponse,
    TextIngestRequest,
    VaultReindexResponse,
)
from app.services import ingestion_service, workspace_service

router = APIRouter(tags=["Ingestion"])


@router.post("/notes/ingest/text", response_model=IngestionResultResponse)
async def ingest_text(
    payload: TextIngestRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> IngestionResultResponse:
    return await ingestion_service.ingest_text(
        db,
        user=current_user,
        vault_id=payload.vault_id,
        relative_path=payload.relative_path,
        title=payload.title,
        content=payload.content,
        source_type=payload.source_type,
        tags=payload.tags_json,
        force_reindex=payload.force_reindex,
    )


@router.post("/notes/ingest/file", response_model=IngestionResultResponse)
async def ingest_file(
    vault_id: str = Form(...),
    folder: str = Form("Imports"),
    force_reindex: bool = Form(False),
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> IngestionResultResponse:
    # Bound read size to prevent unbounded memory consumption on oversized uploads
    raw = await file.read(ingestion_service.MAX_UPLOAD_BYTES + 1)
    filename = file.filename or "uploaded.txt"
    return await ingestion_service.ingest_file(
        db,
        user=current_user,
        vault_id=vault_id,
        filename=filename,
        raw_bytes=raw,
        folder=folder,
        force_reindex=force_reindex,
    )


@router.post("/notes/{note_id}/reindex", response_model=IngestionResultResponse)
async def reindex_note(
    note_id: str,
    force: bool = False,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> IngestionResultResponse:
    note = await workspace_service.get_user_note_or_404(db, note_id, current_user)
    return await ingestion_service.index_note(db, current_user, note, force=force)


@router.get("/notes/{note_id}/chunks", response_model=list[ChunkResponse])
async def get_note_chunks(
    note_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[Chunk]:
    return await ingestion_service.list_note_chunks(db, current_user, note_id)


@router.post("/vaults/{vault_id}/ingest/reindex-all", response_model=VaultReindexResponse)
async def reindex_vault(
    vault_id: str,
    force: bool = False,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> VaultReindexResponse:
    return await ingestion_service.reindex_vault(db, current_user, vault_id, force=force)
