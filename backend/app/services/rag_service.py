from typing import Any

from app.core.config import get_settings
from app.core.exceptions import NotFoundError, PrivacyViolationError
from app.engines.retrieval import RetrievalCandidate, SearchMode, hybrid_retrieve
from app.engines.vector_store import VectorStore, get_vector_store
from app.models.core import User, Vault
from app.models.knowledge import Note
from app.models.workspace import Conversation, Message
from app.providers.base import EmbeddingProvider, LLMProvider
from app.providers.embedding import get_embedding_provider
from app.providers.llm import ExtractiveLocalLLMProvider, get_llm_provider
from app.schemas.rag import (
    AskResponse,
    CitationItem,
    SearchFilters,
    SearchHitResponse,
    SearchResponse,
)
from app.services.workspace_service import get_user_note_or_404, get_user_vault_or_404
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

_SYSTEM_PROMPT = (
    "You are NEXUS AI, a grounded personal knowledge assistant. "
    "Answer strictly from the provided vault sources [S1], [S2], etc. "
    "Cite supporting sources inline like [S1]. Never invent facts or note names. "
    "If evidence is insufficient, state that clearly."
)


def _filters_to_dict(filters: SearchFilters | None) -> dict[str, Any] | None:
    if filters is None:
        return None
    data = filters.model_dump(exclude_none=True)
    return data if data else None


async def search_vault(
    db: AsyncSession,
    user: User,
    vault_id: str,
    query: str,
    mode: SearchMode = "hybrid",
    top_k: int = 8,
    filters: SearchFilters | None = None,
    expand_context: bool = True,
    embedding_provider: EmbeddingProvider | None = None,
    vector_store: VectorStore | None = None,
) -> SearchResponse:
    await get_user_vault_or_404(db, vault_id, user)
    settings = get_settings()
    embedder = embedding_provider or get_embedding_provider(settings)
    store = vector_store or get_vector_store(settings)

    plan, ranked = await hybrid_retrieve(
        db=db,
        vault_id=vault_id,
        query=query,
        embedding_provider=embedder,
        vector_store=store,
        mode=mode,
        top_k=top_k,
        filters=_filters_to_dict(filters),
        expand_context=expand_context,
    )
    return SearchResponse(
        original_query=plan.original_query,
        rewritten_query=plan.rewritten_query,
        mode=mode,
        total_hits=len(ranked),
        hits=[
            SearchHitResponse(
                chunk_id=c.chunk_id,
                note_id=c.note_id,
                relative_path=c.relative_path,
                title=c.title,
                heading_hierarchy=c.heading_hierarchy,
                content=c.content,
                source_type=c.source_type,
                tags=c.tags,
                vector_score=c.vector_score,
                keyword_score=c.keyword_score,
                rrf_score=c.rrf_score,
                rerank_score=c.rerank_score,
                matched_by=c.matched_by,
            )
            for c in ranked
        ],
    )


async def create_conversation(
    db: AsyncSession,
    user: User,
    vault_id: str,
    title: str,
    context_note_id: str | None = None,
) -> Conversation:
    await get_user_vault_or_404(db, vault_id, user)
    if context_note_id is not None:
        note = await get_user_note_or_404(db, context_note_id, user)
        if note.vault_id != vault_id:
            raise NotFoundError("Note in vault", context_note_id)
    conv = Conversation(
        vault_id=vault_id,
        user_id=user.id,
        title=title,
        context_note_id=context_note_id,
    )
    db.add(conv)
    await db.flush()
    return conv


async def list_conversations(
    db: AsyncSession, user: User, vault_id: str | None = None
) -> list[Conversation]:
    stmt = (
        select(Conversation)
        .join(Vault, Conversation.vault_id == Vault.id)
        .where(Conversation.user_id == user.id, Vault.owner_id == user.id)
    )
    if vault_id:
        stmt = stmt.where(Conversation.vault_id == vault_id)
    result = await db.execute(stmt.order_by(Conversation.updated_at.desc()))
    return list(result.scalars().all())


async def get_user_conversation_or_404(
    db: AsyncSession, conversation_id: str, user: User
) -> Conversation:
    result = await db.execute(
        select(Conversation)
        .join(Vault, Conversation.vault_id == Vault.id)
        .where(
            Conversation.id == conversation_id,
            Conversation.user_id == user.id,
            Vault.owner_id == user.id,
        )
    )
    conv = result.scalar_one_or_none()
    if conv is None:
        raise NotFoundError("Conversation", conversation_id)
    return conv


async def list_messages(db: AsyncSession, user: User, conversation_id: str) -> list[Message]:
    conv = await get_user_conversation_or_404(db, conversation_id, user)
    result = await db.execute(
        select(Message)
        .where(Message.conversation_id == conv.id)
        .order_by(Message.created_at.asc())
    )
    return list(result.scalars().all())


async def _verify_citations(
    db: AsyncSession, vault_id: str, candidates: list[RetrievalCandidate]
) -> list[CitationItem]:
    if not candidates:
        return []
    note_ids = {c.note_id for c in candidates}
    existing_ids = set(
        (
            await db.execute(
                select(Note.id).where(
                    Note.vault_id == vault_id,
                    Note.id.in_(note_ids),
                    Note.status == "active",
                )
            )
        )
        .scalars()
        .all()
    )
    citations: list[CitationItem] = []
    for cand in candidates:
        if cand.note_id not in existing_ids:
            continue
        excerpt = cand.content.strip()[:280]
        citations.append(
            CitationItem(
                label=f"S{len(citations) + 1}",
                note_id=cand.note_id,
                chunk_id=cand.chunk_id,
                relative_path=cand.relative_path,
                title=cand.title,
                heading_hierarchy=cand.heading_hierarchy,
                excerpt=excerpt,
                score=cand.rerank_score,
            )
        )
    return citations


