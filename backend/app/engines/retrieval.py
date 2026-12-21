import logging
import math
import re
from dataclasses import dataclass, field
from typing import Any, Literal

from rank_bm25 import BM25Okapi
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.engines.vector_store import VectorStore
from app.models.knowledge import Chunk, Note
from app.providers.base import EmbeddingProvider

logger = logging.getLogger("nexus.rag.retrieval")

SearchMode = Literal["hybrid", "vector", "keyword"]

_WORD_RE = re.compile(r"[a-zA-Z0-9_]+(?:\+\+|#)?")
_QUOTED_RE = re.compile(r'"([^"]+)"')
_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "can", "contain", "contains",
    "could", "describe", "did", "do", "does", "explain", "find", "for", "from",
    "give", "had", "has", "have", "help", "helps", "how", "in", "is", "it", "its",
    "list", "me", "my", "note", "notes", "of", "on", "or", "please", "say", "says",
    "should", "show", "tell", "that", "the", "this", "titled", "to", "use", "used",
    "what", "when", "where", "which", "who", "why", "will", "with", "would", "you",
    "about",
}
_FOLLOWUP_CUES = {
    "it", "its", "this", "that", "they", "them", "those", "these", "there",
    "more", "else", "also", "above", "previous", "same", "example", "examples",
    "detail", "details", "further", "elaborate", "expand", "summarize",
}


@dataclass
class QueryPlan:
    original_query: str
    rewritten_query: str
    embedding_query: str
    tokens: list[str]
    expanded_terms: list[str]
    exact_phrases: list[str]
    followup_context_used: bool = False


@dataclass
class RetrievalCandidate:
    chunk_id: str
    note_id: str
    relative_path: str
    title: str
    heading_hierarchy: str
    content: str
    source_type: str
    tags: list[str]
    chunk_index: int
    vector_score: float = 0.0
    keyword_score: float = 0.0
    rrf_score: float = 0.0
    rerank_score: float = 0.0
    expanded_context: str = ""
    matched_by: list[str] = field(default_factory=list)


def tokenize_for_search(text: str) -> list[str]:
    return [t.lower() for t in _WORD_RE.findall(text) if len(t) > 1]


def _is_followup_query(query: str, meaningful_tokens: list[str]) -> bool:
    """Only blend prior conversation turns when the current query has an explicit follow-up cue."""
    if not meaningful_tokens or len(meaningful_tokens) > 4:
        return False
    raw_tokens = set(tokenize_for_search(query))
    return bool(raw_tokens & _FOLLOWUP_CUES)


def build_query_plan(query: str, conversation_context: list[str] | None = None) -> QueryPlan:
    exact_phrases = [p.strip().lower() for p in _QUOTED_RE.findall(query) if p.strip()]
    raw_tokens = tokenize_for_search(query)
    meaningful = [t for t in raw_tokens if t not in _STOPWORDS]
    tokens = meaningful if meaningful else raw_tokens

    expanded: list[str] = list(tokens)
    seen = set(expanded)

    # Lightweight singularization only (avoid inventing bogus tokens like "titleds" / "frequencys")
    for tok in tokens:
        if len(tok) > 4 and tok.endswith("ies"):
            singular = tok[:-3] + "y"
            if singular not in seen:
                expanded.append(singular)
                seen.add(singular)
        elif len(tok) > 4 and tok.endswith("s") and not tok.endswith(("ss", "us", "is")):
            singular = tok[:-1]
            if singular not in seen:
                expanded.append(singular)
                seen.add(singular)

    # Follow-up query rewriting: ONLY blend previous user terms when the query contains
    # an explicit anaphoric/follow-up cue (so unrelated short questions stay independent!).
    followup_used = False
    context_terms: list[str] = []
    if conversation_context and _is_followup_query(query, tokens):
        ctx_text = " ".join(conversation_context[-2:])
        for tok in tokenize_for_search(ctx_text):
            if tok not in _STOPWORDS and tok not in seen and len(tok) > 2:
                context_terms.append(tok)
                expanded.append(tok)
                seen.add(tok)
                followup_used = True
                if len(context_terms) >= 6:
                    break

    embedding_parts = list(tokens) + context_terms
    embedding_query = " ".join(embedding_parts) if embedding_parts else query.strip()
    rewritten = " ".join(expanded) if expanded else query.strip()
    return QueryPlan(
        original_query=query,
        rewritten_query=rewritten,
        embedding_query=embedding_query,
        tokens=tokens,
        expanded_terms=expanded,
        exact_phrases=exact_phrases,
        followup_context_used=followup_used,
    )


