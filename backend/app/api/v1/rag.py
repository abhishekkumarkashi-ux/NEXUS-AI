from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.core import User
from app.models.workspace import Conversation, Message
from app.schemas.rag import (
    AskRequest,
    AskResponse,
    ConversationCreate,
    ConversationResponse,
    MessageResponse,
    SearchRequest,
    SearchResponse,
)
from app.services import rag_service

router = APIRouter(tags=["Search & RAG"])


@router.post("/search", response_model=SearchResponse)
async def search(
    payload: SearchRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> SearchResponse:
    return await rag_service.search_vault(
        db,
        user=current_user,
        vault_id=payload.vault_id,
        query=payload.query,
        mode=payload.mode,
        top_k=payload.top_k,
        filters=payload.filters,
        expand_context=payload.expand_context,
    )


@router.post(
    "/chat/conversations",
    response_model=ConversationResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_conversation(
    payload: ConversationCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Conversation:
    return await rag_service.create_conversation(
        db,
        user=current_user,
        vault_id=payload.vault_id,
        title=payload.title,
        context_note_id=payload.context_note_id,
    )


@router.get("/chat/conversations", response_model=list[ConversationResponse])
async def list_conversations(
    vault_id: str | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[Conversation]:
    return await rag_service.list_conversations(db, current_user, vault_id=vault_id)


@router.get(
    "/chat/conversations/{conversation_id}/messages",
    response_model=list[MessageResponse],
)
async def get_messages(
    conversation_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[Message]:
    return await rag_service.list_messages(db, current_user, conversation_id)


@router.post(
    "/chat/conversations/{conversation_id}/ask",
    response_model=AskResponse,
)
async def ask(
    conversation_id: str,
    payload: AskRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AskResponse:
    return await rag_service.ask_question(
        db,
        user=current_user,
        conversation_id=conversation_id,
        question=payload.question,
        mode=payload.mode,
        top_k=payload.top_k,
        filters=payload.filters,
        min_evidence_score=payload.min_evidence_score,
        use_history=payload.use_history,
    )
