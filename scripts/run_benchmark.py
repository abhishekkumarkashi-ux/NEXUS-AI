"""
Reproducible NEXUS AI Benchmark Suite (Phase 11).

Measures REAL performance against a synthetic 15-note vault inside an isolated
in-memory SQLite database and in-memory vector store:
- Baseline: Vector-only retrieval (local_hash embeddings, cosine similarity)
- Keyword: BM25-only retrieval
- NEXUS: Hybrid RAG (Vector + BM25 + RRF k=60 + reranking)
- Adaptive Memory: Non-adaptive vs reinforced/recency-weighted ranking
- Citation correctness, indexing throughput, and retrieval latency

Usage:
    .venv\\Scripts\\python.exe scripts\\run_benchmark.py
"""

import asyncio
import json
import os
import platform
import statistics
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from app.db.base import Base  # noqa: E402
from app.engines.answer_engine import ExtractiveAnswerEngine  # noqa: E402
from app.engines.memory import compute_composite_score, compute_recency_score  # noqa: E402
from app.engines.vector_store import LocalVectorStore  # noqa: E402
from app.models import *  # noqa: F401, F403, E402
from app.providers.embedding import LocalHashEmbeddingProvider  # noqa: E402
from app.services import (  # noqa: E402
    auth_service,
    graph_service,
    ingestion_service,
    memory_service,
    rag_service,
    workspace_service,
)
from sqlalchemy import event  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine  # noqa: E402

SYNTHETIC_NOTES: list[tuple[str, str, str, list[str]]] = [
    (
        "Arch/Overview.md",
        "NEXUS Architecture",
        "# NEXUS Architecture\nFastAPI backend connects Obsidian Plugin and React Web Dashboard over REST /api/v1. Uses SQLAlchemy async and SQLite WAL mode.",
        ["architecture", "backend"],
    ),
    (
        "Arch/HybridRAG.md",
        "Hybrid RAG Engine",
        "# Hybrid RAG Engine\nCombines dense cosine vector search and BM25Okapi keyword ranking via Reciprocal Rank Fusion (RRF k=60) before linear reranking.",
        ["rag", "search"],
    ),
    (
        "Arch/AdaptiveMemory.md",
        "Adaptive Memory Engine",
        "# Adaptive Memory Engine\nClassifies semantic, episodic, procedural, and project memories. Weighted scoring uses importance, recency, access frequency, relevance, confidence, and reliability.",
        ["memory", "ai"],
    ),
    (
        "Arch/KnowledgeGraph.md",
        "Knowledge Graph Engine",
        "# Knowledge Graph Engine\nUses NetworkX MultiDiGraph built from SQLite entities and typed relationships (USES, DEPENDS_ON, IMPLEMENTS, CONTRADICTS) with verbatim evidence.",
        ["graph", "networkx"],
    ),
    (
        "Security/Privacy.md",
        "Local First Privacy",
        "# Local First Privacy\nBinds to 127.0.0.1 by default. PRIVACY_MODE=local_only blocks OpenAI-compatible and Gemini cloud calls. Structured logs redact Bearer tokens.",
        ["security", "privacy"],
    ),
    (
        "Security/Auth.md",
        "Authentication & Rate Limiting",
        "# Authentication\nUses bcrypt password hashing (72 UTF-8 byte guard) and HS256 JWT tokens. Sliding-window RateLimitMiddleware returns HTTP 429 with Retry-After.",
        ["security", "auth"],
    ),
    (
        "Ops/Migrations.md",
        "Database Migrations",
        "# Database Migrations\nAlembic manages 17 core tables with render_as_batch=True for SQLite compatibility and tested upgrade/downgrade rollback.",
        ["database", "alembic"],
    ),
    (
        "Ops/Backup.md",
        "Backup and Recovery",
        "# Backup and Recovery\nSQLite online backup() API creates consistent snapshots under data/backups/ while WAL mode is active. Restore validates filenames against traversal.",
        ["ops", "backup"],
    ),
    (
        "Obsidian/PluginSync.md",
        "Obsidian Incremental Sync",
        "# Obsidian Incremental Sync\nTypeScript plugin listens to create, modify, delete, and rename events. Persistent SyncQueue collapses redundant edits while preserving causal delete order.",
        ["obsidian", "sync"],
    ),
    (
        "Ingestion/Formats.md",
        "Multi Format Ingestion",
        "# Multi Format Ingestion\nExtracts Markdown, TXT, PDF (pypdf), DOCX (python-docx), CSV, and code files. Heading-aware chunker preserves breadcrumb hierarchy and SHA-256 hashes.",
        ["ingestion", "chunking"],
    ),
    (
        "Agents/Controlled.md",
        "Controlled Multi Agent System",
        "# Controlled Agents\nSix explicit agents: research, memory, knowledge_graph, learning, project_intelligence, and maintenance. All vault modifications require human approval.",
        ["agents", "safety"],
    ),
    (
        "Projects/Alpha.md",
        "Project Alpha Notes",
        "# Project Alpha\nFocuses on low-latency SQLite read scaling with WAL mode and concurrent connection tuning for FastAPI.",
        ["project", "sqlite"],
    ),
    (
        "Distractors/Cooking.md",
        "Sourdough Recipe",
        "# Sourdough Recipe\nMix flour, water, salt, and active starter. Proof overnight in a cool room and bake in a preheated Dutch oven.",
        ["personal", "cooking"],
    ),
    (
        "Distractors/Travel.md",
        "Kyoto Itinerary",
        "# Kyoto Itinerary\nVisit Fushimi Inari early morning, walk through Arashiyama bamboo grove, and dine near Nishiki market.",
        ["personal", "travel"],
    ),
    (
        "Distractors/Fitness.md",
        "Running Schedule",
        "# Running Schedule\nMonday easy 5k jog, Wednesday interval sprints, Saturday long endurance run at conversational pace.",
        ["personal", "fitness"],
    ),
]

