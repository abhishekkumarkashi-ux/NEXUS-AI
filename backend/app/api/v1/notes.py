from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.core import User
from app.models.knowledge import Note
from app.schemas.workspace import NoteCreate, NoteResponse, NoteUpdate
from app.services import workspace_service

router = APIRouter(prefix="/notes", tags=["Notes"])


@router.get("", response_model=list[NoteResponse])
async def list_notes(
    vault_id: str | None = None,
    status_filter: str = "active",
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[Note]:
    return await workspace_service.list_notes(
        db, current_user, vault_id=vault_id, status=status_filter
    )


@router.post("", response_model=NoteResponse, status_code=status.HTTP_201_CREATED)
async def create_note(
    payload: NoteCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Note:
    try:
        return await workspace_service.create_note(
            db,
            user=current_user,
            vault_id=payload.vault_id,
            relative_path=payload.relative_path,
            title=payload.title,
            content=payload.content,
            frontmatter_json=payload.frontmatter_json,
            tags_json=payload.tags_json,
            source_type=payload.source_type,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("/{note_id}", response_model=NoteResponse)
async def get_note(
    note_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Note:
    return await workspace_service.get_user_note_or_404(db, note_id, current_user)


@router.patch("/{note_id}", response_model=NoteResponse)
async def update_note(
    note_id: str,
    payload: NoteUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Note:
    note = await workspace_service.get_user_note_or_404(db, note_id, current_user)
    return await workspace_service.update_note(
        db,
        note,
        title=payload.title,
        content=payload.content,
        frontmatter_json=payload.frontmatter_json,
        tags_json=payload.tags_json,
        change_summary=payload.change_summary,
    )


@router.delete("/{note_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_note(
    note_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    note = await workspace_service.get_user_note_or_404(db, note_id, current_user)
    await workspace_service.soft_delete_note(db, note, current_user)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
