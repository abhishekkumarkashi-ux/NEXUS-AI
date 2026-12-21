import pytest
from app.engines.answer_engine import ExtractiveAnswerEngine
from app.engines.retrieval import RetrievalCandidate
from httpx import AsyncClient


async def _seed_vault_with_notes(client: AsyncClient) -> tuple[dict[str, str], str, dict[str, str]]:
    await client.post(
        "/api/v1/auth/register",
        json={"email": "rag@example.com", "username": "rag_user", "password": "StrongPassword123!"},
    )
    tok = (
        await client.post(
            "/api/v1/auth/login",
            json={"email": "rag@example.com", "password": "StrongPassword123!"},
        )
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {tok}"}
    vault_id = (
        await client.post("/api/v1/vaults", json={"name": "RagVault"}, headers=headers)
    ).json()["id"]

    docs = [
        (
            "mem",
            "Architecture/Memory.md",
            "Adaptive Memory Engine",
            (
                "# Adaptive Memory Engine\n"
                "NEXUS classifies memories into semantic, episodic, procedural, and project types.\n"
                "Composite score blends importance, recency, access frequency, confidence, and reliability."
            ),
            ["memory", "architecture"],
        ),
        (
            "rag",
            "Architecture/HybridRAG.md",
            "Hybrid RAG Pipeline",
            (
                "# Hybrid RAG Pipeline\n"
                "Hybrid retrieval fuses dense vector search and BM25 keyword search using "
                "Reciprocal Rank Fusion (RRF k=60) before reranking candidates."
            ),
            ["rag", "search"],
        ),
        (
            "sec",
            "Security/Privacy.md",
            "Local First Privacy",
            (
                "# Local First Privacy\n"
                "The backend binds to localhost 127.0.0.1 by default and blocks cloud LLM calls "
                "whenever PRIVACY_MODE is set to local_only."
            ),
            ["Security", "privacy"],
        ),
    ]
    note_ids: dict[str, str] = {}
    for key, rel, title, content, tags in docs:
        res = await client.post(
            "/api/v1/notes/ingest/text",
            json={
                "vault_id": vault_id,
                "relative_path": rel,
                "title": title,
                "content": content,
                "tags_json": tags,
                "source_type": "markdown",
            },
            headers=headers,
        )
        assert res.status_code == 200
        note_ids[key] = res.json()["note_id"]

    return headers, vault_id, note_ids


def test_extractive_answer_engine_cites_inline() -> None:
    engine = ExtractiveAnswerEngine()
    cand = RetrievalCandidate(
        chunk_id="chunk-1",
        note_id="note-1",
        relative_path="Memory.md",
        title="Adaptive Memory",
        heading_hierarchy="Scoring",
        content="Composite score blends importance and recency.",
        source_type="markdown",
        tags=["memory"],
        chunk_index=0,
        vector_score=0.7,
        keyword_score=0.9,
        rrf_score=0.03,
        rerank_score=0.82,
    )
    out = engine.build_answer(
        question="How does composite score work?",
        rewritten_query="composite score work",
        candidates=[cand],
        citation_labels_by_chunk={"chunk-1": "S1"},
    )
    assert out.sufficient_evidence is True
    assert out.answer_mode == "extractive"
    assert out.answer_engine == "extractive_engine"
    assert "[S1]" in out.answer
    assert "importance" in out.answer


@pytest.mark.asyncio
async def test_hybrid_vector_keyword_search_filters_and_deleted_exclusion(
    client: AsyncClient,
) -> None:
    headers, vault_id, note_ids = await _seed_vault_with_notes(client)

    # Hybrid search ranks Hybrid RAG note first
    hybrid = (
        await client.post(
            "/api/v1/search",
            json={
                "vault_id": vault_id,
                "query": "Reciprocal Rank Fusion BM25",
                "mode": "hybrid",
                "top_k": 3,
            },
            headers=headers,
        )
    ).json()
    assert hybrid["total_hits"] >= 1
    assert hybrid["hits"][0]["note_id"] == note_ids["rag"]
    assert "vector" in hybrid["hits"][0]["matched_by"]
    assert "keyword" in hybrid["hits"][0]["matched_by"]

    # Case-insensitive tag filter works across both vector & keyword paths
    filtered = (
        await client.post(
            "/api/v1/search",
            json={
                "vault_id": vault_id,
                "query": "localhost cloud",
                "mode": "hybrid",
                "filters": {"tags": ["security"]},
            },
            headers=headers,
        )
    ).json()
    assert len(filtered["hits"]) == 1
    assert filtered["hits"][0]["note_id"] == note_ids["sec"]

    # Keyword-only mode works
    kw = (
        await client.post(
            "/api/v1/search",
            json={"vault_id": vault_id, "query": "episodic procedural", "mode": "keyword"},
            headers=headers,
        )
    ).json()
    assert kw["hits"][0]["note_id"] == note_ids["mem"]

    # Vector-only mode works
    vec = (
        await client.post(
            "/api/v1/search",
            json={"vault_id": vault_id, "query": "importance recency confidence", "mode": "vector"},
            headers=headers,
        )
    ).json()
    assert vec["hits"][0]["note_id"] == note_ids["mem"]

    # Deleting a note excludes it immediately from hybrid search
    await client.delete(f"/api/v1/notes/{note_ids['sec']}", headers=headers)
    after_del = (
        await client.post(
            "/api/v1/search",
            json={"vault_id": vault_id, "query": "localhost 127.0.0.1 PRIVACY_MODE"},
            headers=headers,
        )
    ).json()
    assert all(h["note_id"] != note_ids["sec"] for h in after_del["hits"])


@pytest.mark.asyncio
async def test_rag_chat_citations_insufficient_evidence_and_followup(
    client: AsyncClient,
) -> None:
    headers, vault_id, note_ids = await _seed_vault_with_notes(client)

    conv = (
        await client.post(
            "/api/v1/chat/conversations",
            json={"vault_id": vault_id, "title": "Memory Q&A"},
            headers=headers,
        )
    ).json()
    conv_id = conv["id"]

    # 1. Grounded question returns verified citation pointing to actual note
    ask1 = (
        await client.post(
            f"/api/v1/chat/conversations/{conv_id}/ask",
            json={"question": "What are the four memory categories in NEXUS?"},
            headers=headers,
        )
    ).json()
    assert ask1["sufficient_evidence"] is True
    assert len(ask1["citations"]) >= 1
    assert ask1["citations"][0]["note_id"] == note_ids["mem"]
    assert ask1["citations"][0]["relative_path"] == "Architecture/Memory.md"
    assert "[S1]" in ask1["answer"]
    assert ask1["retrieved_facts_note"]
    assert isinstance(ask1["suggestions"], list)

    # 2. Short follow-up question inherits prior conversation context in rewritten_query
    ask2 = (
        await client.post(
            f"/api/v1/chat/conversations/{conv_id}/ask",
            json={"question": "How is it scored?"},
            headers=headers,
        )
    ).json()
    assert "memory" in ask2["rewritten_query"].lower()
    assert ask2["sufficient_evidence"] is True

    # 3. Unrelated question clearly reports insufficient evidence with zero fabricated citations
    ask3 = (
        await client.post(
            f"/api/v1/chat/conversations/{conv_id}/ask",
            json={
                "question": "Explain medieval submarine thermodynamics recipe",
                "min_evidence_score": 0.4,
            },
            headers=headers,
        )
    ).json()
    assert ask3["sufficient_evidence"] is False
    assert ask3["citations"] == []
    assert "insufficient evidence" in ask3["answer"].lower()

    # 4. Messages persisted cleanly (3 user + 3 assistant = 6)
    msgs = (
        await client.get(f"/api/v1/chat/conversations/{conv_id}/messages", headers=headers)
    ).json()
    assert len(msgs) == 6
    assert [m["role"] for m in msgs] == ["user", "assistant"] * 3

    # 5. Cross-user conversation isolation
    await client.post(
        "/api/v1/auth/register",
        json={"email": "rag2@example.com", "username": "rag_other", "password": "StrongPassword123!"},
    )
    tok2 = (
        await client.post(
            "/api/v1/auth/login",
            json={"email": "rag2@example.com", "password": "StrongPassword123!"},
        )
    ).json()["access_token"]
    assert (
        await client.get(
            f"/api/v1/chat/conversations/{conv_id}/messages",
            headers={"Authorization": f"Bearer {tok2}"},
        )
    ).status_code == 404
