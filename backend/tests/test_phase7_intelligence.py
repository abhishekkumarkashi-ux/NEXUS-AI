import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_phase7_all_advanced_intelligence_features(client: AsyncClient) -> None:
    await client.post(
        "/api/v1/auth/register",
        json={"email": "intel@example.com", "username": "intel_u", "password": "StrongPassword123!"},
    )
    tok = (
        await client.post(
            "/api/v1/auth/login",
            json={"email": "intel@example.com", "password": "StrongPassword123!"},
        )
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {tok}"}
    vault_id = (
        await client.post("/api/v1/vaults", json={"name": "IntelVault"}, headers=headers)
    ).json()["id"]

    # Sync notes: missing wikilink, stub with TODO, two overlapping notes
    await client.post(
        f"/api/v1/vaults/{vault_id}/sync/event",
        json={
            "event_type": "create",
            "relative_path": "Concepts/RAG.md",
            "title": "RAG Overview",
            "content": (
                "# RAG Overview\n"
                "Hybrid retrieval combines vector search and BM25 ranking with RRF fusion. "
                "See [[Vector Quantization]] for scaling details."
            ),
        },
        headers=headers,
    )
    await client.post(
        f"/api/v1/vaults/{vault_id}/sync/event",
        json={
            "event_type": "create",
            "relative_path": "Concepts/RAGDuplicate.md",
            "title": "RAG Summary",
            "content": (
                "# RAG Summary\n"
                "Hybrid retrieval combines vector search and BM25 ranking with RRF fusion."
            ),
        },
        headers=headers,
    )
    await client.post(
        f"/api/v1/vaults/{vault_id}/sync/event",
        json={
            "event_type": "create",
            "relative_path": "Inbox/Draft.md",
            "title": "Draft Note",
            "content": "TODO: expand this draft later.",
        },
        headers=headers,
    )

    # 1. Knowledge gaps detect missing wikilink & unfinished TODO stub
    gaps = (await client.get(f"/api/v1/intelligence/gaps?vault_id={vault_id}", headers=headers)).json()
    gap_types = {g["gap_type"] for g in gaps}
    assert "missing_linked_note" in gap_types
    assert "unfinished_note" in gap_types
    assert any(g["topic"] == "Vector Quantization" for g in gaps)

    # 2. Consolidations propose merging overlapping notes with requires_approval=True
    cons = (
        await client.get(f"/api/v1/intelligence/consolidations?vault_id={vault_id}", headers=headers)
    ).json()
    assert len(cons) >= 1
    assert cons[0]["target_type"] == "notes"
    assert cons[0]["requires_approval"] is True

    # 3. Contradictions detect conflicting memories & resolve both cleanly
    m1 = (
        await client.post(
            "/api/v1/memories",
            json={
                "vault_id": vault_id,
                "category": "semantic",
                "title": "Sync Batch Strategy",
                "content": "Always batch Obsidian note sync events for performance.",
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
                "title": "Sync Batch Strategy",
                "content": "Never batch Obsidian note sync events for performance.",
            },
            headers=headers,
        )
    ).json()
    assert m2["status"] == "conflicted"

    contras = (
        await client.get(f"/api/v1/intelligence/contradictions?vault_id={vault_id}", headers=headers)
    ).json()
    assert len(contras) >= 1
    review_id = contras[0]["review_id"]
    assert review_id is not None

    resolved = (
        await client.post(
            f"/api/v1/intelligence/contradictions/{review_id}/resolve",
            json={"resolution": "keep_b"},
            headers=headers,
        )
    ).json()
    assert resolved["status"] == "resolved"
    m1_after = (await client.get(f"/api/v1/memories/{m1['id']}", headers=headers)).json()
    m2_after = (await client.get(f"/api/v1/memories/{m2['id']}", headers=headers)).json()
    # Both sides updated cleanly (no stranded conflicted flag!)
    assert {m1_after["status"], m2_after["status"]} == {"active", "archived"}

    # 4. Cross-project intelligence reuses decisions/memories across projects
    p1 = (
        await client.post(
            "/api/v1/projects",
            json={
                "vault_id": vault_id,
                "name": "Project Alpha",
                "description": "Local-first vector search pipeline with SQLite and FastAPI",
                "decisions_json": [
                    {
                        "title": "Use SQLite WAL mode",
                        "detail": "SQLite WAL mode improves concurrent vector search reads in FastAPI.",
                    }
                ],
            },
            headers=headers,
        )
    ).json()["id"]
    await client.post(
        "/api/v1/projects",
        json={
            "vault_id": vault_id,
            "name": "Project Beta",
            "description": "FastAPI local vector search service backed by SQLite",
            "objectives_json": ["Optimize concurrent SQLite reads"],
        },
        headers=headers,
    )
    await client.post(
        "/api/v1/memories",
        json={
            "vault_id": vault_id,
            "project_id": p1,
            "category": "project",
            "title": "SQLite Concurrency Pattern",
            "content": "FastAPI SQLite local vector search uses WAL mode for reads.",
        },
        headers=headers,
    )
    reuse = (
        await client.get(f"/api/v1/intelligence/cross-project?vault_id={vault_id}", headers=headers)
    ).json()
    assert len(reuse) >= 1
    assert all(r["explanation"] for r in reuse)

    # 5. Temporal evolution
    evo = (
        await client.get(f"/api/v1/intelligence/evolution?vault_id={vault_id}", headers=headers)
    ).json()
    assert len(evo["entries"]) >= 4

    # 6. Proactive recommendations + user dismissal persistence
    recs = (
        await client.get(f"/api/v1/intelligence/recommendations?vault_id={vault_id}", headers=headers)
    ).json()
    assert len(recs) >= 1
    first_rec_id = recs[0]["rec_id"]
    dis = await client.post(
        f"/api/v1/intelligence/recommendations/dismiss?vault_id={vault_id}",
        json={"rec_id": first_rec_id, "reason": "Already handled"},
        headers=headers,
    )
    assert dis.status_code == 200
    recs_after = (
        await client.get(f"/api/v1/intelligence/recommendations?vault_id={vault_id}", headers=headers)
    ).json()
    assert all(r["rec_id"] != first_rec_id for r in recs_after)

    # 7. Health report
    report = (
        await client.get(f"/api/v1/intelligence/health-report?vault_id={vault_id}", headers=headers)
    ).json()
    assert 0 <= report["health_score"] <= 100
    assert report["active_notes"] == 3
    assert report["gaps_count"] >= 2
