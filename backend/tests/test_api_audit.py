import sqlite3
from pathlib import Path

import pytest
from app.core.config import get_settings
from app.core.exceptions import BadRequestError
from app.db.session import get_db
from app.main import app
from app.services.admin_service import restore_sqlite_backup
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine


async def _register_and_login(client: AsyncClient, email: str, username: str) -> dict[str, str]:
    pw = "StrongPassword123!"
    reg = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "username": username, "password": pw},
    )
    assert reg.status_code == 201, reg.text
    login = await client.post("/api/v1/auth/login", json={"email": email, "password": pw})
    assert login.status_code == 200, login.text
    token = login.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.asyncio
async def test_readyz_returns_200_initialized_and_503_unmigrated() -> None:
    # Unmigrated blank in-memory SQLite DB MUST return 503 not_ready (not false 200!)
    blank_engine = create_async_engine("sqlite+aiosqlite:///:memory:", future=True)
    factory = async_sessionmaker(bind=blank_engine, class_=AsyncSession, expire_on_commit=False)

    async def blank_db():
        async with factory() as s:
            yield s

    prev = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = blank_db
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            r1 = await ac.get("/readyz")
            r2 = await ac.get("/health/ready")
            assert r1.status_code == 503
            assert r1.json()["status"] == "not_ready"
            assert r2.status_code == 503
    finally:
        if prev is not None:
            app.dependency_overrides[get_db] = prev
        else:
            app.dependency_overrides.pop(get_db, None)
        await blank_engine.dispose()


def test_restore_rejects_intra_dir_symlink(tmp_path: Path) -> None:
    db_file = tmp_path / "test.db"
    bdir = tmp_path / "backups"
    bdir.mkdir()
    conn = sqlite3.connect(str(db_file))
    conn.execute("CREATE TABLE t (id INT)")
    conn.close()
    real_bak = bdir / "real.db"
    real_bak.write_bytes(db_file.read_bytes())
    sym_bak = bdir / "link.db"
    try:
        sym_bak.symlink_to(real_bak)
    except OSError:
        pytest.skip("Symlink creation requires elevated privileges on this Windows host")
    with pytest.raises(BadRequestError, match="Symlink"):
        restore_sqlite_backup("link.db", sync_url=f"sqlite:///{db_file}")


@pytest.mark.asyncio
async def test_all_protected_routes_reject_unauthenticated_requests(client: AsyncClient) -> None:
    oa = app.openapi()
    public_routes = {
        ("GET", "/health"),
        ("GET", "/health/ready"),
        ("GET", "/readyz"),
        ("POST", "/api/v1/auth/register"),
        ("POST", "/api/v1/auth/login"),
    }
    checked = 0
    for path, ops in sorted(oa["paths"].items()):
        resolved_path = (
            path.replace("{vault_id}", "fake-id")
            .replace("{note_id}", "fake-id")
            .replace("{memory_id}", "fake-id")
            .replace("{review_id}", "fake-id")
            .replace("{relationship_id}", "fake-id")
            .replace("{conversation_id}", "fake-id")
            .replace("{run_id}", "fake-id")
            .replace("{action_id}", "fake-id")
            .replace("{project_id}", "fake-id")
            .replace("{task_id}", "fake-id")
        )
        for method in sorted(ops.keys()):
            m = method.upper()
            if (m, path) in public_routes:
                continue
            r = await client.request(m, resolved_path)
            assert r.status_code == 401, f"{m} {path} returned {r.status_code} without auth"
            checked += 1
    assert checked == 78, f"Expected 78 protected routes, checked {checked}"


