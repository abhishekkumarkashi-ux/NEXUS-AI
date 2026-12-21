import pytest
from app.engines.answer_engine import ExtractiveAnswerEngine
from app.engines.retrieval import build_query_plan
from app.engines.vector_store import LocalVectorStore
from app.models.core import User
from app.models.knowledge import Chunk
from app.providers.embedding import LocalHashEmbeddingProvider
from app.services import rag_service, workspace_service
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

_NOTE_A = (
    "# Frequency Array for Characters in C++\n"
    "Use an integer array freq[26] to count uppercase and lowercase character frequencies in C++.\n"
    "For lowercase characters use freq[ch - 'a']++ and for uppercase characters use freq[ch - 'A']++.\n"
)
_NOTE_B = (
    "# Python Decorators\n"
    "Python decorators wrap a function with another function using the @decorator syntax.\n"
    "Function wrappers add logging, caching, or authentication without modifying the wrapped function body.\n"
)
_NOTE_C = (
    "# Dijkstra Shortest Path Algorithm\n"
    "Dijkstra's algorithm finds the shortest path from a source vertex in a graph with non-negative edge weights.\n"
    "It maintains a priority queue (min-heap) and relaxes outgoing edges greedily.\n"
)
_NOTE_D = (
    "# Autonomous Robot Obstacle Detection with LiDAR\n"
    "LiDAR emits pulsed laser beams to measure distance to surrounding obstacles in a 3D point cloud.\n"
    "The autonomous robot segments ground points and clusters obstacle returns to plan collision-free paths.\n"
)

_NOTES = [
    ("C++/Frequency Arrays.md", "Frequency Array for Characters in C++", _NOTE_A),
    ("Python/Decorators.md", "Python Decorators", _NOTE_B),
    ("Algorithms/Dijkstra.md", "Dijkstra Shortest Path Algorithm", _NOTE_C),
    ("Robotics/LiDAR.md", "Autonomous Robot Obstacle Detection with LiDAR", _NOTE_D),
]


class _CapturingAnswerEngine(ExtractiveAnswerEngine):
    def __init__(self) -> None:
        super().__init__()
        self.calls: list[tuple[str, list[str]]] = []

    def build_answer(self, **kwargs):  # type: ignore[override]
        self.calls.append((kwargs["question"], [c.relative_path for c in kwargs["candidates"]]))
        return super().build_answer(**kwargs)


async def _register_and_sync_four_notes(
    client: AsyncClient, email: str, username: str
) -> tuple[dict[str, str], str]:
    reg = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "username": username, "password": "StrongPassword123!"},
    )
    assert reg.status_code == 201
    tok = (
        await client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": "StrongPassword123!"},
        )
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {tok}"}
    vault_id = (
        await client.post("/api/v1/vaults", json={"name": "RegressionVault"}, headers=headers)
    ).json()["id"]

    batch = await client.post(
        f"/api/v1/vaults/{vault_id}/sync/batch",
        json={
            "events": [
                {
                    "event_type": "create",
                    "relative_path": path,
                    "title": title,
                    "content": content,
                }
                for path, title, content in _NOTES
            ]
        },
        headers=headers,
    )
    assert batch.status_code == 200
    assert batch.json()["processed"] == 4
    assert batch.json()["errors"] == 0
    return headers, vault_id


