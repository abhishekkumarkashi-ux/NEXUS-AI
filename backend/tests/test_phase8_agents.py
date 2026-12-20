import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_phase8_all_6_agents_approvals_failures_cancel_and_isolation(
    client: AsyncClient,
) -> None:
    await client.post(
        "/api/v1/auth/register",
        json={"email": "agent@example.com", "username": "agent_u", "password": "StrongPassword123!"},
    )
    tok = (
        await client.post(
            "/api/v1/auth/login",
            json={"email": "agent@example.com", "password": "StrongPassword123!"},
        )
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {tok}"}
    vault_id = (
        await client.post("/api/v1/vaults", json={"name": "AgentVault"}, headers=headers)
    ).json()["id"]

    # Seed real notes, project, and blocked task
    await client.post(
        "/api/v1/notes/ingest/text",
        json={
            "vault_id": vault_id,
            "relative_path": "Arch/System.md",
            "title": "System Architecture",
            "content": (
                "# System Architecture\n"
                "FastAPI uses SQLAlchemy and SQLite for local-first knowledge management. "
                "Hybrid RAG fuses vector search and BM25 ranking. See [[Vector Indexing]].\n\n"
                "## Deployment Workflow\n"
                "Step 1: run alembic upgrade head. Step 2: start uvicorn on localhost port 8000."
            ),
        },
        headers=headers,
    )
    await client.post(
        f"/api/v1/vaults/{vault_id}/sync/event",
        json={
            "event_type": "create",
            "relative_path": "Arch/SystemCopy.md",
            "title": "System Overview",
            "content": (
                "FastAPI uses SQLAlchemy and SQLite for local-first knowledge management. "
                "Hybrid RAG fuses vector search and BM25 ranking. See [[Vector Indexing]]."
            ),
        },
        headers=headers,
    )
    proj_id = (
        await client.post(
            "/api/v1/projects",
            json={
                "vault_id": vault_id,
                "name": "NEXUS Core",
                "blockers_json": ["Awaiting Ollama setup"],
                "decisions_json": [{"title": "Local-first default"}],
            },
            headers=headers,
        )
    ).json()["id"]
    await client.post(
        "/api/v1/tasks",
        json={
            "vault_id": vault_id,
            "project_id": proj_id,
            "title": "Benchmark Qdrant",
            "status": "blocked",
            "priority": "high",
        },
        headers=headers,
    )

    # 1. Agent catalog lists all 6 agents
    catalog = (await client.get("/api/v1/agents", headers=headers)).json()
    assert {a["name"] for a in catalog} == {
        "research",
        "memory",
        "knowledge_graph",
        "learning",
        "project_intelligence",
        "maintenance",
    }

    # 2. Research Agent runs real hybrid search
    r_res = (
        await client.post(
            "/api/v1/agents/run",
            json={
                "vault_id": vault_id,
                "agent_name": "research",
                "input_json": {"query": "FastAPI SQLite BM25"},
            },
            headers=headers,
        )
    ).json()
    assert r_res["status"] == "completed"
    assert r_res["output_json"]["evidence_count"] >= 1

    # Missing query triggers visible failure persisted in DB
    r_fail = (
        await client.post(
            "/api/v1/agents/run",
            json={"vault_id": vault_id, "agent_name": "research", "input_json": {}, "max_retries": 0},
            headers=headers,
        )
    ).json()
    assert r_fail["status"] == "failed"
    assert "query" in (r_fail["error_message"] or "").lower()

    # 3. Memory Agent extracts real memories & runs decay sweep
    m_res = (
        await client.post(
            "/api/v1/agents/run",
            json={"vault_id": vault_id, "agent_name": "memory"},
            headers=headers,
        )
    ).json()
    assert m_res["status"] in ("completed", "awaiting_approval")
    assert m_res["output_json"]["memories_created"] >= 1

    # 4. Knowledge Graph Agent extracts real entities/relationships
    g_res = (
        await client.post(
            "/api/v1/agents/run",
            json={"vault_id": vault_id, "agent_name": "knowledge_graph"},
            headers=headers,
        )
    ).json()
    assert g_res["status"] in ("completed", "awaiting_approval")
    assert g_res["output_json"]["entities_created"] >= 1

    # 5. Learning Agent creates real quizzes & revision plan from memories
    l_res = (
        await client.post(
            "/api/v1/agents/run",
            json={"vault_id": vault_id, "agent_name": "learning"},
            headers=headers,
        )
    ).json()
    assert l_res["status"] == "completed"
    assert len(l_res["output_json"]["quiz_questions"]) >= 1
    assert len(l_res["output_json"]["revision_plan"]) >= 1

    # 6. Project Intelligence Agent reports real blocked task
    p_res = (
        await client.post(
            "/api/v1/agents/run",
            json={"vault_id": vault_id, "agent_name": "project_intelligence"},
            headers=headers,
        )
    ).json()
    assert p_res["status"] == "completed"
    assert len(p_res["output_json"]["blocked_tasks"]) == 1

    # 7. Maintenance Agent proposes safe approval-gated actions (no silent writes!)
    maint = (
        await client.post(
            "/api/v1/agents/run",
            json={"vault_id": vault_id, "agent_name": "maintenance"},
            headers=headers,
        )
    ).json()
    assert maint["status"] == "awaiting_approval"
    assert len(maint["actions"]) >= 1
    pending = (
        await client.get(f"/api/v1/agents/approvals/pending?vault_id={vault_id}", headers=headers)
    ).json()
    assert len(pending) >= 1

    # Approve a create_note_stub or consolidate_notes action -> real note created!
    notes_before = len((await client.get(f"/api/v1/notes?vault_id={vault_id}", headers=headers)).json())
    stub_action = next(
        a for a in maint["actions"] if a["action_type"] in ("create_note_stub", "consolidate_notes")
    )
    approved = await client.post(
        f"/api/v1/agents/approvals/{stub_action['id']}",
        json={"decision": "approved", "comment": "Looks good"},
        headers=headers,
    )
    assert approved.status_code == 200
    assert approved.json()["approval_status"] == "approved"
    assert approved.json()["executed_at"] is not None
    notes_after = len((await client.get(f"/api/v1/notes?vault_id={vault_id}", headers=headers)).json())
    assert notes_after == notes_before + 1

    # Double decision returns 409
    assert (
        await client.post(
            f"/api/v1/agents/approvals/{stub_action['id']}",
            json={"decision": "rejected"},
            headers=headers,
        )
    ).status_code == 409

    # Cancel remaining awaiting_approval run
    if len(maint["actions"]) > 1:
        cancelled = await client.post(
            f"/api/v1/agents/runs/{maint['id']}/cancel", headers=headers
        )
        assert cancelled.status_code == 200
        assert cancelled.json()["status"] == "cancelled"

    # Cross-user isolation
    await client.post(
        "/api/v1/auth/register",
        json={"email": "agent2@example.com", "username": "agent_other", "password": "StrongPassword123!"},
    )
    tok2 = (
        await client.post(
            "/api/v1/auth/login",
            json={"email": "agent2@example.com", "password": "StrongPassword123!"},
        )
    ).json()["access_token"]
    assert (
        await client.get(
            f"/api/v1/agents/runs/{r_res['id']}",
            headers={"Authorization": f"Bearer {tok2}"},
        )
    ).status_code == 404


@pytest.mark.asyncio
async def test_phase8_audit_cross_vault_note_and_verify_relationship_approval(
    client: AsyncClient,
) -> None:
    await client.post(
        "/api/v1/auth/register",
        json={"email": "ag_aud@example.com", "username": "ag_aud", "password": "StrongPassword123!"},
    )
    tok = (
        await client.post(
            "/api/v1/auth/login",
            json={"email": "ag_aud@example.com", "password": "StrongPassword123!"},
        )
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {tok}"}
    v1 = (await client.post("/api/v1/vaults", json={"name": "V1"}, headers=headers)).json()["id"]
    v2 = (await client.post("/api/v1/vaults", json={"name": "V2"}, headers=headers)).json()["id"]

    # Create note in v2, try running Memory Agent on v1 with v2 note_id -> failed cleanly
    n2 = (
        await client.post(
            "/api/v1/notes",
            json={"vault_id": v2, "relative_path": "a.md", "title": "A", "content": "Cross vault note"},
            headers=headers,
        )
    ).json()["id"]
    bad_run = (
        await client.post(
            "/api/v1/agents/run",
            json={"vault_id": v1, "agent_name": "memory", "input_json": {"note_id": n2}, "max_retries": 0},
            headers=headers,
        )
    ).json()
    assert bad_run["status"] == "failed"
    assert "target vault" in (bad_run["error_message"] or "").lower()

    # Double-cancel on already failed run returns 409
    assert (
        await client.post(f"/api/v1/agents/runs/{bad_run['id']}/cancel", headers=headers)
    ).status_code == 409

    # Knowledge Graph Agent proposes verify_relationship; approving marks edge verified
    await client.post(
        "/api/v1/notes",
        json={
            "vault_id": v1,
            "relative_path": "g.md",
            "title": "Graph Test",
            "content": "FastAPI uses SQLite and relates to Pydantic.",
            "tags_json": ["backend"],
        },
        headers=headers,
    )
    kg = (
        await client.post(
            "/api/v1/agents/run",
            json={"vault_id": v1, "agent_name": "knowledge_graph"},
            headers=headers,
        )
    ).json()
    assert kg["status"] == "awaiting_approval"
    act = kg["actions"][0]
    decided = (
        await client.post(
            f"/api/v1/agents/approvals/{act['id']}",
            json={"decision": "approved"},
            headers=headers,
        )
    ).json()
    assert decided["approval_status"] == "approved"
    assert decided["executed_at"] is not None