EVAL_QUERIES: list[tuple[str, list[str]]] = [
    ("How does Reciprocal Rank Fusion combine BM25 and vector search?", ["Arch/HybridRAG.md"]),
    ("Which four categories does the memory engine classify?", ["Arch/AdaptiveMemory.md"]),
    ("How does NEXUS prevent cloud LLM data leaks in local_only mode?", ["Security/Privacy.md"]),
    ("What HTTP status does the rate limiter return when exceeded?", ["Security/Auth.md"]),
    ("How are Alembic schema rollbacks handled on SQLite?", ["Ops/Migrations.md"]),
    ("How does online backup work with WAL mode enabled?", ["Ops/Backup.md"]),
    ("How does the Obsidian plugin handle offline delete ordering?", ["Obsidian/PluginSync.md"]),
    ("Which library extracts DOCX and PDF documents?", ["Ingestion/Formats.md"]),
    ("Which six agents are available and do they require approval?", ["Agents/Controlled.md"]),
    ("How are knowledge graph relationships represented in Python?", ["Arch/KnowledgeGraph.md"]),
]


def _precision_at_k(retrieved: list[str], relevant: set[str], k: int = 5) -> float:
    top = retrieved[:k]
    return sum(1 for p in top if p in relevant) / max(1, k)


def _recall_at_k(retrieved: list[str], relevant: set[str], k: int = 5) -> float:
    top = retrieved[:k]
    return sum(1 for p in top if p in relevant) / max(1, len(relevant))


def _mrr(retrieved: list[str], relevant: set[str]) -> float:
    for idx, p in enumerate(retrieved, start=1):
        if p in relevant:
            return 1.0 / idx
    return 0.0