def _passes_metadata_filter(note: Note, filters: dict[str, Any] | None) -> bool:
    if not filters:
        return True
    if "note_id" in filters and note.id != filters["note_id"]:
        return False
    if "source_type" in filters and note.source_type != filters["source_type"]:
        return False
    if "tags" in filters and filters["tags"]:
        note_tags = {str(t).lower() for t in (note.tags_json or [])}
        required = {str(t).lower() for t in filters["tags"]}
        if not required.issubset(note_tags):
            return False
    return True


def _bm25_keyword_search(
    rows: list[tuple[Chunk, Note]],
    query_terms: list[str],
    exact_phrases: list[str],
    limit: int,
) -> list[tuple[str, float]]:
    if not rows or not query_terms:
        return []

    corpus_tokens: list[list[str]] = []
    for chunk, note in rows:
        combined = f"{note.title} {chunk.heading_hierarchy} {chunk.content}"
        corpus_tokens.append(tokenize_for_search(combined))

    bm25 = BM25Okapi(corpus_tokens)
    raw_scores = bm25.get_scores(query_terms)

    # Fallback term-frequency score when corpus is tiny (BM25 IDF can be <= 0 on 1-2 docs)
    scored: list[tuple[str, float]] = []
    for idx, (chunk, note) in enumerate(rows):
        score = float(raw_scores[idx])
        doc_tokens = corpus_tokens[idx]
        doc_set = set(doc_tokens)
        tf_hits = sum(doc_tokens.count(t) for t in query_terms if t in doc_set)
        if tf_hits == 0:
            continue
        if score <= 0:
            score = math.log1p(tf_hits) * 0.5
        haystack = f"{note.title}\n{chunk.content}".lower()
        for phrase in exact_phrases:
            if phrase in haystack:
                score += 2.0
        scored.append((chunk.id, score))

    scored.sort(key=lambda item: item[1], reverse=True)
    if scored:
        max_s = scored[0][1]
        if max_s > 0:
            scored = [(cid, min(1.0, s / max_s)) for cid, s in scored]
    return scored[:limit]


