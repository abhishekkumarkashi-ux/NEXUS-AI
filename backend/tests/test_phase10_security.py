import sqlite3
from pathlib import Path

import pytest
from app.core.exceptions import BadRequestError
from app.core.middleware import (
    redact_sensitive_value,
    reset_rate_limiter,
    set_rate_limit_override,
)
from app.engines.vector_store import LocalVectorStore
from app.services.admin_service import (
    create_sqlite_backup,
    list_sqlite_backups,
    restore_sqlite_backup,
)
from httpx import AsyncClient


def test_secret_and_bearer_redaction_in_logs() -> None:
    payload = {
        "user": "alice",
        "api_key": "sk-secret-1234",
        "password": "my-real-password",
        "nested": {"authorization": "Bearer eyJhbGciOiJIUzI1NiJ9.aaa.bbb"},
        "msg": "Header was Bearer eyJhbGciOiJIUzI1NiJ9.abc.def",
    }
    redacted = redact_sensitive_value(payload)
    assert isinstance(redacted, dict)
    assert redacted["api_key"] == "[REDACTED]"
    assert redacted["password"] == "[REDACTED]"
    assert redacted["nested"]["authorization"] == "[REDACTED]"
    assert "eyJhbGciOi" not in redacted["msg"]
    assert "Bearer [REDACTED]" in redacted["msg"]


def test_sqlite_backup_and_restore_roundtrip_and_traversal_block(tmp_path: Path) -> None:
    db_file = tmp_path / "test_nexus.db"
    sync_url = f"sqlite:///{db_file}"

    conn = sqlite3.connect(str(db_file))
    conn.execute("CREATE TABLE items (id INTEGER PRIMARY KEY, val TEXT)")
    conn.execute("INSERT INTO items (id, val) VALUES (1, 'original')")
    conn.commit()
    conn.close()

    backup_info = create_sqlite_backup(sync_url=sync_url)
    assert backup_info["filename"].endswith(".db")
    listed = list_sqlite_backups(sync_url=sync_url)
    assert any(b["filename"] == backup_info["filename"] for b in listed)

    # Mutate live DB to simulate corruption/accidental loss
    conn = sqlite3.connect(str(db_file))
    conn.execute("DELETE FROM items WHERE id = 1")
    conn.execute("INSERT INTO items (id, val) VALUES (2, 'corrupted')")
    conn.commit()
    conn.close()

    # Traversal attempts strictly blocked
    for bad in ("../test_nexus.db", "sub/backup.db", "C:\\Windows\\win.ini", "bad.txt"):
        with pytest.raises(BadRequestError):
            restore_sqlite_backup(bad, sync_url=sync_url)

    # Corrupted / non-SQLite file header strictly rejected
    fake_db = tmp_path / "backups" / "fake.db"
    fake_db.write_bytes(b"NOT_A_SQLITE_DATABASE_HEADER")
    with pytest.raises(BadRequestError, match="valid SQLite database"):
        restore_sqlite_backup("fake.db", sync_url=sync_url)

    # Restore valid backup -> original state recovered!
    restore_sqlite_backup(backup_info["filename"], sync_url=sync_url)
    conn = sqlite3.connect(str(db_file))
    rows = conn.execute("SELECT id, val FROM items ORDER BY id").fetchall()
    conn.close()
    assert rows == [(1, "original")]


@pytest.mark.asyncio
async def test_security_headers_and_rate_limiting(client: AsyncClient) -> None:
    reset_rate_limiter()
    set_rate_limit_override(3)

    # Security headers attached to API responses
    r1 = await client.get("/api/v1/auth/me")
    assert r1.status_code == 401
    assert r1.headers.get("x-content-type-options") == "nosniff"
    assert r1.headers.get("x-frame-options") == "DENY"
    assert r1.headers.get("referrer-policy") == "no-referrer"
    assert r1.headers.get("cache-control") == "no-store"

    # Trigger rate limit (4th request blocked with 429 + Retry-After)
    await client.get("/api/v1/auth/me")
    await client.get("/api/v1/auth/me")
    limited = await client.get("/api/v1/auth/me")
    assert limited.status_code == 429
    assert int(limited.headers["retry-after"]) >= 1

    # Health endpoint remains exempt from rate limiting
    health = await client.get("/health")
    assert health.status_code == 200


@pytest.mark.asyncio
async def test_audit_export_isolation_and_full_account_deletion(
    client: AsyncClient, isolated_vector_store: LocalVectorStore
) -> None:
    await client.post(
        "/api/v1/auth/register",
        json={"email": "gov1@example.com", "username": "gov_alice", "password": "StrongPassword123!"},
    )
    tok1 = (
        await client.post(
            "/api/v1/auth/login",
            json={"email": "gov1@example.com", "password": "StrongPassword123!"},
        )
    ).json()["access_token"]
    alice = {"Authorization": f"Bearer {tok1}"}

    await client.post(
        "/api/v1/auth/register",
        json={"email": "gov2@example.com", "username": "gov_bob", "password": "StrongPassword123!"},
    )
    tok2 = (
        await client.post(
            "/api/v1/auth/login",
            json={"email": "gov2@example.com", "password": "StrongPassword123!"},
        )
    ).json()["access_token"]
    bob = {"Authorization": f"Bearer {tok2}"}

    vault_id = (
        await client.post("/api/v1/vaults", json={"name": "GovVault"}, headers=alice)
    ).json()["id"]
    await client.post(
        "/api/v1/notes/ingest/text",
        json={
            "vault_id": vault_id,
            "relative_path": "Private/Note.md",
            "title": "Private Note",
            "content": "# Private\nSensitive personal knowledge note.",
        },
        headers=alice,
    )
    assert isolated_vector_store.count(vault_id) == 1

    # Unauthorized export & restore blocked
    assert (await client.post(f"/api/v1/admin/export/{vault_id}")).status_code == 401
    assert (await client.post(f"/api/v1/admin/export/{vault_id}", headers=bob)).status_code == 404
    assert (
        await client.post(
            "/api/v1/admin/restore", json={"filename": "../nexus.db"}, headers=alice
        )
    ).status_code == 400

    # Export returns full structured vault backup
    await client.post(
        "/api/v1/memories",
        json={
            "vault_id": vault_id,
            "category": "semantic",
            "title": "Exported Memory",
            "content": "Verifies full export fields.",
        },
        headers=alice,
    )
    exp = (await client.post(f"/api/v1/admin/export/{vault_id}", headers=alice)).json()
    assert exp["schema_version"] == "1.0"
    assert exp["vault"]["id"] == vault_id
    assert len(exp["notes"]) == 1
    assert len(exp["note_versions"]) == 1
    assert len(exp["memories"]) == 1
    assert "project_id" in exp["memories"][0]
    assert "superseded_by_id" in exp["memories"][0]
    assert "summary" in exp["memories"][0]

    # Audit log endpoint scoped strictly to authenticated user
    logs = (await client.get(f"/api/v1/admin/audit-logs?vault_id={vault_id}", headers=alice)).json()
    assert any(log["action"] == "admin.vault_export" for log in logs)
    assert (
        await client.get(f"/api/v1/admin/audit-logs?vault_id={vault_id}", headers=bob)
    ).status_code == 404

    # Full account deletion wipes vectors & invalidates bearer token immediately
    deleted = await client.delete("/api/v1/admin/account", headers=alice)
    assert deleted.status_code == 200
    assert deleted.json()["vaults_deleted"] == 1
    assert isolated_vector_store.count(vault_id) == 0
    assert (await client.get("/api/v1/auth/me", headers=alice)).status_code == 401