@pytest.mark.asyncio
async def test_sync_creates_chunks_and_vectors_immediately(
    client: AsyncClient, db_session: AsyncSession, isolated_vector_store: LocalVectorStore
) -> None:
    """Fails before fix: sync_service set last_indexed_at without creating chunks or vectors."""
    headers, vault_id = await _register_and_sync_four_notes(
        client, "rag_sync@example.com", "rag_sync_u"
    )
    chunk_count = (
        await db_session.execute(select(func.count(Chunk.id)).where(Chunk.vault_id == vault_id))
    ).scalar_one()
    assert chunk_count >= 4
    assert isolated_vector_store.count(vault_id) >= 4

    status = (await client.get(f"/api/v1/vaults/{vault_id}/sync/status", headers=headers)).json()
    assert status["active_notes"] == 4
    assert status["indexed_notes"] == 4

    # Modifying a note immediately re-indexes new content (no stale chunks/vectors left behind)
    mod = await client.post(
        f"/api/v1/vaults/{vault_id}/sync/event",
        json={
            "event_type": "modify",
            "relative_path": "Python/Decorators.md",
            "title": "Python Decorators",
            "content": _NOTE_B + "\nUse functools.wraps to preserve function metadata.\n",
        },
        headers=headers,
    )
    assert mod.status_code == 200
    srch = await client.post(
        "/api/v1/search",
        json={"vault_id": vault_id, "query": "functools.wraps metadata", "mode": "hybrid"},
        headers=headers,
    )
    assert srch.status_code == 200
    assert srch.json()["hits"][0]["relative_path"] == "Python/Decorators.md"


def test_query_plan_does_not_bleed_unrelated_conversation_history() -> None:
    """Fails before fix: short standalone questions inherited prior turn terms and bogus 's' plurals."""
    plan = build_query_plan(
        "What are Python decorators?",
        conversation_context=[
            "Explain uppercase and lowercase character frequency arrays in C++."
        ],
    )
    assert plan.followup_context_used is False
    for leaked in ("uppercase", "lowercase", "frequency", "array"):
        assert leaked not in plan.embedding_query
        assert leaked not in plan.rewritten_query
    assert "frequencys" not in plan.rewritten_query
    assert "titleds" not in plan.rewritten_query

    # Genuine follow-up with anaphoric cue DOES pull context
    followup = build_query_plan(
        "Give examples of it",
        conversation_context=["What are Python decorators?"],
    )
    assert followup.followup_context_used is True
    assert "python" in followup.embedding_query


@pytest.mark.asyncio
async def test_distinct_questions_return_distinct_relevant_answers_in_same_conversation(
    client: AsyncClient,
) -> None:
    headers, vault_id = await _register_and_sync_four_notes(
        client, "rag_distinct@example.com", "rag_distinct_u"
    )
    conv_id = (
        await client.post(
            "/api/v1/chat/conversations",
            json={"vault_id": vault_id, "title": "Multi-topic regression"},
            headers=headers,
        )
    ).json()["id"]

    cases = [
        ("Explain uppercase character frequency arrays in C++.", "C++/Frequency Arrays.md", "freq"),
        ("What are Python decorators?", "Python/Decorators.md", "decorator"),
        ("Explain Dijkstra's algorithm.", "Algorithms/Dijkstra.md", "dijkstra"),
        ("How does LiDAR help a robot detect obstacles?", "Robotics/LiDAR.md", "lidar"),
    ]
    answers: list[str] = []
    for question, expected_path, expected_term in cases:
        res = await client.post(
            f"/api/v1/chat/conversations/{conv_id}/ask",
            json={"question": question, "mode": "hybrid"},
            headers=headers,
        )
        assert res.status_code == 200
        body = res.json()
        assert body["sufficient_evidence"] is True, f"False insufficient evidence for: {question}"
        assert body["citations"], f"Missing citations for: {question}"
        assert body["citations"][0]["relative_path"] == expected_path
        assert expected_term in body["answer"].lower()
        answers.append(body["answer"])

    # Every question in the same conversation must produce a unique grounded answer
    assert len(set(answers)) == 4

    # Repeating a question gives consistent top citation
    repeat = (
        await client.post(
            f"/api/v1/chat/conversations/{conv_id}/ask",
            json={"question": "What are Python decorators?", "mode": "hybrid"},
            headers=headers,
        )
    ).json()
    assert repeat["sufficient_evidence"] is True
    assert repeat["citations"][0]["relative_path"] == "Python/Decorators.md"

    # Unrelated missing topic genuinely reports insufficient evidence
    missing = (
        await client.post(
            f"/api/v1/chat/conversations/{conv_id}/ask",
            json={"question": "Explain sourdough bread fermentation temperature schedules.", "mode": "hybrid"},
            headers=headers,
        )
    ).json()
    assert missing["sufficient_evidence"] is False
    assert missing["citations"] == []