async def hybrid_retrieve(
    db: AsyncSession,
    vault_id: str,
    query: str,
    embedding_provider: EmbeddingProvider,
    vector_store: VectorStore,
    mode: SearchMode = "hybrid",
    top_k: int = 8,
    filters: dict[str, Any] | None = None,
    conversation_context: list[str] | None = None,
    rrf_k: int = 60,
    expand_context: bool = True,
) -> tuple[QueryPlan, list[RetrievalCandidate]]:
    plan = build_query_plan(query, conversation_context=conversation_context)

    # Fetch active vault chunks & notes (soft-deleted notes strictly excluded!)
    rows = (
        await db.execute(
            select(Chunk, Note)
            .join(Note, Chunk.note_id == Note.id)
            .where(Chunk.vault_id == vault_id, Note.status == "active")
        )
    ).all()
    filtered_rows = [(c, n) for c, n in rows if _passes_metadata_filter(n, filters)]
    if not filtered_rows:
        return plan, []

    by_chunk_id: dict[str, tuple[Chunk, Note]] = {c.id: (c, n) for c, n in filtered_rows}
    by_vector_id: dict[str, tuple[Chunk, Note]] = {
        c.vector_id: (c, n) for c, n in filtered_rows if c.vector_id
    }
    by_note_and_idx: dict[tuple[str, int], Chunk] = {
        (c.note_id, c.chunk_index): c for c, _ in filtered_rows
    }

    fetch_limit = max(top_k * 3, 20)
    vector_ranked: list[tuple[str, float]] = []
    keyword_ranked: list[tuple[str, float]] = []

    if mode in ("hybrid", "vector"):
        q_vec = (await embedding_provider.embed_texts([plan.embedding_query]))[0]
        hits = vector_store.search(vault_id, q_vec, limit=fetch_limit, filters=filters)
        for hit in hits:
            pair = by_vector_id.get(hit.vector_id)
            if pair is not None and hit.score > 0:
                vector_ranked.append((pair[0].id, float(hit.score)))

    if mode in ("hybrid", "keyword"):
        keyword_ranked = _bm25_keyword_search(
            filtered_rows, plan.expanded_terms, plan.exact_phrases, limit=fetch_limit
        )

    # Reciprocal Rank Fusion (RRF)
    candidates: dict[str, RetrievalCandidate] = {}

    def ensure_candidate(chunk_id: str) -> RetrievalCandidate:
        if chunk_id not in candidates:
            chunk, note = by_chunk_id[chunk_id]
            candidates[chunk_id] = RetrievalCandidate(
                chunk_id=chunk.id,
                note_id=note.id,
                relative_path=note.relative_path,
                title=note.title,
                heading_hierarchy=chunk.heading_hierarchy,
                content=chunk.content,
                source_type=note.source_type,
                tags=list(note.tags_json or []),
                chunk_index=chunk.chunk_index,
            )
        return candidates[chunk_id]

    for rank, (cid, vscore) in enumerate(vector_ranked, start=1):
        cand = ensure_candidate(cid)
        cand.vector_score = vscore
        cand.rrf_score += 1.0 / (rrf_k + rank)
        cand.matched_by.append("vector")

    for rank, (cid, kscore) in enumerate(keyword_ranked, start=1):
        cand = ensure_candidate(cid)
        cand.keyword_score = kscore
        cand.rrf_score += 1.0 / (rrf_k + rank)
        cand.matched_by.append("keyword")

    # Interpretable reranking combining RRF, semantic score, keyword score,
    # heading/title match, and exact phrase boosts.
    query_tok_set = set(plan.tokens)
    for cand in candidates.values():
        header_tokens = set(tokenize_for_search(f"{cand.title} {cand.heading_hierarchy}"))
        header_overlap = (
            len(query_tok_set & header_tokens) / max(1, len(query_tok_set))
            if query_tok_set
            else 0.0
        )
        content_lower = cand.content.lower()
        phrase_boost = (
            0.15
            if any(p in content_lower for p in plan.exact_phrases)
            else 0.0
        )
        # Normalize RRF against theoretical max (2 / (rrf_k + 1) for hybrid)
        norm_rrf = cand.rrf_score / (2.0 / (rrf_k + 1)) if mode == "hybrid" else cand.rrf_score * (rrf_k + 1)
        cand.rerank_score = round(
            min(
                1.0,
                0.35 * cand.vector_score
                + 0.30 * cand.keyword_score
                + 0.25 * min(1.0, norm_rrf)
                + 0.10 * header_overlap
                + phrase_boost,
            ),
            4,
        )

    ranked = sorted(
        candidates.values(),
        key=lambda c: (c.rerank_score, c.rrf_score),
        reverse=True,
    )[:top_k]

    if expand_context:
        for cand in ranked:
            neighbors: list[str] = []
            prev_c = by_note_and_idx.get((cand.note_id, cand.chunk_index - 1))
            next_c = by_note_and_idx.get((cand.note_id, cand.chunk_index + 1))
            if prev_c is not None:
                neighbors.append(prev_c.content[:300].strip())
            neighbors.append(cand.content)
            if next_c is not None:
                neighbors.append(next_c.content[:300].strip())
            cand.expanded_context = "\n...\n".join(n for n in neighbors if n)
    else:
        for cand in ranked:
            cand.expanded_context = cand.content

    logger.info(
        "rag.retrieval_complete",
        extra={
            "extra_data": {
                "vault_id": vault_id,
                "mode": mode,
                "query": query[:200],
                "embedding_query": plan.embedding_query[:200],
                "rewritten_query": plan.rewritten_query[:200],
                "followup_context_used": plan.followup_context_used,
                "embedding_provider": embedding_provider.model_name,
                "embedding_dimension": getattr(embedding_provider, "dimension", None),
                "active_chunks_in_vault": len(filtered_rows),
                "vector_results": len(vector_ranked),
                "keyword_results": len(keyword_ranked),
                "rrf_results": len(candidates),
                "top_hits": [
                    {
                        "title": c.title,
                        "chunk_id": c.chunk_id,
                        "rerank_score": c.rerank_score,
                        "matched_by": c.matched_by,
                    }
                    for c in ranked
                ],
            }
        },
    )

    return plan, ranked
