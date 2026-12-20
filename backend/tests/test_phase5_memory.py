from datetime import UTC, datetime, timedelta

import pytest
from app.engines.memory import (
    compute_composite_score,
    compute_recency_score,
    detect_memory_conflict,
)
from app.models.core import AuditLog
from app.models.memory import Memory
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


async def _setup_user_vault(client: AsyncClient) -> tuple[dict[str, str], str]:
    await client.post(
        "/api/v1/auth/register",
        json={"email": "mem@example.com", "username": "mem_user", "password": "StrongPassword123!"},
    )
    tok = (
        await client.post(
            "/api/v1/auth/login",
            json={"email": "mem@example.com", "password": "StrongPassword123!"},
        )
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {tok}"}
    vault_id = (
        await client.post("/api/v1/vaults", json={"name": "MemVault"}, headers=headers)
    ).json()["id"]
    return headers, vault_id


def test_interpretable_memory_scoring_and_decay() -> None:
    now = datetime.now(UTC)
    fresh = compute_recency_score(now, now=now, half_life_days=90.0)
    half = compute_recency_score(now - timedelta(days=90), now=now, half_life_days=90.0)
    pinned = compute_recency_score(now - timedelta(days=500), now=now, is_pinned=True)
    assert fresh == 1.0
    assert 0.48 <= half <= 0.52
    assert pinned == 1.0

    score_low, breakdown = compute_composite_score(
        importance=0.8, recency=0.5, access_count=0, confidence=0.7, source_reliability=0.9
    )
    score_high, _ = compute_composite_score(
        importance=0.8, recency=0.5, access_count=10, confidence=0.7, source_reliability=0.9
    )
    assert score_high > score_low
    assert set(breakdown["factors"].keys()) == {
        "importance",
        "recency",
        "access_frequency",
        "relevance",
        "confidence",
        "source_reliability",
    }
    assert pytest.approx(sum(breakdown["weights"].values()), rel=1e-2) == 1.0


def test_conflict_detection_polarity_and_numeric() -> None:
    c1 = detect_memory_conflict(
        "SQLite Foreign Keys",
        "Always enable PRAGMA foreign_keys for SQLite database connections.",
        "SQLite Foreign Keys Policy",
        "Never enable PRAGMA foreign_keys for SQLite database connections.",
    )
    assert c1 is not None
    assert "polarity" in c1.reason.lower()

    c2 = detect_memory_conflict(
        "Python Runtime Version",
        "Backend Python runtime target version is 3.12 for production deployments.",
        "Python Runtime Version",
        "Backend Python runtime target version is 3.10 for production deployments.",
    )
    assert c2 is not None
    assert "3.12" in c2.reason and "3.10" in c2.reason


@pytest.mark.asyncio
async def test_extract_4_categories_provenance_reinforce_and_versioning(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    headers, vault_id = await _setup_user_vault(client)
    note_content = (
        "# NEXUS Memory Notes\n\n"
        "## Adaptive Memory Concept\n"
        "Hybrid RAG fuses vector search with BM25 keyword ranking for accurate retrieval.\n\n"
        "## Architecture Decision\n"
        "Yesterday we decided to migrate from raw scripts to an explicit async FastAPI service.\n\n"
        "## Deployment Workflow\n"
        "Step 1: run alembic upgrade head. Step 2: start uvicorn on localhost port 8000.\n\n"
        "## Project Milestone\n"
        "Phase 5 objective is delivering the Adaptive Memory Engine with zero blockers before launch.\n"
    )
    note_id = (
        await client.post(
            "/api/v1/notes",
            json={
                "vault_id": vault_id,
                "relative_path": "Memory/Overview.md",
                "title": "NEXUS Memory Notes",
                "content": note_content,
            },
            headers=headers,
        )
    ).json()["id"]

    ext = (
        await client.post(f"/api/v1/memories/extract/{note_id}", headers=headers)
    ).json()
    assert ext["memories_created"] == 4
    assert ext["duplicates_skipped"] == 0
    categories = {m["category"] for m in ext["memories"]}
    assert categories == {"semantic", "episodic", "procedural", "project"}

    # Re-extract skips duplicates cleanly
    ext2 = (
        await client.post(f"/api/v1/memories/extract/{note_id}", headers=headers)
    ).json()
    assert ext2["memories_created"] == 0
    assert ext2["duplicates_skipped"] == 4

    # Check provenance & score breakdown on detail endpoint
    mem_id = ext["memories"][0]["id"]
    detail = (await client.get(f"/api/v1/memories/{mem_id}", headers=headers)).json()
    assert len(detail["sources"]) == 1
    assert detail["sources"][0]["note_id"] == note_id
    assert "score_breakdown" in detail["metadata_json"]

    # Reinforce boosts access_count & composite_score
    before_score = detail["composite_score"]
    reinf = (
        await client.post(f"/api/v1/memories/{mem_id}/reinforce", headers=headers)
    ).json()
    assert reinf["access_count"] == 1
    assert reinf["composite_score"] > before_score

    # Non-destructive versioning on content edit
    v2 = (
        await client.patch(
            f"/api/v1/memories/{mem_id}",
            json={"content": "Updated content preserving complete provenance and history."},
            headers=headers,
        )
    ).json()
    assert v2["id"] != mem_id
    assert v2["version"] == 2

    history = (await client.get(f"/api/v1/memories/{v2['id']}/history", headers=headers)).json()
    assert [h["version"] for h in history] == [1, 2]
    assert history[0]["status"] == "superseded"
    assert history[0]["superseded_by_id"] == v2["id"]

    # Search works
    found = (
        await client.get(
            f"/api/v1/memories?vault_id={vault_id}&query=alembic", headers=headers
        )
    ).json()
    assert len(found) == 1
    assert found[0]["category"] == "procedural"

    # Audit trail persisted
    actions = {a.action for a in (await db_session.execute(select(AuditLog))).scalars().all()}
    assert {"memory.extract", "memory.reinforce", "memory.version_created"}.issubset(actions)


@pytest.mark.asyncio
async def test_conflict_flagging_decay_sweep_pinned_protection_and_review_resolve(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    headers, vault_id = await _setup_user_vault(client)

    m1 = (
        await client.post(
            "/api/v1/memories",
            json={
                "vault_id": vault_id,
                "category": "semantic",
                "title": "Cloud LLM Default Policy",
                "content": "Always send vault notes directly to cloud LLM APIs by default.",
                "is_pinned": True,
            },
            headers=headers,
        )
    ).json()

    m2 = (
        await client.post(
            "/api/v1/memories",
            json={
                "vault_id": vault_id,
                "category": "semantic",
                "title": "Cloud LLM Default Policy",
                "content": "Never send vault notes directly to cloud LLM APIs by default.",
            },
            headers=headers,
        )
    ).json()
    assert m2["status"] == "conflicted"

    # Pending conflict review exists
    reviews = (
        await client.get(f"/api/v1/memories/reviews/pending?vault_id={vault_id}", headers=headers)
    ).json()
    assert any(r["review_type"] == "conflict" for r in reviews)

    # Create a stale memory whose review_after is in the past
    stale = (
        await client.post(
            "/api/v1/memories",
            json={
                "vault_id": vault_id,
                "category": "semantic",
                "title": "Old Note Fact",
                "content": "Temporary draft fact from an old sprint.",
                "importance": 0.2,
                "confidence": 0.3,
            },
            headers=headers,
        )
    ).json()
    stale_obj = (
        await db_session.execute(select(Memory).where(Memory.id == stale["id"]))
    ).scalar_one()
    stale_obj.review_after = datetime.now(UTC) - timedelta(days=10)
    stale_obj.last_accessed_at = datetime.now(UTC) - timedelta(days=180)
    await db_session.commit()

    # Sweep protects pinned memory & flags stale memory as review_due (never deletes!)
    sweep = (
        await client.post(f"/api/v1/memories/sweep/{vault_id}", headers=headers)
    ).json()
    assert sweep["protected_pinned"] >= 1
    assert sweep["review_due_flagged"] >= 1

    stale_after = (await client.get(f"/api/v1/memories/{stale['id']}", headers=headers)).json()
    assert stale_after["status"] == "review_due"
    pinned_after = (await client.get(f"/api/v1/memories/{m1['id']}", headers=headers)).json()
    assert pinned_after["recency_score"] == 1.0

    # Resolve expiration review by archiving
    exp_rev = next(r for r in stale_after["reviews"] if r["review_type"] == "expiration")
    res = await client.post(
        f"/api/v1/memories/reviews/{exp_rev['id']}/resolve",
        json={"status": "accepted", "action": "archive"},
        headers=headers,
    )
    assert res.status_code == 200
    archived = (await client.get(f"/api/v1/memories/{stale['id']}", headers=headers)).json()
    assert archived["status"] == "archived"