@pytest.mark.asyncio
async def test_answer_engine_receives_distinct_queries_and_no_llm_metadata(
    client: AsyncClient, db_session: AsyncSession, isolated_vector_store: LocalVectorStore
) -> None:
    headers, vault_id = await _register_and_sync_four_notes(
        client, "rag_llm@example.com", "rag_llm_u"
    )
    user = (await db_session.execute(select(User).where(User.email == "rag_llm@example.com"))).scalar_one()
    conv = await rag_service.create_conversation(db_session, user, vault_id, "Extractive Check")
    embedder = LocalHashEmbeddingProvider()
    engine = _CapturingAnswerEngine()

    r1 = await rag_service.ask_question(
        db_session, user, conv.id, "What are Python decorators?",
        embedding_provider=embedder, vector_store=isolated_vector_store, answer_engine=engine,
    )
    r2 = await rag_service.ask_question(
        db_session, user, conv.id, "How does LiDAR help a robot detect obstacles?",
        embedding_provider=embedder, vector_store=isolated_vector_store, answer_engine=engine,
    )
    r3 = await rag_service.ask_question(
        db_session, user, conv.id, "Explain Dijkstra's algorithm.",
        embedding_provider=embedder, vector_store=isolated_vector_store, answer_engine=engine,
    )
    assert len(engine.calls) == 3
    assert engine.calls[0][0] == "What are Python decorators?"
    assert engine.calls[0][1][0] == "Python/Decorators.md"
    assert engine.calls[1][0] == "How does LiDAR help a robot detect obstacles?"
    assert engine.calls[1][1][0] == "Robotics/LiDAR.md"
    assert engine.calls[2][0] == "Explain Dijkstra's algorithm."
    assert engine.calls[2][1][0] == "Algorithms/Dijkstra.md"

    assert r1.answer_mode == "extractive"
    assert r2.answer_engine == "extractive_engine"
    assert r3.retrieval.fusion == "rrf"
    assert r3.retrieval.vector_search is True
    assert r3.retrieval.keyword_search is True
    assert "dijkstra" in r3.answer.lower()
    assert "lidar" not in r3.answer.lower()

    msgs = await rag_service.list_messages(db_session, user, conv.id)
    assert msgs[-1].metadata_json["answer_mode"] == "extractive"
    assert msgs[-1].metadata_json["answer_engine"] == "extractive_engine"
    assert "fallback_used" not in msgs[-1].metadata_json
    assert "generation_error" not in msgs[-1].metadata_json


@pytest.mark.asyncio
async def test_unchanged_sync_repairs_legacy_note_missing_chunks(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    """Fails before fix: previously synced notes with content_hash match & 0 chunks stayed unindexed forever."""
    headers, vault_id = await _register_and_sync_four_notes(
        client, "rag_repair@example.com", "rag_repair_u"
    )
    # Simulate legacy bug: delete chunks for one note while leaving content_hash & last_indexed_at intact
    note = (await workspace_service.list_notes(db_session, (await db_session.execute(select(User).where(User.email == "rag_repair@example.com"))).scalar_one(), vault_id=vault_id))[0]
    await db_session.execute(Chunk.__table__.delete().where(Chunk.note_id == note.id))
    await db_session.commit()

    # Re-sending identical content via sync repairs the missing chunks automatically
    res = await client.post(
        f"/api/v1/vaults/{vault_id}/sync/event",
        json={
            "event_type": "modify",
            "relative_path": note.relative_path,
            "title": note.title,
            "content": note.content,
        },
        headers=headers,
    )
    assert res.status_code == 200
    repaired_chunks = (
        await db_session.execute(select(func.count(Chunk.id)).where(Chunk.note_id == note.id))
    ).scalar_one()
    assert repaired_chunks >= 1