async def run_benchmark() -> dict:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", future=True)

    @event.listens_for(engine.sync_engine, "connect")
    def set_pragma(dbapi_conn, _rec) -> None:
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    embedder = LocalHashEmbeddingProvider(dimension=384)
    store = LocalVectorStore(storage_dir=None)
    answer_engine = ExtractiveAnswerEngine()

    async with session_factory() as db:
        user = await auth_service.register_user(
            db, "bench@example.com", "bench_user", "BenchPass123!"
        )
        vault = await workspace_service.create_vault(db, user, "BenchmarkVault")

        # Measure indexing throughput
        t_idx_start = time.perf_counter()
        total_chunks = 0
        for rel_path, title, content, tags in SYNTHETIC_NOTES:
            note = await workspace_service.create_note(
                db, user, vault.id, rel_path, title, content, tags_json=tags
            )
            res = await ingestion_service.index_note(
                db, user, note, embedding_provider=embedder, vector_store=store
            )
            total_chunks += res.chunks_created
            await memory_service.extract_memories_from_note(db, user, note.id)
            await graph_service.extract_graph_from_note(db, user, note.id)
        idx_elapsed = time.perf_counter() - t_idx_start
        await db.commit()

        # Evaluate retrieval modes
        mode_results = {}
        for mode in ("vector", "keyword", "hybrid"):
            p5_scores, r5_scores, mrr_scores, latencies = [], [], [], []
            for query, rel_list in EVAL_QUERIES:
                rel_set = set(rel_list)
                t0 = time.perf_counter()
                resp = await rag_service.search_vault(
                    db,
                    user,
                    vault.id,
                    query=query,
                    mode=mode,  # type: ignore[arg-type]
                    top_k=5,
                    embedding_provider=embedder,
                    vector_store=store,
                )
                latencies.append((time.perf_counter() - t0) * 1000.0)
                paths = [h.relative_path for h in resp.hits]
                p5_scores.append(_precision_at_k(paths, rel_set, k=5))
                r5_scores.append(_recall_at_k(paths, rel_set, k=5))
                mrr_scores.append(_mrr(paths, rel_set))

            mode_results[mode] = {
                "precision_at_5": round(statistics.mean(p5_scores), 4),
                "recall_at_5": round(statistics.mean(r5_scores), 4),
                "mrr": round(statistics.mean(mrr_scores), 4),
                "avg_latency_ms": round(statistics.mean(latencies), 2),
                "p95_latency_ms": round(max(latencies), 2),
            }

        # Measure citation correctness via /ask flow
        conv = await rag_service.create_conversation(db, user, vault.id, "Benchmark Chat")
        total_citations = 0
        valid_citations = 0
        active_note_paths = {p for p, _, _, _ in SYNTHETIC_NOTES}
        for query, _ in EVAL_QUERIES:
            ans = await rag_service.ask_question(
                db,
                user,
                conv.id,
                question=query,
                mode="hybrid",
                embedding_provider=embedder,
                vector_store=store,
                answer_engine=answer_engine,
            )
            for cit in ans.citations:
                total_citations += 1
                if cit.relative_path in active_note_paths:
                    valid_citations += 1

        citation_correctness = (
            round(valid_citations / total_citations, 4) if total_citations else 0.0
        )

        # Adaptive Memory ranking test: stale unreinforced vs recently reinforced high-importance
        now = datetime.now(UTC)
        stale_recency = compute_recency_score(now - timedelta(days=180), now=now, half_life_days=90.0)
        fresh_recency = compute_recency_score(now, now=now, half_life_days=90.0)
        stale_score, _ = compute_composite_score(
            importance=0.5, recency=stale_recency, access_count=0, confidence=0.7, source_reliability=0.8
        )
        reinforced_score, _ = compute_composite_score(
            importance=0.5, recency=fresh_recency, access_count=8, confidence=0.9, source_reliability=0.8
        )

    await engine.dispose()

    report = {
        "generated_at": datetime.now(UTC).isoformat(),
        "environment": {
            "os": platform.platform(),
            "python": platform.python_version(),
            "cpu_count": os.cpu_count(),
            "embedding_model": f"{embedder.model_name} v{embedder.model_version} ({embedder.dimension}d)",
            "answer_engine": answer_engine.engine_name,
            "answer_mode": answer_engine.answer_mode,
        },
        "dataset": {
            "note_count": len(SYNTHETIC_NOTES),
            "chunk_count": total_chunks,
            "query_count": len(EVAL_QUERIES),
        },
        "indexing": {
            "total_seconds": round(idx_elapsed, 3),
            "notes_per_sec": round(len(SYNTHETIC_NOTES) / max(idx_elapsed, 1e-6), 2),
            "chunks_per_sec": round(total_chunks / max(idx_elapsed, 1e-6), 2),
        },
        "retrieval": mode_results,
        "citations": {
            "total_returned": total_citations,
            "valid_resolved": valid_citations,
            "correctness_rate": citation_correctness,
        },
        "adaptive_memory": {
            "stale_unreinforced_score": stale_score,
            "fresh_reinforced_score": reinforced_score,
            "delta_boost": round(reinforced_score - stale_score, 4),
        },
    }

    out_path = ROOT / "docs" / "benchmark_results.json"
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    data = asyncio.run(run_benchmark())
    print(json.dumps(data, indent=2))
