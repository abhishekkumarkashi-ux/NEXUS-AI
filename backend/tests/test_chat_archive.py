import json
from datetime import UTC, datetime

import pytest
from app.chat_archive.models import ChatArchiveItem
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


async def _register_vault(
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
    vid = (
        await client.post("/api/v1/vaults", json={"name": vault_name}, headers=headers)
    ).json()["id"]
    return headers, vid


def _sample_capture(vault_id: str, **overrides) -> dict:
    now = datetime.now(UTC).isoformat()
    base = {
        "vault_id": vault_id,
        "platform": "chatgpt",
        "title": "Python CSV Merging",
        "source_url": "https://chatgpt.com/c/conv-abc12345",
        "source_conversation_id": "conv-abc12345",
        "captured_at": now,
        "updated_at": now,
        "capture_status": "complete",
        "messages": [
            {
                "message_id": "m1",
                "role": "user",
                "sequence": 0,
                "blocks": [{"type": "text", "text": "How do I merge multiple CSV files in Python?"}],
            },
            {
                "message_id": "m2",
                "role": "assistant",
                "sequence": 1,
                "blocks": [
                    {
                        "type": "text",
                        "text": "Use pandas.concat to combine CSV dataframes into one output file.",
                    },
                    {
                        "type": "code",
                        "language": "python",
                        "text": "import pandas as pd\ndf = pd.concat([pd.read_csv(f) for f in files])",
                    },
                ],
            },
        ],
        "attachments": [],
    }
    base.update(overrides)
    return base


@pytest.mark.asyncio
async def test_chat_archive_auth_validation_and_security(client: AsyncClient) -> None:
    assert (await client.get("/api/v1/chat-archive/platforms")).status_code == 401
    assert (await client.get("/api/v1/chat-archive/status?vault_id=x")).status_code == 401
    assert (await client.post("/api/v1/chat-archive/capture", json={})).status_code == 401

    alice, vid = await _register_vault(client, "ca_sec@example.com", "ca_sec_a", "AliceCA")
    bob, _ = await _register_vault(client, "ca_sec_b@example.com", "ca_sec_b", "BobCA")

    plats = (await client.get("/api/v1/chat-archive/platforms", headers=alice)).json()
    assert {p["id"] for p in plats} == {"chatgpt", "gemini", "claude", "copilot"}

    # Invalid platform rejected
    bad_plat = await client.post(
        "/api/v1/chat-archive/capture",
        json=_sample_capture(vid, platform="myspace"),
        headers=alice,
    )
    assert bad_plat.status_code == 422

    # Invalid speaker role rejected
    bad_role = _sample_capture(vid)
    bad_role["messages"][0]["role"] = "wizard"
    assert (
        await client.post("/api/v1/chat-archive/capture", json=bad_role, headers=alice)
    ).status_code == 422

    # Mismatched source URL domain rejected
    bad_url = await client.post(
        "/api/v1/chat-archive/capture",
        json=_sample_capture(vid, source_url="https://evil.example.com/c/conv-abc12345"),
        headers=alice,
    )
    assert bad_url.status_code == 400

    # Cross-user access blocked
    assert (
        await client.post("/api/v1/chat-archive/capture", json=_sample_capture(vid), headers=bob)
    ).status_code == 404
    assert (
        await client.get(f"/api/v1/chat-archive/status?vault_id={vid}", headers=bob)
    ).status_code == 404


@pytest.mark.asyncio
async def test_capture_dedup_update_retry_ack_clears_payload_and_rag_retrieval(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    headers, vid = await _register_vault(client, "ca_e2e@example.com", "ca_e2e_u", "ArchiveVault")

    # 1. Initial capture queued (not yet archived)
    r1 = await client.post("/api/v1/chat-archive/capture", json=_sample_capture(vid), headers=headers)
    assert r1.status_code == 200
    d1 = r1.json()
    assert d1["status"] == "queued"
    assert d1["delivery_status"] == "pending"
    item_id = d1["id"]
    archive_id = d1["archive_id"]

    # 2. Duplicate capture skipped (unchanged)
    r_dup = await client.post("/api/v1/chat-archive/capture", json=_sample_capture(vid), headers=headers)
    assert r_dup.json()["status"] == "unchanged"
    assert r_dup.json()["archive_id"] == archive_id

    # 3. New message updates existing archive record & bumps revision
    updated_payload = _sample_capture(vid)
    updated_payload["messages"].append(
        {
            "message_id": "m3",
            "role": "unknown",
            "sequence": 2,
            "blocks": [{"type": "unsupported", "label": "canvas_widget", "text": "Widget placeholder"}],
        }
    )
    r_upd = await client.post("/api/v1/chat-archive/capture", json=updated_payload, headers=headers)
    assert r_upd.json()["status"] == "updated"
    assert r_upd.json()["archive_id"] == archive_id
    assert r_upd.json()["revision"] == 2

    # 4. Plugin fetches pending item
    pending = (await client.get(f"/api/v1/chat-archive/pending?vault_id={vid}", headers=headers)).json()
    assert len(pending) == 1
    assert pending[0]["archive_id"] == archive_id
    assert len(pending[0]["payload"]["messages"]) == 3

    # 5. Simulated delivery failure + manual retry
    fail_ack = await client.post(
        "/api/v1/chat-archive/ack",
        json={"id": item_id, "status": "failed", "error_message": "Disk busy"},
        headers=headers,
    )
    assert fail_ack.status_code == 200
    assert fail_ack.json()["delivery_status"] == "failed"
    assert fail_ack.json()["attempts"] == 1
    assert fail_ack.json()["next_retry_at"] is not None

    retry = await client.post(f"/api/v1/chat-archive/retry/{item_id}", headers=headers)
    assert retry.status_code == 200
    assert retry.json()["delivery_status"] == "pending"

    # 6. Traversal path rejected on ack
    bad_ack = await client.post(
        "/api/v1/chat-archive/ack",
        json={"id": item_id, "status": "written", "vault_relative_path": "../escape.md"},
        headers=headers,
    )
    assert bad_ack.status_code == 400

    # 7. Simulate Obsidian plugin writing Markdown, syncing into NEXUS, then acking
    vault_rel_path = "NEXUS AI/Chat Archive/ChatGPT/Python CSV Merging.md"
    archive_md = (
        "---\n"
        'title: "Python CSV Merging"\n'
        'source: "chatgpt"\n'
        f'nexus_archive_id: "{archive_id}"\n'
        'tags: ["nexus/chat-archive", "source/chatgpt"]\n'
        "---\n"
        "# Python CSV Merging\n\n"
        "### User\nHow do I merge multiple CSV files in Python?\n\n"
        "### Assistant\nUse pandas.concat to combine CSV dataframes into one output file.\n"
        "```python\nimport pandas as pd\ndf = pd.concat([pd.read_csv(f) for f in files])\n```\n"
    )
    sync_res = await client.post(
        f"/api/v1/vaults/{vid}/sync/event",
        json={
            "event_type": "create",
            "relative_path": vault_rel_path,
            "title": "Python CSV Merging",
            "content": archive_md,
        },
        headers=headers,
    )
    assert sync_res.status_code == 200

    ok_ack = await client.post(
        "/api/v1/chat-archive/ack",
        json={"id": item_id, "status": "written", "vault_relative_path": vault_rel_path},
        headers=headers,
    )
    assert ok_ack.status_code == 200
    assert ok_ack.json()["delivery_status"] == "acknowledged"

    # CRITICAL: temporary backend queue payload MUST be cleared after ack!
    db_item = (
        await db_session.execute(select(ChatArchiveItem).where(ChatArchiveItem.id == item_id))
    ).scalar_one()
    assert db_item.pending_payload_json is None

    # 8. Hybrid RAG + ExtractiveAnswerEngine retrieves archived conversation with verified citation!
    conv_id = (
        await client.post("/api/v1/chat/conversations", json={"vault_id": vid, "title": "Recall"}, headers=headers)
    ).json()["id"]
    ask = (
        await client.post(
            f"/api/v1/chat/conversations/{conv_id}/ask",
            json={"question": "Find my earlier discussion about Python CSV merging.", "mode": "hybrid"},
            headers=headers,
        )
    ).json()
    assert ask["sufficient_evidence"] is True
    assert ask["answer_mode"] == "extractive"
    assert ask["citations"][0]["relative_path"] == vault_rel_path
    assert "pandas.concat" in ask["answer"]

    # 9. Delete removes item from active queue status
    del_res = await client.delete(f"/api/v1/chat-archive/{item_id}", headers=headers)
    assert del_res.status_code == 200
    st = (await client.get(f"/api/v1/chat-archive/status?vault_id={vid}", headers=headers)).json()
    assert st["total"] == 0


@pytest.mark.asyncio
async def test_import_fallback_chatgpt_and_claude_exports(client: AsyncClient) -> None:
    headers, vid = await _register_vault(client, "ca_imp@example.com", "ca_imp_u", "ImportVault")

    chatgpt_export = [
        {
            "id": "gpt-exp-1",
            "title": "Async FastAPI Patterns",
            "create_time": 1730000000,
            "update_time": 1730000100,
            "mapping": {
                "n1": {
                    "message": {
                        "id": "m1",
                        "author": {"role": "user"},
                        "create_time": 1730000001,
                        "content": {"parts": ["Explain FastAPI Depends"]},
                    }
                },
                "n2": {
                    "message": {
                        "id": "m2",
                        "author": {"role": "assistant"},
                        "create_time": 1730000010,
                        "content": {"parts": ["Depends injects reusable dependencies cleanly."]},
                    }
                },
            },
        }
    ]
    preview = await client.post(
        "/api/v1/chat-archive/import",
        data={"vault_id": vid, "platform_hint": "chatgpt", "commit": "false"},
        files={"file": ("conversations.json", json.dumps(chatgpt_export).encode("utf-8"), "application/json")},
        headers=headers,
    )
    assert preview.status_code == 200
    assert preview.json()["committed"] is False
    assert preview.json()["total_parsed"] == 1
    assert preview.json()["queued"] == 0

    committed = await client.post(
        "/api/v1/chat-archive/import",
        data={"vault_id": vid, "platform_hint": "chatgpt", "commit": "true"},
        files={"file": ("conversations.json", json.dumps(chatgpt_export).encode("utf-8"), "application/json")},
        headers=headers,
    )
    assert committed.status_code == 200
    assert committed.json()["queued"] == 1

    # Claude export import
    claude_export = [
        {
            "uuid": "claude-exp-1",
            "name": "NetworkX Graph Notes",
            "created_at": "2026-01-01T10:00:00Z",
            "updated_at": "2026-01-01T10:05:00Z",
            "chat_messages": [
                {"uuid": "cm1", "sender": "human", "text": "What is MultiDiGraph?"},
                {"uuid": "cm2", "sender": "assistant", "text": "It supports multiple directed edges between nodes."},
            ],
        }
    ]
    cl = await client.post(
        "/api/v1/chat-archive/import",
        data={"vault_id": vid, "platform_hint": "claude", "commit": "true"},
        files={"file": ("claude_export.json", json.dumps(claude_export).encode("utf-8"), "application/json")},
        headers=headers,
    )
    assert cl.status_code == 200
    assert cl.json()["queued"] == 1

    # Bad non-JSON rejected
    bad = await client.post(
        "/api/v1/chat-archive/import",
        data={"vault_id": vid, "platform_hint": "chatgpt", "commit": "false"},
        files={"file": ("notes.txt", b"not json", "text/plain")},
        headers=headers,
    )
    assert bad.status_code == 400


async def test_unified_history(client: AsyncClient, monkeypatch) -> None:
    import httpx
    from app.core.config import get_settings

    headers, vid = await _register_vault(client, "hist@example.com", "history1", "Vault")
    other, _ = await _register_vault(client, "other@example.com", "history2", "Private")
    url = f"/api/v1/chat-archive/summary?vault_id={vid}"
    assert (await client.get(url, headers=other)).status_code == 404
    ids = []
    for platform in ("chatgpt", "gemini", "copilot", "claude"):
        payload = _sample_capture(vid, platform=platform, source_url=None)
        payload["messages"][1]["blocks"][0]["text"] = f"Use pandas.concat for CSV on {platform}."
        saved = await client.post("/api/v1/chat-archive/capture", json=payload, headers=headers)
        ids.append(saved.json()["id"])
        ack = {"id": ids[-1], "status": "written", "vault_relative_path": "test.md", "revision": 2}
        assert (await client.post("/api/v1/chat-archive/ack", json=ack, headers=headers)).status_code == 400
        ack["revision"] = 1
        assert (await client.post("/api/v1/chat-archive/ack", json=ack, headers=headers)).status_code == 200
    summary = (await client.get(url, headers=headers)).json()["summary"]
    for name in ("ChatGPT", "Gemini", "Microsoft Copilot", "Claude"):
        assert f"[{name}]" in summary
    assert "pd.read_csv" not in summary
    await client.delete(f"/api/v1/chat-archive/{ids[0]}", headers=headers)
    assert "[ChatGPT]" not in (await client.get(url, headers=headers)).json()["summary"]
    conv = await client.post("/api/v1/chat/conversations", json={"vault_id": vid}, headers=headers)
    path = "/api/v1/chat/conversations/" + conv.json()["id"]
    data = {"question": "How did I combine CSV files?", "use_history": True}
    settings = get_settings()
    monkeypatch.setattr(settings, "chat_ollama_model", "")
    answer = (await client.post(path + "/ask", json=data, headers=headers)).json()
    assert "pandas.concat" in answer["answer"] and not answer["citations"]
    assert len((await client.get(path + "/messages", headers=headers)).json()) == 2
    assert "[NEXUS]" in (await client.get(url, headers=headers)).json()["summary"]
    data["use_history"] = False
    assert not (await client.post(path + "/ask", json=data, headers=headers)).json()["history_summary"]

    async def local_model(self, endpoint, **kwargs):
        assert endpoint.startswith("http://127.0.0.1:")
        assert "pandas.concat" in kwargs["json"]["messages"][1]["content"]
        return httpx.Response(200, request=httpx.Request("POST", endpoint),
                              json={"message": {"content": "Combine the frames."}})

    monkeypatch.setattr(settings, "chat_ollama_model", "test")
    monkeypatch.setattr(httpx.AsyncClient, "post", local_model)
    data["use_history"] = True
    response = await client.request("POST", path + "/ask", json=data, headers=headers)
    assert response.json()["answer"] == "Combine the frames."
    assert response.json()["generated"]

    async def offline(*args, **kwargs):
        raise httpx.ConnectError("offline")

    monkeypatch.setattr(httpx.AsyncClient, "post", offline)
    response = await client.request("POST", path + "/ask", json=data, headers=headers)
    assert "pandas.concat" in response.json()["answer"] and not response.json()["generated"]


async def test_auto_reply_thread(client: AsyncClient) -> None:
    headers, vid = await _register_vault(client, "auto@example.com", "auto_reply", "Vault")
    capture = "/api/v1/chat-archive/capture"
    original = _sample_capture(vid)
    await client.post(capture, json=original, headers=headers)
    data = _sample_capture(vid, platform="gemini", source_url=None, request_reply=True)
    first = (await client.post(capture, json=data, headers=headers)).json()
    assert first["conversation_id"]
    path = "/api/v1/chat/conversations/" + first["conversation_id"] + "/messages"
    turns = (await client.get(path, headers=headers)).json()
    assert len(turns) == 2 and "[ChatGPT]" in turns[-1]["content"]
    assert "[Gemini]" not in turns[-1]["content"]
    data["messages"][1]["blocks"][0]["text"] = "Revised response"
    await client.post(capture, json=data, headers=headers)
    assert len((await client.get(path, headers=headers)).json()) == 2
    data["messages"].append({"role": "user", "sequence": 2, "message_id": "m3",
                             "blocks": [{"type": "text", "text": "Which CSV library?"}]})
    second = (await client.post(capture, json=data, headers=headers)).json()
    assert second["conversation_id"] == first["conversation_id"]
    assert len((await client.get(path, headers=headers)).json()) == 4
    await client.delete("/api/v1/chat-archive/" + first["id"], headers=headers)
    assert (await client.post(capture, json=data, headers=headers)).status_code == 400


async def test_new_chat_recalls_obsidian_and_all_provider_archives(client: AsyncClient) -> None:
    headers, vault = await _register_vault(client, "cross@example.com", "cross123", "Cross")
    sync = f"/api/v1/vaults/{vault}/sync/event"
    path = "Projects/Orchid.md"
    note = {"event_type": "create", "relative_path": path, "title": "Orchid deployment",
            "content": "Orchid deployment uses the violet cluster with a nightly backup."}
    assert (await client.post(sync, headers=headers, json=note)).json()["status"] == "created"
    for platform in ("claude", "copilot", "gemini", "chatgpt"):
        payload = _sample_capture(vault, platform=platform, source_url=None)
        payload["messages"][0]["blocks"][0]["text"] = "Which cluster handles Orchid deployment?"
        payload["messages"][1]["blocks"][0]["text"] = f"Orchid deployment decision on {platform}."
        response = await client.post("/api/v1/chat-archive/capture", headers=headers, json=payload)
        assert response.status_code == 200
    conv = "/api/v1/chat/conversations"
    thread = (await client.post(conv, headers=headers, json={"vault_id": vault})).json()
    response = await client.post(f"{conv}/{thread['id']}/ask", headers=headers, json={
        "question": "Which cluster handles Orchid deployment?", "use_history": True})
    result = response.json()
    assert "violet cluster" in result["answer"]
    assert path in [c["relative_path"] for c in result["citations"]]
    for provider in ("Claude", "Microsoft Copilot", "ChatGPT", "Gemini"):
        assert f"[{provider}]" in result["history_summary"]
    fresh = (await client.post(conv, headers=headers, json={"vault_id": vault})).json()
    continued = (await client.post(f"{conv}/{fresh['id']}/ask", headers=headers, json={
        "question": "Continue where we left off", "use_history": True})).json()
    assert "Orchid" in continued["history_summary"]
    assert "orchid" in continued["rewritten_query"].lower()


async def test_obsidian_renderer_to_new_conversation(client: AsyncClient, tmp_path) -> None:
    """Round trip the actual plugin renderer through a disposable vault and SQLite."""
    import shutil
    import subprocess
    from pathlib import Path

    node = shutil.which("node")
    version = subprocess.check_output([node, "-p", "process.versions.node"], text=True) if node else "0.0"
    if tuple(map(int, version.split(".")[:2])) < (22, 6):
        pytest.skip("The Obsidian renderer integration needs Node 22.6+")
    headers, vault = await _register_vault(client, "notes@example.com", "notes123", "Notes")
    base = "/api/v1/chat-archive"
    for provider in ["claude", "gemini", "copilot", "chatgpt"]:
        capture = _sample_capture(vault, platform=provider, source_url=None)
        saved = await client.post(base + "/capture", json=capture, headers=headers)
        assert saved.status_code == 200
    pending = (await client.get(f"{base}/pending?vault_id={vault}", headers=headers)).json()
    assert len(pending) == 4
    render = """
        import { readFileSync } from "node:fs";
        import { archiveFolder, renderArchiveMarkdown, sanitizeArchiveFilename }
            from "./obsidian-plugin/src/chatArchive.ts";
        const items = JSON.parse(readFileSync(0, "utf8"));
        process.stdout.write(JSON.stringify(items.map(item => ({
          path: archiveFolder("NEXUS AI/Chat Archive", item) + "/" + sanitizeArchiveFilename(item.title) + ".md",
          content: renderArchiveMarkdown(item)
        }))));
    """
    output = subprocess.run(
        [node, "--experimental-strip-types", "--input-type=module", "-e", render],
        input=json.dumps(pending).encode(), capture_output=True, timeout=30, check=True,
        cwd=Path(__file__).resolve().parents[2],
    )
    paths = set()
    for item, result in zip(pending, json.loads(output.stdout), strict=True):
        summary = item["payload"]["summary"]
        assert summary == ["Use pandas.concat to combine CSV dataframes into one output file."]
        assert "## Summary\n\n- " + summary[0] in result["content"]
        relative = result["path"]
        assert relative.startswith("NEXUS AI/Chat Archive/" + item["platform_folder"] + "/")
        file = tmp_path / relative
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(result["content"], encoding="utf-8")
        paths.add(relative)
        sync = await client.post(f"/api/v1/vaults/{vault}/sync/event", headers=headers, json={
            "relative_path": relative, "event_type": "create", "title": item["title"],
            "content": file.read_text(encoding="utf-8"),
        })
        assert sync.json()["status"] == "created"
        ack = await client.post(base + "/ack", headers=headers, json={
            "id": item["id"], "revision": item["revision"], "status": "written",
            "vault_relative_path": relative,
        })
        assert ack.json()["delivery_status"] == "acknowledged"
    assert len(paths) == 4
    assert (await client.get(f"{base}/pending?vault_id={vault}", headers=headers)).json() == []
    route = "/api/v1/chat/conversations"
    thread = (await client.post(route, headers=headers, json={"vault_id": vault})).json()
    answer = (await client.post(f"{route}/{thread['id']}/ask", headers=headers, json={
        "question": "How do I merge multiple CSV files in Python?", "use_history": True,
    })).json()
    assert "pandas.concat" in answer["answer"]
    assert answer["citations"][0]["relative_path"] in paths
