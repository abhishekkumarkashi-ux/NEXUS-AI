import pytest
from app.models.agents import AgentAction, AgentRun
from app.models.memory import Memory, MemoryReview
from app.services.workspace_service import compute_content_hash
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession


async def _setup_user_and_vault(
    client: AsyncClient, email: str, username: str, vault_name: str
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
        await client.post("/api/v1/vaults", json={"name": vault_name}, headers=headers)
    ).json()["id"]
    return headers, vault_id


@pytest.mark.asyncio
async def test_incremental_sync_lifecycle_and_metadata_preservation(
    client: AsyncClient,
) -> None:
    headers, vault_id = await _setup_user_and_vault(
        client, "sync@example.com", "sync_user", "ObsidianMain"
    )
    md_content = (
        "---\n"
        "title: Adaptive Memory\n"
        "tags: [ai, knowledge]\n"
        "status: evergreen\n"
        "---\n"
        "# Adaptive Memory\n"
        "Connects with [[Knowledge Graph]] and [[Hybrid RAG|RAG]]. #memory/core\n"
        "```python\n"
        "#not_a_tag [[NotALink]]\n"
        "```\n"
    )

    # 1. Create event
    res1 = await client.post(
        f"/api/v1/vaults/{vault_id}/sync/event",
        json={
            "event_id": "evt-001",
            "event_type": "create",
            "relative_path": "Concepts/Adaptive Memory.md",
            "content": md_content,
            "content_hash": compute_content_hash(md_content),
        },
        headers=headers,
    )
    assert res1.status_code == 200
    body1 = res1.json()
    assert body1["status"] == "created"
    assert body1["version_number"] == 1
    note_id = body1["note_id"]

    # Raw frontmatter and wikilinks preserved untouched
    note = (await client.get(f"/api/v1/notes/{note_id}", headers=headers)).json()
    assert note["content"] == md_content
    assert note["frontmatter_json"]["status"] == "evergreen"
    assert note["frontmatter_json"]["_wikilinks"] == ["Knowledge Graph", "Hybrid RAG"]
    assert set(note["tags_json"]) == {"ai", "knowledge", "memory/core"}

    # 2. Duplicate event_id skipped
    dup = await client.post(
        f"/api/v1/vaults/{vault_id}/sync/event",
        json={
            "event_id": "evt-001",
            "event_type": "create",
            "relative_path": "Concepts/Adaptive Memory.md",
            "content": md_content,
        },
        headers=headers,
    )
    assert dup.status_code == 200
    assert dup.json()["status"] == "duplicate_skipped"

    # 3. Modify with identical content -> unchanged (no version bump)
    unchanged = await client.post(
        f"/api/v1/vaults/{vault_id}/sync/event",
        json={
            "event_id": "evt-002",
            "event_type": "modify",
            "relative_path": "Concepts/Adaptive Memory.md",
            "content": md_content,
        },
        headers=headers,
    )
    assert unchanged.status_code == 200
    assert unchanged.json()["status"] == "unchanged"
    assert unchanged.json()["version_number"] == 1

    # 4. Bad content_hash rejected
    bad_hash = await client.post(
        f"/api/v1/vaults/{vault_id}/sync/event",
        json={
            "event_type": "modify",
            "relative_path": "Concepts/Adaptive Memory.md",
            "content": "changed",
            "content_hash": "0" * 64,
        },
        headers=headers,
    )
    assert bad_hash.status_code == 400

    # 5. Real modify -> version 2
    updated_md = md_content + "\nAdded scoring factors.\n"
    mod = await client.post(
        f"/api/v1/vaults/{vault_id}/sync/event",
        json={
            "event_id": "evt-003",
            "event_type": "modify",
            "relative_path": "Concepts/Adaptive Memory.md",
            "content": updated_md,
        },
        headers=headers,
    )
    assert mod.status_code == 200
    assert mod.json()["status"] == "updated"
    assert mod.json()["version_number"] == 2

    # 6. Rename preserves exact note_id and version history
    ren = await client.post(
        f"/api/v1/vaults/{vault_id}/sync/event",
        json={
            "event_id": "evt-004",
            "event_type": "rename",
            "old_relative_path": "Concepts/Adaptive Memory.md",
            "relative_path": "Engine/Adaptive Memory Engine.md",
        },
        headers=headers,
    )
    assert ren.status_code == 200
    assert ren.json()["status"] == "renamed"
    assert ren.json()["note_id"] == note_id
    assert ren.json()["version_number"] == 2

    # 7. Delete marks deleted & excludes from active list
    dele = await client.post(
        f"/api/v1/vaults/{vault_id}/sync/event",
        json={
            "event_id": "evt-005",
            "event_type": "delete",
            "relative_path": "Engine/Adaptive Memory Engine.md",
        },
        headers=headers,
    )
    assert dele.status_code == 200
    assert dele.json()["status"] == "deleted"
    assert len((await client.get(f"/api/v1/notes?vault_id={vault_id}", headers=headers)).json()) == 0

    status = (await client.get(f"/api/v1/vaults/{vault_id}/sync/status", headers=headers)).json()
    assert status["active_notes"] == 0
    assert status["deleted_notes"] == 1
    assert status["total_versions"] == 2

    # 8. Re-create restores the note cleanly with version 3
    restore = await client.post(
        f"/api/v1/vaults/{vault_id}/sync/event",
        json={
            "event_id": "evt-006",
            "event_type": "create",
            "relative_path": "Engine/Adaptive Memory Engine.md",
            "content": updated_md,
        },
        headers=headers,
    )
    assert restore.status_code == 200
    assert restore.json()["status"] == "updated"
    assert restore.json()["note_id"] == note_id
    assert restore.json()["version_number"] == 3


