import pytest
from app.engines.graph import (
    extract_entities_and_relationships,
    normalize_entity_name,
)
from httpx import AsyncClient


def test_entity_normalization_aliases_and_typed_edges() -> None:
    assert normalize_entity_name("Postgres") == "postgresql"
    assert normalize_entity_name("Fast-API") == "fastapi"
    assert normalize_entity_name("Knowledge Graphs") == "knowledge graph"

    result = extract_entities_and_relationships(
        note_title="Backend Stack",
        content=(
            "FastAPI uses SQLAlchemy for persistence and depends on Pydantic for validation. "
            "See also [[Adaptive Memory]]."
        ),
        tags=["architecture"],
    )
    norms = {e.normalized_name for e in result.entities}
    assert {"backend stack", "fastapi", "sqlalchemy", "pydantic", "adaptive memory", "architecture"}.issubset(norms)

    rel_types = {r.relation_type for r in result.relationships}
    assert "USES" in rel_types or "DEPENDS_ON" in rel_types
    assert "RELATED_TO" in rel_types
    assert "PART_OF" in rel_types
    assert all(r.evidence_excerpt for r in result.relationships)
    # Low-confidence (< 0.75) edges are marked suggested
    assert any(r.status == "suggested" for r in result.relationships)


@pytest.mark.asyncio
async def test_graph_extraction_dedup_traversal_related_notes_and_isolation(
    client: AsyncClient,
) -> None:
    await client.post(
        "/api/v1/auth/register",
        json={"email": "graph@example.com", "username": "graph_user", "password": "StrongPassword123!"},
    )
    tok = (
        await client.post(
            "/api/v1/auth/login",
            json={"email": "graph@example.com", "password": "StrongPassword123!"},
        )
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {tok}"}
    vault_id = (
        await client.post("/api/v1/vaults", json={"name": "GraphVault"}, headers=headers)
    ).json()["id"]

    n1 = (
        await client.post(
            "/api/v1/notes",
            json={
                "vault_id": vault_id,
                "relative_path": "Arch/Backend.md",
                "title": "Backend API",
                "content": "FastAPI uses SQLAlchemy and SQLite for local-first storage. Connects to [[Hybrid RAG]].",
                "tags_json": ["backend"],
            },
            headers=headers,
        )
    ).json()["id"]
    n2 = (
        await client.post(
            "/api/v1/notes",
            json={
                "vault_id": vault_id,
                "relative_path": "Arch/Retrieval.md",
                "title": "Retrieval Engine",
                "content": "Hybrid RAG implements BM25 and uses Qdrant. Built with Python and FastAPI.",
                "tags_json": ["search"],
            },
            headers=headers,
        )
    ).json()["id"]

    # Extract vault incrementally
    v_ext = (
        await client.post(f"/api/v1/graph/extract-vault/{vault_id}", headers=headers)
    ).json()
    assert v_ext["notes_processed"] == 2
    assert v_ext["entities_created"] >= 5
    assert v_ext["relationships_created"] >= 5

    # Re-extracting same note skips duplicate relationships and increments mention_count
    re_ext = (
        await client.post(f"/api/v1/graph/extract/{n1}", headers=headers)
    ).json()
    assert re_ext["entities_created"] == 0
    assert re_ext["relationships_created"] == 0
    assert re_ext["relationships_skipped"] >= 1

    # Related notes discovery finds n2 from n1 via shared entities (FastAPI / Hybrid RAG)
    related = (
        await client.get(f"/api/v1/graph/related-notes/{n1}", headers=headers)
    ).json()
    assert len(related) == 1
    assert related[0]["note_id"] == n2
    assert len(related[0]["shared_entities"]) >= 1
    assert len(related[0]["evidence"]) >= 1

    # Subgraph & shortest path between SQLite and Qdrant
    entities = (
        await client.get(f"/api/v1/graph/entities?vault_id={vault_id}", headers=headers)
    ).json()
    by_norm = {e["normalized_name"]: e["id"] for e in entities}
    assert "sqlite" in by_norm and "qdrant" in by_norm

    sub = (
        await client.get(
            f"/api/v1/graph/subgraph?vault_id={vault_id}&entity_id={by_norm['fastapi']}&depth=2",
            headers=headers,
        )
    ).json()
    assert sub["node_count"] >= 4
    assert sub["edge_count"] >= 3

    path = (
        await client.get(
            f"/api/v1/graph/path?vault_id={vault_id}&source_entity_id={by_norm['sqlite']}&target_entity_id={by_norm['qdrant']}",
            headers=headers,
        )
    ).json()
    assert path["found"] is True
    assert len(path["path"]) >= 3

    # Reject a suggested relationship -> verify excluded from subgraph
    rels = (
        await client.get(
            f"/api/v1/graph/relationships?vault_id={vault_id}&status_filter=suggested",
            headers=headers,
        )
    ).json()
    assert len(rels) >= 1
    rel_id = rels[0]["id"]
    upd = (
        await client.patch(
            f"/api/v1/graph/relationships/{rel_id}",
            json={"status": "rejected"},
            headers=headers,
        )
    ).json()
    assert upd["status"] == "rejected"

    sub_after = (
        await client.get(f"/api/v1/graph/subgraph?vault_id={vault_id}", headers=headers)
    ).json()
    assert all(e["id"] != rel_id for e in sub_after["edges"])

    # Cross-user isolation
    await client.post(
        "/api/v1/auth/register",
        json={"email": "graph2@example.com", "username": "graph_other", "password": "StrongPassword123!"},
    )
    tok2 = (
        await client.post(
            "/api/v1/auth/login",
            json={"email": "graph2@example.com", "password": "StrongPassword123!"},
        )
    ).json()["access_token"]
    assert (
        await client.get(
            f"/api/v1/graph/subgraph?vault_id={vault_id}",
            headers={"Authorization": f"Bearer {tok2}"},
        )
    ).status_code == 404
