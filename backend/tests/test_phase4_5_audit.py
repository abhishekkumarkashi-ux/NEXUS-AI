from datetime import UTC, datetime, timedelta

import pytest
from app.engines.retrieval import RetrievalCandidate
from app.models.memory import Memory
from app.services.rag_service import _verify_citations
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


async def _register_vault(
    client: AsyncClient, email: str, username: str, vault_name: str
) -> tuple[dict[str, str], str]:
    await client.post(
        "/api/v1/auth/register",
        json={"email": email, "username": username, "password": "StrongPassword123!"},
    )
    tok = (
        await client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": "StrongPassword123!"},
        )
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {tok}"}
    vault_id = (
        await client.post("/api/v1/vaults", json={"name": vault_name}, headers=headers)
    ).json()["id"]
    return headers, vault_id


@pytest.mark.asyncio
async def test_phase4_context_note_preserved_with_tag_filter_and_contiguous_citations(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    headers, vault_id = await _register_vault(client, "p4a@example.com", "p4a_u", "P4Audit")
    n1 = (
        await client.post(
            "/api/v1/notes/ingest/text",
            json={
                "vault_id": vault_id,
                "relative_path": "Notes/Target.md",
                "title": "Target",
                "content": "# Target\nAdaptive retrieval uses RRF ranking with BM25 and vector scores.",
                "tags_json": ["shared"],
            },
            headers=headers,
        )
    ).json()["note_id"]
    n2 = (
        await client.post(
            "/api/v1/notes/ingest/text",
            json={
                "vault_id": vault_id,
                "relative_path": "Notes/Other.md",
                "title": "Other",
                "content": "# Other\nAdaptive retrieval uses RRF ranking with BM25 and vector scores too.",
                "tags_json": ["shared"],
            },
            headers=headers,
        )
    ).json()["note_id"]

    # Create conversation scoped strictly to n1
    conv_id = (
        await client.post(
            "/api/v1/chat/conversations",
            json={"vault_id": vault_id, "title": "Scoped", "context_note_id": n1},
            headers=headers,
        )
    ).json()["id"]

    # Passing tag filter must NOT drop context_note_id scope
    ask = (
        await client.post(
            f"/api/v1/chat/conversations/{conv_id}/ask",
            json={
                "question": "How does RRF ranking work?",
                "filters": {"tags": ["shared"]},
            },
            headers=headers,
        )
    ).json()
    assert ask["sufficient_evidence"] is True
    assert all(c["note_id"] == n1 for c in ask["citations"])

    # _verify_citations produces contiguous labels [S1] even if first candidate is missing/deleted
    fake_deleted = RetrievalCandidate(
        chunk_id="c-del",
        note_id="non-existent-id",
        relative_path="Deleted.md",
        title="Deleted",
        heading_hierarchy="",
        content="gone",
        source_type="markdown",
        tags=[],
        chunk_index=0,
        rerank_score=0.9,
    )
    real_cand = RetrievalCandidate(
        chunk_id="c-ok",
        note_id=n2,
        relative_path="Notes/Other.md",
        title="Other",
        heading_hierarchy="",
        content="present",
        source_type="markdown",
        tags=["shared"],
        chunk_index=0,
        rerank_score=0.8,
    )
    verified = await _verify_citations(db_session, vault_id, [fake_deleted, real_cand])
    assert len(verified) == 1
    assert verified[0].label == "S1"
    assert verified[0].note_id == n2


@pytest.mark.asyncio
async def test_phase5_version_conflict_recheck_expiration_close_and_isolation(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    alice, v1 = await _register_vault(client, "p5a@example.com", "p5a_u", "AliceV1")
    _, v2 = (
        alice,
        (await client.post("/api/v1/vaults", json={"name": "AliceV2"}, headers=alice)).json()["id"],
    )
    bob, _ = await _register_vault(client, "p5b@example.com", "p5b_u", "BobV1")

    proj_v2 = (
        await client.post("/api/v1/projects", json={"vault_id": v2, "name": "PV2"}, headers=alice)
    ).json()["id"]
    note_v2 = (
        await client.post(
            "/api/v1/notes",
            json={"vault_id": v2, "relative_path": "x.md", "title": "X", "content": "hi"},
            headers=alice,
        )
    ).json()["id"]

    # Cross-vault project_id / source_note_id rejected on memory create
    assert (
        await client.post(
            "/api/v1/memories",
            json={
                "vault_id": v1,
                "project_id": proj_v2,
                "category": "project",
                "title": "Bad",
                "content": "Cross vault project link",
            },
            headers=alice,
        )
    ).status_code == 400
    assert (
        await client.post(
            "/api/v1/memories",
            json={
                "vault_id": v1,
                "source_note_id": note_v2,
                "category": "semantic",
                "title": "Bad",
                "content": "Cross vault note link",
            },
            headers=alice,
        )
    ).status_code == 400

    # min_score bounds validation returns 422
    assert (
        await client.get(f"/api/v1/memories?vault_id={v1}&min_score=1.5", headers=alice)
    ).status_code == 422

    # Base memory m1 + stale memory m2
    await client.post(
        "/api/v1/memories",
        json={
            "vault_id": v1,
            "category": "semantic",
            "title": "API Auth Policy",
            "content": "Always require JWT authentication tokens for private API routes.",
        },
        headers=alice,
    )
    m2 = (
        await client.post(
            "/api/v1/memories",
            json={
                "vault_id": v1,
                "category": "semantic",
                "title": "Local Caching Note",
                "content": "Use small TTL for temporary local response caching.",
                "importance": 0.2,
                "confidence": 0.3,
            },
            headers=alice,
        )
    ).json()

    # Flag m2 as expiration review_due
    m2_obj = (await db_session.execute(select(Memory).where(Memory.id == m2["id"]))).scalar_one()
    m2_obj.review_after = datetime.now(UTC) - timedelta(days=5)
    await db_session.commit()
    await client.post(f"/api/v1/memories/sweep/{v1}", headers=alice)

    m2_detail_before = (await client.get(f"/api/v1/memories/{m2['id']}", headers=alice)).json()
    assert any(r["status"] == "pending" and r["review_type"] == "expiration" for r in m2_detail_before["reviews"])

    # Editing m2 content creates v2 that contradicts m1 ->
    # 1) v1's pending expiration review is resolved automatically
    # 2) v2 is immediately flagged as conflicted!
    v2_mem = (
        await client.patch(
            f"/api/v1/memories/{m2['id']}",
            json={
                "title": "API Auth Policy",
                "content": "Never require JWT authentication tokens for private API routes.",
            },
            headers=alice,
        )
    ).json()
    assert v2_mem["version"] == 2
    assert v2_mem["status"] == "conflicted"

    v1_detail_after = (await client.get(f"/api/v1/memories/{m2['id']}", headers=alice)).json()
    exp_revs = [r for r in v1_detail_after["reviews"] if r["review_type"] == "expiration"]
    assert all(r["status"] == "resolved" for r in exp_revs)

    # Cross-user isolation across all memory endpoints
    assert (await client.get(f"/api/v1/memories/{v2_mem['id']}", headers=bob)).status_code == 404
    assert (
        await client.patch(f"/api/v1/memories/{v2_mem['id']}", json={"is_pinned": True}, headers=bob)
    ).status_code == 404
    assert (
        await client.post(f"/api/v1/memories/{v2_mem['id']}/reinforce", headers=bob)
    ).status_code == 404
    assert (
        await client.post(f"/api/v1/memories/sweep/{v1}", headers=bob)
    ).status_code == 404
    assert (
        await client.post(f"/api/v1/memories/extract/{note_v2}", headers=bob)
    ).status_code == 404
