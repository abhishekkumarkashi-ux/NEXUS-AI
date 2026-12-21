#!/usr/bin/env python3
"""Live API smoke test for a running NEXUS AI backend.

Usage:
    python scripts/smoke_test.py --base-url http://127.0.0.1:8001
"""

from __future__ import annotations

import argparse
import os
import sys
import uuid
from dataclasses import dataclass

import httpx


@dataclass
class CheckResult:
    name: str
    status: str  # PASS | FAIL | BLOCKED
    detail: str


def run_smoke_test(base_url: str, timeout: float = 15.0) -> int:
    base = base_url.rstrip("/")
    results: list[CheckResult] = []
    token = ""
    vault_id = ""
    user_created = False
    suffix = uuid.uuid4().hex[:8]
    email = f"smoke_{suffix}@example.com"
    username = f"smoke_{suffix}"
    password = f"SmokeTest!{suffix}"

    def record(name: str, ok: bool, detail: str, blocked: bool = False) -> None:
        status = "BLOCKED" if blocked else ("PASS" if ok else "FAIL")
        results.append(CheckResult(name=name, status=status, detail=detail))

    with httpx.Client(base_url=base, timeout=timeout) as client:
        # 1. Availability & identity check
        try:
            health = client.get("/health")
            data = health.json() if health.status_code == 200 else {}
            if health.status_code != 200 or data.get("app") != "NEXUS AI":
                record(
                    "GET /health (identity)",
                    False,
                    f"HTTP {health.status_code}, app={data.get('app')!r}",
                )
                _print_report(base, results)
                return 1
            record("GET /health (identity)", True, f"app={data['app']} v{data.get('version')}")
        except Exception as exc:
            record("GET /health (identity)", False, f"unreachable: {exc}")
            _print_report(base, results)
            return 1

        # 2. Readiness endpoints
        for rpath in ("/health/ready", "/readyz"):
            r = client.get(rpath)
            record(f"GET {rpath}", r.status_code == 200, f"HTTP {r.status_code}")

        # 3. OpenAPI enumeration
        oa_res = client.get("/openapi.json")
        if oa_res.status_code == 200:
            oa = oa_res.json()
            route_count = sum(len(ops) for ops in oa.get("paths", {}).values())
            record(
                "GET /openapi.json",
                oa.get("info", {}).get("title") == "NEXUS AI" and route_count > 0,
                f"title={oa.get('info', {}).get('title')!r}, routes={route_count}",
            )
        else:
            record("GET /openapi.json", False, f"HTTP {oa_res.status_code}")

        # 4. Unauthorized rejection
        unauth = client.get("/api/v1/vaults")
        record("AUTH guard (no token)", unauth.status_code == 401, f"HTTP {unauth.status_code}")
        bad_tok = client.get("/api/v1/auth/me", headers={"Authorization": "Bearer invalid.jwt"})
        record("AUTH guard (bad token)", bad_tok.status_code == 401, f"HTTP {bad_tok.status_code}")

        # 5. Register & login unique temp user
        reg = client.post(
            "/api/v1/auth/register",
            json={"email": email, "username": username, "password": password},
        )
        user_created = reg.status_code == 201
        record("POST /api/v1/auth/register", user_created, f"HTTP {reg.status_code}")
        if not user_created:
            _print_report(base, results)
            return 1

        try:
            login = client.post(
                "/api/v1/auth/login",
                json={"email": email, "password": password},
            )
            ok_login = login.status_code == 200 and "access_token" in login.json()
            record("POST /api/v1/auth/login", ok_login, f"HTTP {login.status_code}")
            if not ok_login:
                return 1
            token = login.json()["access_token"]
            headers = {"Authorization": f"Bearer {token}"}

            # 6. Core profile & system status
            me = client.get("/api/v1/auth/me", headers=headers)
            record("GET /api/v1/auth/me", me.status_code == 200, f"HTTP {me.status_code}")
            st = client.get("/api/v1/system/status", headers=headers)
            st_ok = st.status_code == 200 and "secret_key" not in st.json()
            record("GET /api/v1/system/status", st_ok, f"HTTP {st.status_code}")

            # 7. Vault create / list / get
            vc = client.post(
                "/api/v1/vaults",
                json={"name": f"SmokeVault-{suffix}", "description": "Temporary smoke test vault"},
                headers=headers,
            )
            record("POST /api/v1/vaults", vc.status_code == 201, f"HTTP {vc.status_code}")
            if vc.status_code == 201:
                vault_id = vc.json()["id"]

            vl = client.get("/api/v1/vaults", headers=headers)
            record(
                "GET /api/v1/vaults",
                vl.status_code == 200 and any(v["id"] == vault_id for v in vl.json()),
                f"HTTP {vl.status_code}",
            )

            # 8. Ingest note & verify search + citations
            ing = client.post(
                "/api/v1/notes/ingest/text",
                json={
                    "vault_id": vault_id,
                    "relative_path": "Smoke/HybridRAG.md",
                    "title": "Hybrid RAG",
                    "content": "# Hybrid RAG\nNEXUS AI combines vector search and BM25 keyword ranking via Reciprocal Rank Fusion.",
                    "source_type": "paste",
                },
                headers=headers,
            )
            record("POST /api/v1/notes/ingest/text", ing.status_code == 200, f"HTTP {ing.status_code}")
            note_id = ing.json().get("note_id", "") if ing.status_code == 200 else ""

            srch = client.post(
                "/api/v1/search",
                json={"vault_id": vault_id, "query": "Reciprocal Rank Fusion", "mode": "hybrid", "top_k": 5},
                headers=headers,
            )
            srch_ok = srch.status_code == 200 and srch.json().get("total_hits", 0) >= 1
            record(
                "POST /api/v1/search",
                srch_ok,
                f"HTTP {srch.status_code}, hits={srch.json().get('total_hits') if srch.status_code == 200 else 0}",
            )

            # 9. Chat ask (deterministic extractive answering over hybrid RAG)
            conv = client.post(
                "/api/v1/chat/conversations",
                json={"vault_id": vault_id, "title": "Smoke Chat"},
                headers=headers,
            )
            if conv.status_code == 201:
                cid = conv.json()["id"]
                ask = client.post(
                    f"/api/v1/chat/conversations/{cid}/ask",
                    json={"question": "How does NEXUS AI combine search?", "mode": "hybrid"},
                    headers=headers,
                )
                ask_data = ask.json() if ask.status_code == 200 else {}
                record(
                    "POST /api/v1/chat/.../ask",
                    ask.status_code == 200
                    and ask_data.get("answer_mode") == "extractive"
                    and bool(ask_data.get("citations")),
                    f"HTTP {ask.status_code}, mode={ask_data.get('answer_mode')}, engine={ask_data.get('answer_engine')}",
                )
            else:
                record("POST /api/v1/chat/conversations", False, f"HTTP {conv.status_code}")

            # 10. Memory, graph, intelligence, agents, projects/tasks, export
            mem = client.post(
                "/api/v1/memories",
                json={
                    "vault_id": vault_id,
                    "category": "semantic",
                    "title": "Smoke Fact",
                    "content": "NEXUS AI preserves original Obsidian notes.",
                },
                headers=headers,
            )
            record("POST /api/v1/memories", mem.status_code == 201, f"HTTP {mem.status_code}")

            if note_id:
                ge = client.post(f"/api/v1/graph/extract/{note_id}", headers=headers)
                record("POST /api/v1/graph/extract/{note_id}", ge.status_code == 200, f"HTTP {ge.status_code}")

            hr = client.get(f"/api/v1/intelligence/health-report?vault_id={vault_id}", headers=headers)
            record("GET /api/v1/intelligence/health-report", hr.status_code == 200, f"HTTP {hr.status_code}")

            ag = client.post(
                "/api/v1/agents/run",
                json={"vault_id": vault_id, "agent_name": "maintenance", "input_json": {}},
                headers=headers,
            )
            record("POST /api/v1/agents/run", ag.status_code == 200, f"HTTP {ag.status_code}")

            exp = client.post(f"/api/v1/admin/export/{vault_id}", headers=headers)
            record("POST /api/v1/admin/export/{vault_id}", exp.status_code == 200, f"HTTP {exp.status_code}")

            # Optional remote Qdrant check (default uses local vector store; no LLM required)
            record(
                "Optional remote Qdrant",
                False,
                "Not required in default local mode (no generative LLM or external API key needed)",
                blocked=True,
            )
        finally:
            if user_created and token:
                cleanup = client.delete("/api/v1/admin/account", headers={"Authorization": f"Bearer {token}"})
                record("CLEANUP DELETE /api/v1/admin/account", cleanup.status_code == 200, f"HTTP {cleanup.status_code}")

    _print_report(base, results)
    return 1 if any(r.status == "FAIL" for r in results) else 0


def _print_report(base_url: str, results: list[CheckResult]) -> None:
    print(f"\n=== NEXUS AI Smoke Test Report ({base_url}) ===")
    for r in results:
        print(f"  [{r.status:7s}] {r.name}: {r.detail}")
    passed = sum(1 for r in results if r.status == "PASS")
    failed = sum(1 for r in results if r.status == "FAIL")
    blocked = sum(1 for r in results if r.status == "BLOCKED")
    print(f"Summary: {passed} PASS, {failed} FAIL, {blocked} BLOCKED\n")


def main() -> int:
    parser = argparse.ArgumentParser(description="Run live smoke tests against NEXUS AI API")
    parser.add_argument(
        "--base-url",
        default=os.environ.get("NEXUS_BASE_URL", "http://127.0.0.1:8001"),
        help="Target NEXUS AI backend base URL (default: http://127.0.0.1:8001)",
    )
    args = parser.parse_args()
    return run_smoke_test(args.base_url)


if __name__ == "__main__":
    sys.exit(main())