@pytest.mark.asyncio
async def test_batch_sync_partial_error_and_cross_user_isolation(client: AsyncClient) -> None:
    alice, vault_id = await _setup_user_and_vault(
        client, "batch_a@example.com", "batch_alice", "AliceVault"
    )
    bob, _ = await _setup_user_and_vault(
        client, "batch_b@example.com", "batch_bob", "BobVault"
    )

    batch = await client.post(
        f"/api/v1/vaults/{vault_id}/sync/batch",
        json={
            "events": [
                {
                    "event_type": "create",
                    "relative_path": "Notes/One.md",
                    "content": "# One\nFirst note.",
                },
                {
                    "event_type": "create",
                    "relative_path": "../escape.md",
                    "content": "should fail",
                },
                {
                    "event_type": "delete",
                    "relative_path": "Notes/DoesNotExist.md",
                },
                {
                    "event_type": "create",
                    "relative_path": "Notes/Two.md",
                    "content": "# Two\nSecond note.",
                },
            ]
        },
        headers=alice,
    )
    assert batch.status_code == 200
    data = batch.json()
    assert data["processed"] == 2
    assert data["errors"] == 1
    assert data["skipped"] == 1

    # Bob cannot sync into or read status of Alice's vault
    assert (
        await client.get(f"/api/v1/vaults/{vault_id}/sync/status", headers=bob)
    ).status_code == 404
    assert (
        await client.post(
            f"/api/v1/vaults/{vault_id}/sync/event",
            json={"event_type": "create", "relative_path": "hack.md", "content": "x"},
            headers=bob,
        )
    ).status_code == 404


@pytest.mark.asyncio
async def test_sidebar_suggestions_returns_real_pending_items(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    headers, vault_id = await _setup_user_and_vault(
        client, "sug@example.com", "sug_user", "SugVault"
    )

    mem = Memory(
        vault_id=vault_id,
        category="semantic",
        title="FastAPI Architecture",
        content="Uses async SQLAlchemy and thin routers.",
    )
    db_session.add(mem)
    await db_session.flush()
    db_session.add(
        MemoryReview(
            memory_id=mem.id,
            review_type="expiration",
            status="pending",
            reason="Memory has not been reviewed in 90 days.",
        )
    )

    run = AgentRun(
        vault_id=vault_id,
        agent_name="maintenance",
        task_type="dedup",
        status="awaiting_approval",
    )
    db_session.add(run)
    await db_session.flush()
    db_session.add(
        AgentAction(
            agent_run_id=run.id,
            action_type="merge_notes",
            target_path="Notes/Dup.md",
            description="Proposed consolidation of overlapping notes.",
            requires_approval=True,
            approval_status="pending",
        )
    )
    await db_session.commit()

    res = await client.get(f"/api/v1/vaults/{vault_id}/suggestions", headers=headers)
    assert res.status_code == 200
    items = res.json()
    assert len(items) == 2
    kinds = {item["kind"] for item in items}
    assert kinds == {"memory_review", "agent_action"}
