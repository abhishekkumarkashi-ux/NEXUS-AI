import io

import pytest
from app.engines.extractors import extract_from_bytes
from httpx import AsyncClient
from pypdf import PdfWriter


def test_valid_pdf_extraction_roundtrip() -> None:
    """Verify valid PDF bytes parse cleanly (closing Phase 3 positive PDF test gap)."""
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    buf = io.BytesIO()
    writer.write(buf)
    # Blank page yields empty text without crashing on valid PDF structure
    doc = extract_from_bytes("blank_valid.pdf", buf.getvalue())
    assert doc.source_type == "pdf"
    assert doc.title == "blank_valid"
    assert doc.tags == ["doc/pdf"]


@pytest.mark.asyncio
async def test_full_end_to_end_user_journey(client: AsyncClient) -> None:
    """
    Full vertical slice test:
    register -> login -> vault -> sync (create/modify/rename) -> reindex ->
    hybrid search -> cited RAG Q&A -> memory extract/reinforce -> graph extract/related ->
    intelligence gaps/health -> maintenance agent -> human approve -> vault JSON export.
    """
    # 1. Auth
    await client.post(
        "/api/v1/auth/register",
        json={"email": "e2e@example.com", "username": "e2e_user", "password": "StrongPassword123!"},
    )
    tok = (
        await client.post(
            "/api/v1/auth/login",
            json={"email": "e2e@example.com", "password": "StrongPassword123!"},
        )
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {tok}"}

    # 2. Vault
    vault_id = (
        await client.post("/api/v1/vaults", json={"name": "E2EVault"}, headers=headers)
    ).json()["id"]

    # 3. Sync create -> rename -> modify
    c1 = (
        await client.post(
            f"/api/v1/vaults/{vault_id}/sync/event",
            json={
                "event_type": "create",
                "relative_path": "Drafts/Architecture.md",
                "content": (
                    "---\ntags: [nexus, architecture]\n---\n"
                    "# Architecture\n"
                    "FastAPI uses SQLAlchemy and SQLite for local-first knowledge storage. "
                    "See [[Hybrid Retrieval]] and [[Memory Scoring]]."
                ),
            },
            headers=headers,
        )
    ).json()
    note_id = c1["note_id"]
    ren = (
        await client.post(
            f"/api/v1/vaults/{vault_id}/sync/event",
            json={
                "event_type": "rename",
                "old_relative_path": "Drafts/Architecture.md",
                "relative_path": "Core/Architecture.md",
            },
            headers=headers,
        )
    ).json()
    assert ren["note_id"] == note_id

    await client.post(
        f"/api/v1/vaults/{vault_id}/sync/event",
        json={
            "event_type": "create",
            "relative_path": "Core/Retrieval.md",
            "content": (
                "# Hybrid Retrieval\n"
                "Hybrid RAG uses BM25 and cosine vector search fused with RRF (k=60). "
                "Built with Python and FastAPI."
            ),
        },
        headers=headers,
    )

    # 4. Sync already indexed both notes; reindex-all skips unchanged cleanly
    reidx = (
        await client.post(f"/api/v1/vaults/{vault_id}/ingest/reindex-all", headers=headers)
    ).json()
    assert reidx["indexed"] == 0
    assert reidx["skipped"] == 2
    assert reidx["errors"] == 0

    reidx_forced = (
        await client.post(
            f"/api/v1/vaults/{vault_id}/ingest/reindex-all?force=true", headers=headers
        )
    ).json()
    assert reidx_forced["indexed"] == 2
    assert reidx_forced["errors"] == 0

    # 5. Hybrid search & cited RAG Q&A
    search = (
        await client.post(
            "/api/v1/search",
            json={"vault_id": vault_id, "query": "FastAPI SQLite BM25", "mode": "hybrid"},
            headers=headers,
        )
    ).json()
    assert search["total_hits"] == 2

    conv_id = (
        await client.post(
            "/api/v1/chat/conversations",
            json={"vault_id": vault_id, "title": "E2E Q&A"},
            headers=headers,
        )
    ).json()["id"]
    ask = (
        await client.post(
            f"/api/v1/chat/conversations/{conv_id}/ask",
            json={"question": "How does Hybrid RAG fuse BM25 and vector search?"},
            headers=headers,
        )
    ).json()
    assert ask["sufficient_evidence"] is True
    assert ask["citations"][0]["relative_path"] == "Core/Retrieval.md"

    # 6. Memory extraction & reinforcement
    mem_ext = (
        await client.post(f"/api/v1/memories/extract/{note_id}", headers=headers)
    ).json()
    assert mem_ext["memories_created"] >= 1
    first_mem_id = mem_ext["memories"][0]["id"]
    reinf = (
        await client.post(f"/api/v1/memories/{first_mem_id}/reinforce", headers=headers)
    ).json()
    assert reinf["access_count"] == 1

    # 7. Graph extraction & related notes
    g_ext = (
        await client.post(f"/api/v1/graph/extract-vault/{vault_id}", headers=headers)
    ).json()
    assert g_ext["notes_processed"] == 2
    related = (
        await client.get(f"/api/v1/graph/related-notes/{note_id}", headers=headers)
    ).json()
    assert len(related) == 1
    assert related[0]["relative_path"] == "Core/Retrieval.md"

    # 8. Intelligence gaps & health report
    gaps = (await client.get(f"/api/v1/intelligence/gaps?vault_id={vault_id}", headers=headers)).json()
    assert any(g["topic"] == "Memory Scoring" for g in gaps)
    report = (
        await client.get(f"/api/v1/intelligence/health-report?vault_id={vault_id}", headers=headers)
    ).json()
    assert 0 <= report["health_score"] <= 100

    # 9. Maintenance Agent proposes stub note -> user approves -> real note created
    maint = (
        await client.post(
            "/api/v1/agents/run",
            json={"vault_id": vault_id, "agent_name": "maintenance"},
            headers=headers,
        )
    ).json()
    assert maint["status"] == "awaiting_approval"
    stub_act = next(a for a in maint["actions"] if a["action_type"] == "create_note_stub")
    dec = await client.post(
        f"/api/v1/agents/approvals/{stub_act['id']}",
        json={"decision": "approved"},
        headers=headers,
    )
    assert dec.status_code == 200
    notes_now = (await client.get(f"/api/v1/notes?vault_id={vault_id}", headers=headers)).json()
    assert len(notes_now) == 3

    # 10. Full vault export captures all generated artifacts
    export = (await client.post(f"/api/v1/admin/export/{vault_id}", headers=headers)).json()
    assert len(export["notes"]) == 3
    assert len(export["memories"]) >= 1
    assert len(export["entities"]) >= 1
    assert len(export["messages"]) == 2
