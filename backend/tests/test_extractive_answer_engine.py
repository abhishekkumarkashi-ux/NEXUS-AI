import httpx
import pytest
from app.core.config import Settings
from app.engines.answer_engine import ExtractiveAnswerEngine, extract_technical_tokens
from app.engines.retrieval import RetrievalCandidate
from app.engines.vector_store import LocalVectorStore
from app.models.knowledge import Chunk
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession


def _make_cand(
    chunk_id: str,
    note_id: str,
    path: str,
    title: str,
    content: str,
    heading: str = "",
    rerank: float = 0.85,
    kw: float = 0.9,
    vec: float = 0.75,
) -> RetrievalCandidate:
    return RetrievalCandidate(
        chunk_id=chunk_id,
        note_id=note_id,
        relative_path=path,
        title=title,
        heading_hierarchy=heading,
        content=content,
        source_type="markdown",
        tags=[],
        chunk_index=0,
        vector_score=vec,
        keyword_score=kw,
        rrf_score=0.03,
        rerank_score=rerank,
    )


def test_technical_tokens_preserved() -> None:
    toks = extract_technical_tokens("C++ and C# use SQL with BFS, DFS, API, HTTP, and freq_arr.")
    for expected in ("c++", "c#", "sql", "bfs", "dfs", "api", "http", "freq_arr"):
        assert expected in toks


def test_extracts_relevant_sentences_dedups_and_preserves_code() -> None:
    engine = ExtractiveAnswerEngine()
    content = (
        "# Frequency Array\n"
        "- Use freq[26] to count lowercase letters in C++.\n"
        "- Use freq[26] to count lowercase letters in C++.\n"
        "For uppercase letters subtract ASCII 'A' from each character.\n"
        "```cpp\n"
        "int freq[26] = {0};\n"
        "for (char ch : s) freq[ch - 'a']++;\n"
        "```\n"
    )
    cand = _make_cand("c1", "n1", "C++/Freq.md", "Frequency Array in C++", content, "Frequency Array")
    res = engine.build_answer(
        question="Show C++ code example for frequency array",
        rewritten_query="c++ code frequency array",
        candidates=[cand],
        citation_labels_by_chunk={"c1": "S1"},
    )
    assert res.sufficient_evidence is True
    assert res.answer_mode == "extractive"
    assert res.answer.count("freq[26] to count lowercase letters") == 1
    assert "```cpp" in res.answer
    assert "int freq[26] = {0};" in res.answer
    assert "[S1]" in res.answer


def test_deterministic_output_for_identical_inputs() -> None:
    engine = ExtractiveAnswerEngine()
    cand = _make_cand(
        "c1",
        "n1",
        "Algorithms/Dijkstra.md",
        "Dijkstra",
        "Dijkstra finds shortest paths in graphs with non-negative weights. It uses a priority queue.",
    )
    r1 = engine.build_answer(
        question="Explain Dijkstra algorithm",
        rewritten_query="dijkstra algorithm",
        candidates=[cand],
        citation_labels_by_chunk={"c1": "S1"},
    )
    r2 = engine.build_answer(
        question="Explain Dijkstra algorithm",
        rewritten_query="dijkstra algorithm",
        candidates=[cand],
        citation_labels_by_chunk={"c1": "S1"},
    )
    assert r1.answer == r2.answer
    assert [u.text for u in r1.evidence] == [u.text for u in r2.evidence]


def test_multipart_and_comparison_questions() -> None:
    engine = ExtractiveAnswerEngine()
    c1 = _make_cand(
        "c1",
        "n1",
        "Algo/BFS.md",
        "BFS",
        "BFS explores neighbors level by level using a FIFO queue.",
    )
    c2 = _make_cand(
        "c2",
        "n2",
        "Algo/DFS.md",
        "DFS",
        "DFS explores deeply along each branch using recursion or a stack.",
    )
    comp = engine.build_answer(
        question="Compare BFS and DFS",
        rewritten_query="bfs dfs",
        candidates=[c1, c2],
        citation_labels_by_chunk={"c1": "S1", "c2": "S2"},
    )
    assert comp.sufficient_evidence is True
    assert "FIFO queue" in comp.answer
    assert "recursion or a stack" in comp.answer

    multi = engine.build_answer(
        question="How does BFS work? What is sourdough fermentation?",
        rewritten_query="bfs work sourdough fermentation",
        candidates=[c1],
        citation_labels_by_chunk={"c1": "S1"},
    )
    assert len(multi.subquestion_coverage) == 2
    assert multi.subquestion_coverage[0].covered is True
    assert multi.subquestion_coverage[1].covered is False
    assert "Missing vault evidence" in multi.answer