def _assemble_context_prompt(question: str, citations: list[CitationItem], candidates: list[RetrievalCandidate]) -> str:
    by_chunk = {c.chunk_id: c for c in candidates}
    parts: list[str] = []
    token_budget = 2800
    used_tokens = 0
    for cit in citations:
        cand = by_chunk.get(cit.chunk_id)
        text = cand.expanded_context if cand else cit.excerpt
        est_tokens = max(1, len(text.split()))
        if used_tokens + est_tokens > token_budget and parts:
            break
        used_tokens += est_tokens
        header = f"[{cit.label}] {cit.relative_path}"
        if cit.heading_hierarchy:
            header += f" ({cit.heading_hierarchy})"
        parts.append(f"{header}\n{text}")
    context = "\n\n".join(parts)
    return f"SOURCES:\n{context}\n\nQUESTION: {question}"


async def ask_question(
    db: AsyncSession,
    user: User,
    conversation_id: str,
    question: str,
    mode: SearchMode = "hybrid",
    top_k: int = 5,
    filters: SearchFilters | None = None,
    min_evidence_score: float = 0.18,
    embedding_provider: EmbeddingProvider | None = None,
    vector_store: VectorStore | None = None,
    llm_provider: LLMProvider | None = None,
) -> AskResponse:
    conv = await get_user_conversation_or_404(db, conversation_id, user)
    settings = get_settings()
    embedder = embedding_provider or get_embedding_provider(settings)
    store = vector_store or get_vector_store(settings)

    # Pull recent user messages for follow-up query rewriting
    prev_user_msgs = (
        await db.execute(
            select(Message.content)
            .where(Message.conversation_id == conv.id, Message.role == "user")
            .order_by(Message.created_at.desc())
            .limit(4)
        )
    ).scalars().all()
    history_context = list(reversed(prev_user_msgs))

    # Persist user message
    user_msg = Message(
        conversation_id=conv.id,
        role="user",
        content=question,
        citations_json=[],
        metadata_json={"mode": mode},
    )
    db.add(user_msg)
    await db.flush()

    filter_dict = _filters_to_dict(filters) or {}
    if conv.context_note_id and "note_id" not in filter_dict:
        filter_dict["note_id"] = conv.context_note_id
    effective_filters = filter_dict if filter_dict else None

    plan, ranked = await hybrid_retrieve(
        db=db,
        vault_id=conv.vault_id,
        query=question,
        embedding_provider=embedder,
        vector_store=store,
        mode=mode,
        top_k=top_k,
        filters=effective_filters,
        conversation_context=history_context,
    )

    best_score = ranked[0].rerank_score if ranked else 0.0
    citations = (
        await _verify_citations(db, conv.vault_id, ranked)
        if ranked and best_score >= min_evidence_score
        else []
    )
    if not ranked or best_score < min_evidence_score or not citations:
        answer = (
            "Insufficient evidence in your vault to answer this question reliably. "
            "Try indexing more relevant notes or broadening your query."
        )
        assistant_msg = Message(
            conversation_id=conv.id,
            role="assistant",
            content=answer,
            citations_json=[],
            metadata_json={
                "sufficient_evidence": False,
                "best_score": best_score,
                "rewritten_query": plan.rewritten_query,
                "model_used": "none",
                "fallback_used": False,
            },
        )
        db.add(assistant_msg)
        await db.flush()
        return AskResponse(
            conversation_id=conv.id,
            message_id=assistant_msg.id,
            answer=answer,
            sufficient_evidence=False,
            citations=[],
            retrieved_facts_note="No retrieved vault facts met the minimum evidence threshold.",
            suggestions=[
                "Add or reindex notes covering this topic.",
                "Try keyword or hybrid search with broader terms.",
            ],
            rewritten_query=plan.rewritten_query,
            model_used="none",
            fallback_used=False,
        )

    prompt = _assemble_context_prompt(question, citations, ranked)

    fallback_used = False
    model_used = "extractive_local"
    try:
        llm = llm_provider or get_llm_provider(settings)
        model_used = llm.model_name
        answer = await llm.generate(prompt=prompt, system_prompt=_SYSTEM_PROMPT)
        if not answer.strip():
            raise RuntimeError("Empty LLM response")
    except PrivacyViolationError:
        raise
    except Exception:
        fallback_llm = ExtractiveLocalLLMProvider()
        answer = await fallback_llm.generate(prompt=prompt, system_prompt=_SYSTEM_PROMPT)
        model_used = fallback_llm.model_name
        fallback_used = True

    assistant_msg = Message(
        conversation_id=conv.id,
        role="assistant",
        content=answer,
        citations_json=[c.model_dump() for c in citations],
        metadata_json={
            "sufficient_evidence": True,
            "best_score": best_score,
            "rewritten_query": plan.rewritten_query,
            "model_used": model_used,
            "fallback_used": fallback_used,
        },
    )
    db.add(assistant_msg)
    await db.flush()

    suggestions = [
        f"Review related sections in '{citations[0].title}'."
        if citations
        else "Explore related notes in the knowledge graph."
    ]

    return AskResponse(
        conversation_id=conv.id,
        message_id=assistant_msg.id,
        answer=answer,
        sufficient_evidence=True,
        citations=citations,
        retrieved_facts_note="Answer synthesized strictly from cited vault sources; suggestions are listed separately.",
        suggestions=suggestions,
        rewritten_query=plan.rewritten_query,
        model_used=model_used,
        fallback_used=fallback_used,
    )
