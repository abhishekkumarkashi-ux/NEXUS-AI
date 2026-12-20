import pytest
from app.db.base import Base
from app.models.core import AuditLog
from app.models.knowledge import NoteVersion
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


async def _register_and_login(client: AsyncClient, email: str, username: str, password: str) -> str:
    reg = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "username": username, "password": password},
    )
    assert reg.status_code == 201
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
    )
    assert login.status_code == 200
    return login.json()["access_token"]


@pytest.mark.asyncio
async def test_all_17_tables_registered() -> None:
    expected = {
        "users",
        "vaults",
        "notes",
        "note_versions",
        "chunks",
        "memories",
        "memory_sources",
        "entities",
        "relationships",
        "projects",
        "conversations",
        "messages",
        "agent_runs",
        "agent_actions",
        "tasks",
        "memory_reviews",
        "audit_logs",
    }
    assert expected.issubset(set(Base.metadata.tables.keys()))


@pytest.mark.asyncio
async def test_auth_lifecycle_and_enforcement(
    client: AsyncClient, test_user_payload: dict[str, str], db_session: AsyncSession
) -> None:
    # Unauthenticated request rejected
    unauth = await client.get("/api/v1/auth/me")
    assert unauth.status_code == 401

    token = await _register_and_login(client, **test_user_payload)
    headers = {"Authorization": f"Bearer {token}"}

    # Duplicate registration rejected
    dup = await client.post("/api/v1/auth/register", json=test_user_payload)
    assert dup.status_code == 409

    # Authenticated /me works
    me = await client.get("/api/v1/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["email"] == test_user_payload["email"]

    # Invalid password rejected
    bad = await client.post(
        "/api/v1/auth/login",
        json={"email": test_user_payload["email"], "password": "wrong"},
    )
    assert bad.status_code == 401

    # Audit logs recorded
    logs = (await db_session.execute(select(AuditLog))).scalars().all()
    actions = {log.action for log in logs}
    assert {"auth.register", "auth.login"}.issubset(actions)


@pytest.mark.asyncio
async def test_vault_note_versioning_project_task_crud(
    client: AsyncClient, test_user_payload: dict[str, str], db_session: AsyncSession
) -> None:
    token = await _register_and_login(client, **test_user_payload)
    headers = {"Authorization": f"Bearer {token}"}

    # Vault create / list / get / update
    v_res = await client.post(
        "/api/v1/vaults",
        json={"name": "Second Brain", "description": "Primary Obsidian vault"},
        headers=headers,
    )
    assert v_res.status_code == 201
    vault_id = v_res.json()["id"]

    v_list = await client.get("/api/v1/vaults", headers=headers)
    assert v_list.status_code == 200
    assert len(v_list.json()) == 1

    # Note path traversal blocked
    bad_note = await client.post(
        "/api/v1/notes",
        json={
            "vault_id": vault_id,
            "relative_path": "../secret.md",
            "title": "Evil",
            "content": "nope",
        },
        headers=headers,
    )
    assert bad_note.status_code == 400

    # Note create -> update (creates version 2) -> soft delete
    n_res = await client.post(
        "/api/v1/notes",
        json={
            "vault_id": vault_id,
            "relative_path": "Architecture/NEXUS.md",
            "title": "NEXUS Architecture",
            "content": "# NEXUS\nAdaptive memory engine.",
            "tags_json": ["ai", "memory"],
        },
        headers=headers,
    )
    assert n_res.status_code == 201
    note_id = n_res.json()["id"]
    first_hash = n_res.json()["content_hash"]

    n_upd = await client.patch(
        f"/api/v1/notes/{note_id}",
        json={
            "content": "# NEXUS\nAdaptive memory engine v2 with hybrid RAG.",
            "change_summary": "Added hybrid RAG section",
        },
        headers=headers,
    )
    assert n_upd.status_code == 200
    assert n_upd.json()["content_hash"] != first_hash

    versions = (
        await db_session.execute(select(NoteVersion).where(NoteVersion.note_id == note_id))
    ).scalars().all()
    assert len(versions) == 2

    # Project & Task CRUD
    p_res = await client.post(
        "/api/v1/projects",
        json={"vault_id": vault_id, "name": "NEXUS Core", "objectives_json": ["Ship Phase 1"]},
        headers=headers,
    )
    assert p_res.status_code == 201
    project_id = p_res.json()["id"]

    t_res = await client.post(
        "/api/v1/tasks",
        json={
            "vault_id": vault_id,
            "project_id": project_id,
            "title": "Verify migrations",
            "priority": "high",
        },
        headers=headers,
    )
    assert t_res.status_code == 201
    task_id = t_res.json()["id"]

    t_upd = await client.patch(
        f"/api/v1/tasks/{task_id}", json={"status": "done"}, headers=headers
    )
    assert t_upd.status_code == 200
    assert t_upd.json()["status"] == "done"

    # Cross-user ownership isolation
    other_token = await _register_and_login(
        client, "bob@example.com", "bob_nexus", "OtherPassword123!"
    )
    other_headers = {"Authorization": f"Bearer {other_token}"}
    assert (await client.get(f"/api/v1/vaults/{vault_id}", headers=other_headers)).status_code == 404
    assert (await client.get(f"/api/v1/notes/{note_id}", headers=other_headers)).status_code == 404

    # Soft delete note
    n_del = await client.delete(f"/api/v1/notes/{note_id}", headers=headers)
    assert n_del.status_code == 204
    active_notes = await client.get(f"/api/v1/notes?vault_id={vault_id}", headers=headers)
    assert len(active_notes.json()) == 0
