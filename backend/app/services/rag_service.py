import logging
import re
from typing import Any

from app.chat_archive.generation import synthesize
from app.chat_archive.history import summarize
from app.core.config import get_settings
from app.core.exceptions import NotFoundError
from app.db.base import utc_now
from app.engines.answer_engine import ExtractiveAnswerEngine, serialize_evidence_units
from app.engines.retrieval import RetrievalCandidate, SearchMode, hybrid_retrieve
from app.engines.vector_store import VectorStore, get_vector_store
from app.models.core import User, Vault
from app.models.knowledge import Note
from app.models.workspace import Conversation, Message
from app.providers.base import EmbeddingProvider
from app.providers.embedding import get_embedding_provider
from app.schemas.rag import (
    AskResponse,
    CitationItem,
    EvidenceSentenceItem,
    RetrievalMeta,
    SearchFilters,
    SearchHitResponse,
    SearchResponse,
    SubquestionCoverageItem,
)
from app.services.workspace_service import get_user_note_or_404, get_user_vault_or_404
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger("nexus.rag.service")


def _filters_to_dict(filters: SearchFilters | None) -> dict[str, Any] | None:
    if filters is None:
        return None
    data = filters.model_dump(exclude_none=True)
    return data if data else None


def _build_retrieval_meta(mode: SearchMode) -> RetrievalMeta:
    return RetrievalMeta(
        vector_search=mode in ("hybrid", "vector"),
        keyword_search=mode in ("hybrid", "keyword"),
        fusion="rrf" if mode == "hybrid" else mode,
        mode=mode,
    )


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
    answer_engine: ExtractiveAnswerEngine | None = None,
    use_history: bool = False,
    source_turn: int | None = None,
    source_archive: str | None = None,
) -> AskResponse:
    conv = await get_user_conversation_or_404(db, conversation_id, user)
    settings = get_settings()
    embedder = embedding_provider or get_embedding_provider(settings)
    store = vector_store or get_vector_store(settings)
    engine = answer_engine or ExtractiveAnswerEngine()
    retrieval_meta = _build_retrieval_meta(mode)

    # Pull recent user messages BEFORE persisting current turn for explicit follow-up detection
    prev_user_msgs = (
        await db.execute(
            select(Message.content)
            .where(Message.conversation_id == conv.id, Message.role == "user")
            .order_by(Message.created_at.desc())
            .limit(4)
        )
    ).scalars().all()
    history_context = list(reversed(prev_user_msgs))

    summary = ""
    if use_history and not conv.context_note_id and not _filters_to_dict(filters):
        summary = await summarize(db, user.id, conv.vault_id, question, source_archive)
        # An explicit continuation in a new thread can refer to the last saved topic.
        if not history_context and summary and re.search(
            r"\b(continue|resume|pick up|left off|previous chat|last time)\b", question, re.I
        ):
            first = summary.splitlines()[0].partition("You: ")[2].partition("Assistant:")[0].strip()
            if first and settings.embedding_provider == "local_hash":
                history_context = [first]
    conv.updated_at = utc_now()

    # Persist user message
    user_msg = Message(
        conversation_id=conv.id,
        role="user",
        content=question,
        citations_json=[],
        metadata_json={"mode": mode, "turn": source_turn},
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
    verified_labels_by_chunk = {cit.chunk_id: cit.label for cit in citations}
    verified_candidates = [c for c in ranked if c.chunk_id in verified_labels_by_chunk]

    result = engine.build_answer(
        question=question,
        rewritten_query=plan.rewritten_query,
        candidates=verified_candidates,
        citation_labels_by_chunk=verified_labels_by_chunk,
    )

    if not result.sufficient_evidence:
        citations = []

    serialized_evidence = serialize_evidence_units(result.evidence)
    coverage_items = [
        SubquestionCoverageItem(
            subquestion=c.subquestion,
            covered=c.covered,
            citation_labels=c.citation_labels,
            best_overlap=c.best_overlap,
        )
        for c in result.subquestion_coverage
    ]

    logger.info(
        "rag.ask_decision",
        extra={
            "extra_data": {
                "conversation_id": conv.id,
                "vault_id": conv.vault_id,
                "mode": mode,
                "followup_context_used": plan.followup_context_used,
                "embedding_provider": embedder.model_name,
                "embedding_dimension": getattr(embedder, "dimension", None),
                "retrieved_count": len(ranked),
                "best_score": best_score,
                "min_evidence_score": min_evidence_score,
                "sufficient_evidence": result.sufficient_evidence,
                "answer_mode": result.answer_mode,
                "answer_engine": result.answer_engine,
                "citations": [
                    {"label": c.label, "title": c.title, "chunk_id": c.chunk_id, "score": c.score}
                    for c in citations
                ],
                "evidence_count": len(result.evidence),
            }
        },
    )

    answer = result.answer
    generated = ""
    if use_history and settings.chat_ollama_model and not conv.context_note_id and not effective_filters:
        generated = await synthesize(
            settings.chat_ollama_model, question, summary, result.answer if citations else ""
        )
    if generated:
        answer = generated + ("\n\nCited note extracts\n" + result.answer if citations else "")
    elif summary:
        recall = "Related chat history (unverified)\n" + summary
        answer = f"{answer}\n\n{recall}" if citations else recall

    assistant_msg = Message(
        conversation_id=conv.id,
        role="assistant",
        content=answer,
        citations_json=[c.model_dump() for c in citations],
        metadata_json={
            "sufficient_evidence": result.sufficient_evidence,
            "history_used": bool(summary),
            "generated": bool(generated),
            "best_score": best_score,
            "rewritten_query": plan.rewritten_query,
            "answer_mode": "local_ai" if generated else result.answer_mode,
            "answer_engine": "ollama" if generated else result.answer_engine,
            "retrieval": retrieval_meta.model_dump(),
            "evidence_count": len(result.evidence),
        },
    )
    db.add(assistant_msg)
    await db.flush()

    if result.sufficient_evidence:
        retrieved_note = (
            "Answer assembled deterministically from verified cited vault passages; "
            "no generative LLM was used."
        )
        suggestions = [
            f"Review related sections in '{citations[0].title}'."
            if citations
            else "Explore related notes in the knowledge graph."
        ]
    else:
        retrieved_note = result.explanation or (
            "No retrieved vault passages met the minimum evidence threshold."
        )
        suggestions = [
            "Add or reindex notes covering this topic.",
            "Try keyword or hybrid search with broader terms.",
        ]

    if generated:
        retrieved_note = "Local AI response. Citations apply to the attached note extracts only."
    elif summary and not citations:
        retrieved_note = "Unverified excerpts from saved chats."
    return AskResponse(
        conversation_id=conv.id,
        message_id=assistant_msg.id,
        answer=answer,
        history_summary=summary,
        generated=bool(generated),
        answer_mode="local_ai" if generated else "extractive",
        answer_engine="ollama" if generated else result.answer_engine,
        sufficient_evidence=result.sufficient_evidence,
        citations=citations,
        evidence=[EvidenceSentenceItem.model_validate(item) for item in serialized_evidence],
        subquestion_coverage=coverage_items,
        retrieval=retrieval_meta,
        retrieved_facts_note=retrieved_note,
        suggestions=suggestions,
        rewritten_query=plan.rewritten_query,
    )
