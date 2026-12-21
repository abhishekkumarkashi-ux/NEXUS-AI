from datetime import timedelta

import pytest
from app.core.config import Settings
from app.core.security import create_access_token
from app.db.session import get_db
from app.main import app
from app.models.core import AuditLog
from app.models.knowledge import Note
from app.models.workspace import Project, Task
from httpx import AsyncClient
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession


async def _auth_headers(client: AsyncClient, email: str, username: str, password: str) -> dict[str, str]:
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
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def test_production_rejects_default_secret_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SECRET_KEY", raising=False)
    with pytest.raises(ValidationError, match="SECRET_KEY"):
        Settings(_env_file=None, app_env="production")


@pytest.mark.asyncio
async def test_auth_edge_cases_and_bcrypt_limit(client: AsyncClient) -> None:
    # Password > 72 UTF-8 bytes rejected cleanly by schema
    too_long = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "long@example.com",
            "username": "long_user",
            "password": "a" * 73,
        },
    )
    assert too_long.status_code == 422

    # Tampered token rejected
    bad_sig = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": "Bearer invalid.jwt.token"},
    )
    assert bad_sig.status_code == 401

    # Expired token rejected
    expired = create_access_token("some-user-id", expires_delta=timedelta(seconds=-5))
    exp_res = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {expired}"},
    )
    assert exp_res.status_code == 401

    # Wrong scheme rejected
    wrong_scheme = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": "Basic dXNlcjpwYXNz"},
    )
    assert wrong_scheme.status_code == 401


@pytest.mark.asyncio
async def test_path_traversal_and_enum_validation(client: AsyncClient) -> None:
    headers = await _auth_headers(client, "sec@example.com", "sec_user", "SecurePass123!")
    vault_id = (
        await client.post("/api/v1/vaults", json={"name": "SecVault"}, headers=headers)
    ).json()["id"]

    bad_paths = [
        "../secret.md",
        "folder\\..\\secret.md",
        "C:/Windows/win.ini",
        "notes/bad\x00file.md",
        "///",
        "./.",
    ]
    for path in bad_paths:
        res = await client.post(
            "/api/v1/notes",
            json={"vault_id": vault_id, "relative_path": path, "title": "Bad", "content": "x"},
            headers=headers,
        )
        assert res.status_code == 400, f"Expected 400 for path {path!r}, got {res.status_code}"

    # Invalid enums return 422
    assert (
        await client.post(
            "/api/v1/notes",
            json={
                "vault_id": vault_id,
                "relative_path": "ok.md",
                "title": "Ok",
                "source_type": "invalid_type",
            },
            headers=headers,
        )
    ).status_code == 422

    assert (
        await client.post(
            "/api/v1/projects",
            json={"vault_id": vault_id, "name": "P", "status": "bogus"},
            headers=headers,
        )
    ).status_code == 422

    assert (
        await client.post(
            "/api/v1/tasks",
            json={"vault_id": vault_id, "title": "T", "priority": "urgent_invalid"},
            headers=headers,
        )
    ).status_code == 422

    # Null vault name rejected
    assert (
        await client.patch(f"/api/v1/vaults/{vault_id}", json={"name": None}, headers=headers)
    ).status_code == 400


@pytest.mark.asyncio
async def test_cross_tenant_and_cross_vault_fk_injection_blocked(client: AsyncClient) -> None:
    alice = await _auth_headers(client, "a1@example.com", "alice_fk", "StrongPass123!")
    bob = await _auth_headers(client, "b1@example.com", "bob_fk", "StrongPass123!")

    v1 = (await client.post("/api/v1/vaults", json={"name": "A1"}, headers=alice)).json()["id"]
    v2 = (await client.post("/api/v1/vaults", json={"name": "A2"}, headers=alice)).json()["id"]
    bv = (await client.post("/api/v1/vaults", json={"name": "B1"}, headers=bob)).json()["id"]

    a_proj_v2 = (
        await client.post("/api/v1/projects", json={"vault_id": v2, "name": "P2"}, headers=alice)
    ).json()["id"]
    a_note_v2 = (
        await client.post(
            "/api/v1/notes",
            json={"vault_id": v2, "relative_path": "n.md", "title": "N2", "content": "hi"},
            headers=alice,
        )
    ).json()["id"]
    b_proj = (
        await client.post("/api/v1/projects", json={"vault_id": bv, "name": "BP"}, headers=bob)
    ).json()["id"]
    b_note = (
        await client.post(
            "/api/v1/notes",
            json={"vault_id": bv, "relative_path": "bn.md", "title": "BN", "content": "secret"},
            headers=bob,
        )
    ).json()["id"]

    # Cross-user project_id and source_note_id rejected on create
    assert (
        await client.post(
            "/api/v1/tasks",
            json={"vault_id": v1, "title": "Evil", "project_id": b_proj},
            headers=alice,
        )
    ).status_code == 404
    assert (
        await client.post(
            "/api/v1/tasks",
            json={"vault_id": v1, "title": "Evil", "source_note_id": b_note},
            headers=alice,
        )
    ).status_code == 404

    # Cross-vault (same user) project_id and source_note_id rejected on create
    assert (
        await client.post(
            "/api/v1/tasks",
            json={"vault_id": v1, "title": "CrossVault", "project_id": a_proj_v2},
            headers=alice,
        )
    ).status_code == 400
    assert (
        await client.post(
            "/api/v1/tasks",
            json={"vault_id": v1, "title": "CrossVault", "source_note_id": a_note_v2},
            headers=alice,
        )
    ).status_code == 400

    # Create valid task, then try injecting foreign project_id / source_note_id on PATCH
    task_id = (
        await client.post("/api/v1/tasks", json={"vault_id": v1, "title": "Ok"}, headers=alice)
    ).json()["id"]
    assert (
        await client.patch(
            f"/api/v1/tasks/{task_id}", json={"project_id": b_proj}, headers=alice
        )
    ).status_code == 404
    assert (
        await client.patch(
            f"/api/v1/tasks/{task_id}", json={"source_note_id": a_note_v2}, headers=alice
        )
    ).status_code == 400