@pytest.mark.asyncio
async def test_full_83_route_contract_matrix(
    client: AsyncClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Public health routes
    h = await client.get("/health")
    assert h.status_code == 200 and h.json()["app"] == "NEXUS AI"
    assert (await client.get("/health/ready")).status_code == 200
    rz = await client.get("/readyz")
    assert rz.status_code == 200 and rz.json()["schema"] == "initialized"

    # Auth validation & duplicate checks
    bad_reg = await client.post("/api/v1/auth/register", json={"email": "not-an-email"})
    assert bad_reg.status_code == 422
    alice = await _register_and_login(client, "audit_alice@example.com", "audit_alice")
    bob = await _register_and_login(client, "audit_bob@example.com", "audit_bob")
    dup_reg = await client.post(
        "/api/v1/auth/register",
        json={"email": "audit_alice@example.com", "username": "audit_alice2", "password": "StrongPassword123!"},
    )
    assert dup_reg.status_code == 409
    assert (
        await client.post(
            "/api/v1/auth/login",
            json={"email": "audit_alice@example.com", "password": "WrongPassword123!"},
        )
    ).status_code == 401
    assert (await client.get("/api/v1/auth/me", headers=alice)).status_code == 200
    assert (
        await client.get("/api/v1/auth/me", headers={"Authorization": "Bearer bad.jwt.token"})
    ).status_code == 401

    # System status
    st = await client.get("/api/v1/system/status", headers=alice)
    assert st.status_code == 200 and "secret_key" not in st.json()

    # Vault CRUD + cross-user isolation
    v_res = await client.post("/api/v1/vaults", json={"name": "AuditVault"}, headers=alice)
    assert v_res.status_code == 201
    vid = v_res.json()["id"]
    assert len((await client.get("/api/v1/vaults", headers=alice)).json()) == 1
    assert (await client.get(f"/api/v1/vaults/{vid}", headers=alice)).status_code == 200
    assert (await client.get(f"/api/v1/vaults/{vid}", headers=bob)).status_code == 404
    assert (
        await client.patch(f"/api/v1/vaults/{vid}", json={"description": "updated"}, headers=alice)
    ).status_code == 200

    # Sync routes
    ev = await client.post(
        f"/api/v1/vaults/{vid}/sync/event",
        json={
            "event_id": "evt-1",
            "event_type": "create",
            "relative_path": "Architecture/RAG.md",
            "title": "Hybrid RAG",
            "content": "# Hybrid RAG\nFastAPI uses hybrid vector and BM25 search with Reciprocal Rank Fusion.",
            "tags_json": ["rag", "search"],
        },
        headers=alice,
    )
    assert ev.status_code == 200
    batch = await client.post(
        f"/api/v1/vaults/{vid}/sync/batch",
        json={
            "events": [
                {
                    "event_id": "evt-2",
                    "event_type": "create",
                    "relative_path": "Architecture/Memory.md",
                    "title": "Adaptive Memory",
                    "content": "# Adaptive Memory\nSQLite stores semantic and episodic memories with FastAPI.",
                    "tags_json": ["memory"],
                }
            ]
        },
        headers=alice,
    )
    assert batch.status_code == 200 and batch.json()["processed"] == 1
    assert (await client.get(f"/api/v1/vaults/{vid}/sync/status", headers=alice)).status_code == 200
    assert (await client.get(f"/api/v1/vaults/{vid}/suggestions", headers=alice)).status_code == 200

    # Notes CRUD + versions + ingestion
    n_res = await client.post(
        "/api/v1/notes",
        json={
            "vault_id": vid,
            "relative_path": "Projects/Alpha.md",
            "title": "Alpha",
            "content": "# Alpha\nUsing FastAPI and SQLite for local knowledge graph.",
        },
        headers=alice,
    )
    assert n_res.status_code == 201
    nid = n_res.json()["id"]
    assert (await client.get(f"/api/v1/notes?vault_id={vid}", headers=alice)).status_code == 200
    assert (await client.get(f"/api/v1/notes/{nid}", headers=alice)).status_code == 200
    assert (await client.get(f"/api/v1/notes/{nid}", headers=bob)).status_code == 404
    assert (
        await client.patch(f"/api/v1/notes/{nid}", json={"content": "# Alpha v2\nUpdated content."}, headers=alice)
    ).status_code == 200
    assert len((await client.get(f"/api/v1/notes/{nid}/versions", headers=alice)).json()) >= 2

    ing_txt = await client.post(
        "/api/v1/notes/ingest/text",
        json={
            "vault_id": vid,
            "relative_path": "Imports/Ingested.md",
            "title": "Ingested Note",
            "content": "# Ingested\nVector search uses Qdrant or LocalVectorStore for retrieval.",
            "source_type": "paste",
        },
        headers=alice,
    )
    assert ing_txt.status_code == 200
    ing_nid = ing_txt.json()["note_id"]

    ing_file = await client.post(
        "/api/v1/notes/ingest/file",
        data={"vault_id": vid, "folder": "Imports"},
        files={"file": ("sample.txt", b"Plain text ingestion check for NEXUS AI.", "text/plain")},
        headers=alice,
    )
    assert ing_file.status_code == 200

    assert (await client.post(f"/api/v1/notes/{ing_nid}/reindex", headers=alice)).status_code == 200
    assert (await client.get(f"/api/v1/notes/{ing_nid}/chunks", headers=alice)).status_code == 200
    assert (
        await client.post(f"/api/v1/vaults/{vid}/ingest/reindex-all", headers=alice)
    ).status_code == 200

    # Search & RAG chat
    srch = await client.post(
        "/api/v1/search",
        json={"vault_id": vid, "query": "hybrid vector BM25", "mode": "hybrid", "top_k": 5},
        headers=alice,
    )
    assert srch.status_code == 200 and srch.json()["total_hits"] >= 1

    conv = await client.post(
        "/api/v1/chat/conversations",
        json={"vault_id": vid, "title": "Audit Chat"},
        headers=alice,
    )
    assert conv.status_code == 201
    cid = conv.json()["id"]
    assert (
        await client.get(f"/api/v1/chat/conversations?vault_id={vid}", headers=alice)
    ).status_code == 200
    ask = await client.post(
        f"/api/v1/chat/conversations/{cid}/ask",
        json={"question": "What does Hybrid RAG use?", "mode": "hybrid"},
        headers=alice,
    )
    assert ask.status_code == 200
    assert (
        await client.get(f"/api/v1/chat/conversations/{cid}/messages", headers=alice)
    ).status_code == 200

    # Projects & Tasks CRUD
    proj = await client.post(
        "/api/v1/projects",
        json={"vault_id": vid, "name": "Core Platform", "description": "Hybrid RAG and SQLite"},
        headers=alice,
    )
    assert proj.status_code == 201
    pid = proj.json()["id"]
    assert (await client.get(f"/api/v1/projects?vault_id={vid}", headers=alice)).status_code == 200
    assert (await client.get(f"/api/v1/projects/{pid}", headers=alice)).status_code == 200
    assert (
        await client.patch(f"/api/v1/projects/{pid}", json={"status": "active"}, headers=alice)
    ).status_code == 200

    task = await client.post(
        "/api/v1/tasks",
        json={"vault_id": vid, "project_id": pid, "title": "Verify routes", "priority": "high"},
        headers=alice,
    )
    assert task.status_code == 201
    tid = task.json()["id"]
    assert (await client.get(f"/api/v1/tasks?vault_id={vid}", headers=alice)).status_code == 200
    assert (await client.get(f"/api/v1/tasks/{tid}", headers=alice)).status_code == 200
    assert (
        await client.patch(f"/api/v1/tasks/{tid}", json={"status": "done"}, headers=alice)
    ).status_code == 200
    assert (await client.delete(f"/api/v1/tasks/{tid}", headers=alice)).status_code == 204
    assert (await client.delete(f"/api/v1/projects/{pid}", headers=alice)).status_code == 204

    # Adaptive Memory routes
    mem = await client.post(
        "/api/v1/memories",
        json={
            "vault_id": vid,
            "category": "semantic",
            "title": "Use SQLite local",
            "content": "NEXUS AI uses SQLite for default local storage.",
        },
        headers=alice,
    )
    assert mem.status_code == 201
    mid = mem.json()["id"]
    assert (await client.get(f"/api/v1/memories?vault_id={vid}", headers=alice)).status_code == 200
    assert (await client.get(f"/api/v1/memories/{mid}", headers=alice)).status_code == 200
    assert (await client.get(f"/api/v1/memories/{mid}/history", headers=alice)).status_code == 200
    assert (
        await client.patch(f"/api/v1/memories/{mid}", json={"is_pinned": True}, headers=alice)
    ).status_code == 200
    assert (await client.post(f"/api/v1/memories/{mid}/reinforce", headers=alice)).status_code == 200
    assert (await client.post(f"/api/v1/memories/extract/{nid}", headers=alice)).status_code == 200
    assert (await client.post(f"/api/v1/memories/sweep/{vid}", headers=alice)).status_code == 200
    assert (
        await client.get(f"/api/v1/memories/reviews/pending?vault_id={vid}", headers=alice)
    ).status_code == 200

    # Create a conflicting memory to exercise review resolve & contradiction resolve
    await client.post(
        "/api/v1/memories",
        json={
            "vault_id": vid,
            "category": "semantic",
            "title": "Use SQLite local",
            "content": "NEXUS AI does not use SQLite for default local storage.",
        },
        headers=alice,
    )
    pending_revs = (
        await client.get(f"/api/v1/memories/reviews/pending?vault_id={vid}", headers=alice)
    ).json()
    if pending_revs:
        assert (
            await client.post(
                f"/api/v1/memories/reviews/{pending_revs[0]['id']}/resolve",
                json={"status": "resolved", "action": "keep_active"},
                headers=alice,
            )
        ).status_code == 200
    else:
        assert (
            await client.post(
                "/api/v1/memories/reviews/nonexistent/resolve",
                json={"status": "resolved", "action": "keep_active"},
                headers=alice,
            )
        ).status_code == 404

    # Knowledge Graph routes
    assert (await client.post(f"/api/v1/graph/extract/{nid}", headers=alice)).status_code == 200
    assert (await client.post(f"/api/v1/graph/extract-vault/{vid}", headers=alice)).status_code == 200
    ents = (await client.get(f"/api/v1/graph/entities?vault_id={vid}", headers=alice)).json()
    rels = (await client.get(f"/api/v1/graph/relationships?vault_id={vid}", headers=alice)).json()
    assert len(ents) >= 1
    assert (await client.get(f"/api/v1/graph/subgraph?vault_id={vid}", headers=alice)).status_code == 200
    assert (await client.get(f"/api/v1/graph/disconnected/{vid}", headers=alice)).status_code == 200
    assert (await client.get(f"/api/v1/graph/related-notes/{nid}", headers=alice)).status_code == 200
    if len(ents) >= 2:
        assert (
            await client.get(
                f"/api/v1/graph/path?vault_id={vid}&source_entity_id={ents[0]['id']}&target_entity_id={ents[1]['id']}",
                headers=alice,
            )
        ).status_code == 200
    if rels:
        assert (
            await client.patch(
                f"/api/v1/graph/relationships/{rels[0]['id']}",
                json={"status": "verified"},
                headers=alice,
            )
        ).status_code == 200

    # Knowledge Intelligence routes
    assert (await client.get(f"/api/v1/intelligence/health-report?vault_id={vid}", headers=alice)).status_code == 200
    assert (await client.get(f"/api/v1/intelligence/gaps?vault_id={vid}", headers=alice)).status_code == 200
    contras = (await client.get(f"/api/v1/intelligence/contradictions?vault_id={vid}", headers=alice)).json()
    if contras and contras[0].get("review_id"):
        assert (
            await client.post(
                f"/api/v1/intelligence/contradictions/{contras[0]['review_id']}/resolve",
                json={"resolution": "keep_both"},
                headers=alice,
            )
        ).status_code == 200
    else:
        assert (
            await client.post(
                "/api/v1/intelligence/contradictions/nonexistent/resolve",
                json={"resolution": "keep_both"},
                headers=alice,
            )
        ).status_code == 404
    assert (await client.get(f"/api/v1/intelligence/consolidations?vault_id={vid}", headers=alice)).status_code == 200
    assert (await client.get(f"/api/v1/intelligence/evolution?vault_id={vid}", headers=alice)).status_code == 200
    assert (await client.get(f"/api/v1/intelligence/cross-project?vault_id={vid}", headers=alice)).status_code == 200
    recs = (await client.get(f"/api/v1/intelligence/recommendations?vault_id={vid}", headers=alice)).json()
    rec_id = recs[0]["rec_id"] if recs else "audit-rec-1"
    assert (
        await client.post(
            f"/api/v1/intelligence/recommendations/dismiss?vault_id={vid}",
            json={"rec_id": rec_id},
            headers=alice,
        )
    ).status_code == 200

    # Agent Center routes
    assert len((await client.get("/api/v1/agents", headers=alice)).json()) == 6
    run = await client.post(
        "/api/v1/agents/run",
        json={"vault_id": vid, "agent_name": "maintenance", "input_json": {}},
        headers=alice,
    )
    assert run.status_code == 200
    rid = run.json()["id"]
    assert (await client.get(f"/api/v1/agents/runs?vault_id={vid}", headers=alice)).status_code == 200
    assert (await client.get(f"/api/v1/agents/runs/{rid}", headers=alice)).status_code == 200
    pending_apps = (
        await client.get(f"/api/v1/agents/approvals/pending?vault_id={vid}", headers=alice)
    ).json()
    if pending_apps:
        assert (
            await client.post(
                f"/api/v1/agents/approvals/{pending_apps[0]['id']}",
                json={"decision": "rejected"},
                headers=alice,
            )
        ).status_code == 200
    else:
        assert (
            await client.post(
                "/api/v1/agents/approvals/nonexistent",
                json={"decision": "rejected"},
                headers=alice,
            )
        ).status_code == 404
    # Completed run cannot be cancelled (409) or awaiting_approval cancels cleanly
    cancel_r = await client.post(f"/api/v1/agents/runs/{rid}/cancel", headers=alice)
    assert cancel_r.status_code in (200, 409)

    # Admin routes (use isolated temp SQLite file for backup/restore — NEVER touch data/nexus.db!)
    tmp_db = tmp_path / "audit_backup.db"
    conn = sqlite3.connect(str(tmp_db))
    conn.execute("CREATE TABLE probe (id INTEGER PRIMARY KEY)")
    conn.commit()
    conn.close()
    monkeypatch.setattr(get_settings(), "database_sync_url", f"sqlite:///{tmp_db}")

    assert (await client.get(f"/api/v1/admin/audit-logs?vault_id={vid}", headers=alice)).status_code == 200
    assert (await client.post(f"/api/v1/admin/export/{vid}", headers=alice)).status_code == 200
    bak = await client.post("/api/v1/admin/backup", headers=alice)
    assert bak.status_code == 200
    bname = bak.json()["filename"]
    assert any(b["filename"] == bname for b in (await client.get("/api/v1/admin/backups", headers=alice)).json())
    assert (await client.post("/api/v1/admin/restore", json={"filename": bname}, headers=alice)).status_code == 200

    # Delete note & vault, then delete accounts
    assert (await client.delete(f"/api/v1/notes/{nid}", headers=alice)).status_code == 204
    assert (await client.delete(f"/api/v1/vaults/{vid}", headers=alice)).status_code == 204
    assert (await client.delete("/api/v1/admin/account", headers=alice)).status_code == 200
    assert (await client.delete("/api/v1/admin/account", headers=bob)).status_code == 200
