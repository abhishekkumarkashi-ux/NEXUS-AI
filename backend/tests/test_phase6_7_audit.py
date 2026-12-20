import pytest
from httpx import AsyncClient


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
async def test_phase6_soft_deleted_notes_excluded_from_graph(client: AsyncClient) -> None:
    headers, vault_id = await _register_vault(client, "p6a@example.com", "p6a_u", "P6Audit")
    n1 = (
        await client.post(
            "/api/v1/notes",
            json={
                "vault_id": vault_id,
                "relative_path": "Arch/Gone.md",
                "title": "Temporary Design",
                "content": "FastAPI uses SQLite and depends on Pydantic for schema validation.",
            },
            headers=headers,
        )
    ).json()["id"]
    await client.post(f"/api/v1/graph/extract/{n1}", headers=headers)

    before_sub = (
        await client.get(f"/api/v1/graph/subgraph?vault_id={vault_id}", headers=headers)
    ).json()
    assert before_sub["edge_count"] >= 1

    # Soft-delete source note -> its edges vanish from subgraph and list_relationships
    await client.delete(f"/api/v1/notes/{n1}", headers=headers)

    after_sub = (
        await client.get(f"/api/v1/graph/subgraph?vault_id={vault_id}", headers=headers)
    ).json()
    assert after_sub["edge_count"] == 0

    after_rels = (
        await client.get(f"/api/v1/graph/relationships?vault_id={vault_id}", headers=headers)
    ).json()
    assert after_rels == []


@pytest.mark.asyncio
async def test_phase7_double_resolve_superseded_evolution_and_isolation(
    client: AsyncClient,
) -> None:
    alice, v1 = await _register_vault(client, "p7a@example.com", "p7a_u", "P7Alice")
    bob, _ = await _register_vault(client, "p7b@example.com", "p7b_u", "P7Bob")

    # Word-boundary marker check: 'mastodon' should NOT trigger 'todo' stub warning
    await client.post(
        "/api/v1/notes",
        json={
            "vault_id": v1,
            "relative_path": "Notes/Full.md",
            "title": "Full Article",
            "content": (
                "Mastodon is a decentralized social network protocol that supports federated servers, "
                "chronological timelines, custom moderation policies, independent communities, and "
                "open web standards across many self hosted instances worldwide today."
            ),
        },
        headers=alice,
    )
    gaps = (await client.get(f"/api/v1/intelligence/gaps?vault_id={v1}", headers=alice)).json()
    assert all(g["topic"] != "Full Article" for g in gaps)

    # Superseded memory version excluded from temporal evolution active entries
    mem = (
        await client.post(
            "/api/v1/memories",
            json={
                "vault_id": v1,
                "category": "semantic",
                "title": "Caching Rule",
                "content": "Always cache read-only responses in local memory.",
            },
            headers=alice,
        )
    ).json()
    v2 = (
        await client.patch(
            f"/api/v1/memories/{mem['id']}",
            json={"content": "Never cache read-only responses in local memory."},
            headers=alice,
        )
    ).json()
    evo = (await client.get(f"/api/v1/intelligence/evolution?vault_id={v1}", headers=alice)).json()
    mem_ids_in_evo = {e["item_id"] for e in evo["entries"] if e["item_type"] == "memory"}
    assert v2["id"] in mem_ids_in_evo
    assert mem["id"] not in mem_ids_in_evo

    # Create explicit contradiction and verify double-resolve returns 409
    await client.post(
        "/api/v1/memories",
        json={
            "vault_id": v1,
            "category": "semantic",
            "title": "Caching Rule",
            "content": "Always cache read-only responses in local memory.",
        },
        headers=alice,
    )
    contras = (
        await client.get(f"/api/v1/intelligence/contradictions?vault_id={v1}", headers=alice)
    ).json()
    assert contras and contras[0]["review_id"]
    rev_id = contras[0]["review_id"]

    first = await client.post(
        f"/api/v1/intelligence/contradictions/{rev_id}/resolve",
        json={"resolution": "keep_both"},
        headers=alice,
    )
    assert first.status_code == 200
    second = await client.post(
        f"/api/v1/intelligence/contradictions/{rev_id}/resolve",
        json={"resolution": "keep_a"},
        headers=alice,
    )
    assert second.status_code == 409

    # Cross-user isolation across intelligence endpoints
    for ep in ("health-report", "gaps", "contradictions", "consolidations", "evolution", "cross-project", "recommendations"):
        res = await client.get(f"/api/v1/intelligence/{ep}?vault_id={v1}", headers=bob)
        assert res.status_code == 404, f"Expected 404 on {ep}, got {res.status_code}"
    assert (
        await client.post(
            f"/api/v1/intelligence/recommendations/dismiss?vault_id={v1}",
            json={"rec_id": "rec_fake"},
            headers=bob,
        )
    ).status_code == 404