def test_no_llm_config_fields_exist_in_settings() -> None:
    cfg = Settings(_env_file=None)
    for removed in ("llm_provider", "llm_model", "llm_base_url", "llm_api_key", "llm_timeout_seconds"):
        assert not hasattr(cfg, removed), f"Removed setting {removed} still present"
    assert cfg.embedding_provider == "local_hash"
    assert cfg.embedding_dimension == 384


@pytest.mark.asyncio
async def test_model_independence_zero_outbound_http_and_edge_cases(
    client: AsyncClient,
    db_session: AsyncSession,
    isolated_vector_store: LocalVectorStore,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Block all outbound httpx network requests (allow only in-process ASGITransport host "test")
    orig_send = httpx.AsyncClient.send

    async def _guarded_send(self, request, *args, **kwargs):  # type: ignore[no-untyped-def]
        if request.url.host != "test":
            raise AssertionError(f"Unexpected outbound HTTP call: {request.url}")
        return await orig_send(self, request, *args, **kwargs)

    monkeypatch.setattr(httpx.AsyncClient, "send", _guarded_send)

    await client.post(
        "/api/v1/auth/register",
        json={"email": "offline@example.com", "username": "offline_u", "password": "StrongPassword123!"},
    )
    tok = (
        await client.post(
            "/api/v1/auth/login",
            json={"email": "offline@example.com", "password": "StrongPassword123!"},
        )
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {tok}"}
    vid = (await client.post("/api/v1/vaults", json={"name": "OfflineVault"}, headers=headers)).json()["id"]
    conv_id = (
        await client.post(
            "/api/v1/chat/conversations",
            json={"vault_id": vid, "title": "Offline"},
            headers=headers,
        )
    ).json()["id"]

    # Empty vault -> insufficient evidence (no crash, no network call)
    empty_ans = (
        await client.post(
            f"/api/v1/chat/conversations/{conv_id}/ask",
            json={"question": "What is LiDAR?"},
            headers=headers,
        )
    ).json()
    assert empty_ans["sufficient_evidence"] is False
    assert empty_ans["answer_mode"] == "extractive"
    assert empty_ans["citations"] == []

    # Empty note -> no chunks, still clean insufficient evidence
    await client.post(
        f"/api/v1/vaults/{vid}/sync/event",
        json={"event_type": "create", "relative_path": "Empty.md", "title": "Empty", "content": ""},
        headers=headers,
    )
    empty_note_ans = (
        await client.post(
            f"/api/v1/chat/conversations/{conv_id}/ask",
            json={"question": "What is inside Empty?"},
            headers=headers,
        )
    ).json()
    assert empty_note_ans["sufficient_evidence"] is False

    # Sync real note -> answer works completely offline with local_hash & extractive mode
    await client.post(
        f"/api/v1/vaults/{vid}/sync/event",
        json={
            "event_type": "create",
            "relative_path": "Robotics/LiDAR.md",
            "title": "LiDAR",
            "content": "# LiDAR\nLiDAR uses pulsed laser light to measure distances and detect obstacles.",
        },
        headers=headers,
    )
    ans = (
        await client.post(
            f"/api/v1/chat/conversations/{conv_id}/ask",
            json={"question": "What is LiDAR?"},
            headers=headers,
        )
    ).json()
    assert ans["sufficient_evidence"] is True
    assert ans["answer_mode"] == "extractive"
    assert ans["answer_engine"] == "extractive_engine"
    assert ans["retrieval"] == {
        "vector_search": True,
        "keyword_search": True,
        "fusion": "rrf",
        "mode": "hybrid",
    }
    assert "pulsed laser" in ans["answer"].lower()
    assert ans["citations"][0]["relative_path"] == "Robotics/LiDAR.md"

    # Missing vectors -> BM25 keyword leg still retrieves cleanly in hybrid mode
    isolated_vector_store.delete_vault(vid)
    no_vec_ans = (
        await client.post(
            f"/api/v1/chat/conversations/{conv_id}/ask",
            json={"question": "How does LiDAR measure distances?"},
            headers=headers,
        )
    ).json()
    assert no_vec_ans["sufficient_evidence"] is True
    assert "distances" in no_vec_ans["answer"].lower()

    # Missing chunks -> reports insufficient evidence cleanly
    await db_session.execute(Chunk.__table__.delete().where(Chunk.vault_id == vid))
    await db_session.commit()
    no_chunk_ans = (
        await client.post(
            f"/api/v1/chat/conversations/{conv_id}/ask",
            json={"question": "What is LiDAR?"},
            headers=headers,
        )
    ).json()
    assert no_chunk_ans["sufficient_evidence"] is False