@pytest.mark.asyncio
async def test_note_versions_dedup_soft_delete_cascade_and_audit(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    headers = await _auth_headers(client, "ver@example.com", "ver_user", "StrongPass123!")
    vault_id = (
        await client.post("/api/v1/vaults", json={"name": "VerVault"}, headers=headers)
    ).json()["id"]
    await client.patch(f"/api/v1/vaults/{vault_id}", json={"description": "Updated"}, headers=headers)

    note = (
        await client.post(
            "/api/v1/notes",
            json={
                "vault_id": vault_id,
                "relative_path": "alpha.md",
                "title": "Alpha",
                "content": "hello world",
            },
            headers=headers,
        )
    ).json()
    note_id = note["id"]

    # Updating with identical content does NOT create version 2
    await client.patch(
        f"/api/v1/notes/{note_id}",
        json={"content": "hello world", "title": "Alpha Renamed"},
        headers=headers,
    )
    versions_1 = (
        await client.get(f"/api/v1/notes/{note_id}/versions", headers=headers)
    ).json()
    assert len(versions_1) == 1

    # Updating with new content creates version 2
    await client.patch(
        f"/api/v1/notes/{note_id}",
        json={"content": "hello world v2", "change_summary": "v2"},
        headers=headers,
    )
    versions_2 = (
        await client.get(f"/api/v1/notes/{note_id}/versions", headers=headers)
    ).json()
    assert [v["version_number"] for v in versions_2] == [2, 1]

    # Soft delete and query by status_filter
    assert (await client.delete(f"/api/v1/notes/{note_id}", headers=headers)).status_code == 204
    assert len((await client.get(f"/api/v1/notes?vault_id={vault_id}", headers=headers)).json()) == 0
    assert (
        len(
            (
                await client.get(
                    f"/api/v1/notes?vault_id={vault_id}&status_filter=deleted", headers=headers
                )
            ).json()
        )
        == 1
    )
    assert (
        len(
            (
                await client.get(
                    f"/api/v1/notes?vault_id={vault_id}&status_filter=all", headers=headers
                )
            ).json()
        )
        == 1
    )

    # Create project & task, then delete vault -> cascade removes child rows
    proj_id = (
        await client.post("/api/v1/projects", json={"vault_id": vault_id, "name": "P"}, headers=headers)
    ).json()["id"]
    task_id = (
        await client.post(
            "/api/v1/tasks",
            json={"vault_id": vault_id, "project_id": proj_id, "title": "T"},
            headers=headers,
        )
    ).json()["id"]
    assert (await client.delete(f"/api/v1/vaults/{vault_id}", headers=headers)).status_code == 204

    assert (await db_session.execute(select(Note).where(Note.id == note_id))).scalar_one_or_none() is None
    assert (
        await db_session.execute(select(Project).where(Project.id == proj_id))
    ).scalar_one_or_none() is None
    assert (await db_session.execute(select(Task).where(Task.id == task_id))).scalar_one_or_none() is None

    # Verify audit trail includes all lifecycle events
    actions = {row.action for row in (await db_session.execute(select(AuditLog))).scalars().all()}
    assert {
        "vault.create",
        "vault.update",
        "vault.delete",
        "note.create",
        "note.update",
        "note.delete",
        "project.create",
        "task.create",
    }.issubset(actions)


@pytest.mark.asyncio
async def test_sqlite_foreign_keys_enforced(db_session: AsyncSession) -> None:
    orphan = Note(
        vault_id="00000000-0000-0000-0000-000000000000",
        relative_path="orphan.md",
        title="Orphan",
        content="x",
        content_hash="0" * 64,
    )
    db_session.add(orphan)
    with pytest.raises(IntegrityError):
        await db_session.flush()
    await db_session.rollback()


@pytest.mark.asyncio
async def test_health_ready_returns_503_on_db_error(client: AsyncClient) -> None:
    class BrokenSession:
        async def execute(self, _stmt):
            raise RuntimeError("DB down")

    async def broken_get_db():
        yield BrokenSession()

    prev = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = broken_get_db
    try:
        res = await client.get("/health/ready")
        assert res.status_code == 503
        assert res.json()["status"] == "not_ready"
        assert res.json()["database"] == "unavailable"
    finally:
        if prev is not None:
            app.dependency_overrides[get_db] = prev
