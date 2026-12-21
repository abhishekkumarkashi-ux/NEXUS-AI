# NEXUS AI — Complete Project Audit & Repair Plan

> Audit conducted directly against the live working tree at
> `C:\Users\hp world\.gemini\antigravity\scratch\AgentVC\NEXUS-AI` (branch `master`, HEAD `5b8fe98`, tracking `origin/main`).
> No secrets or credentials are printed in this document.

---

## 1. Environment Snapshot

| Component | Observed Value |
|---|---|
| OS | Windows 10/11 (PowerShell 5.1) |
| Python | 3.12.10 (`.venv\Scripts\python.exe`) |
| FastAPI | 0.168.3 |
| Node / npm | v24.12.0 / 11.6.2 |
| Docker / Compose | 29.10.1 / v5.8.1 |
| Obsidian Desktop | Installed at `C:\Program Files\Obsidian\Obsidian.exe` |
| Git status (at start) | `M .env.example`, `?? NEXUS-AI/` (accidental nested clone at `5b8fe98`, preserved untouched) |
| Existing SQLite DB | `data/nexus.db` (352,256 bytes, 18 tables, Alembic rev `9d1e1ddcdf23`, 0 users/vaults/notes/memories) |
| Tracked `.env`? | No (`.env` is gitignored; only `.env.example` is tracked) |
| Registered FastAPI routes | 82 routes before `/readyz` alias (83 after) |

---

## 2. Reproduction of Reported Runtime Issues

### Issue A — Wrong application responding on port 8000 (`CONFIRMED`)
- **Command / Probe**: `GET http://127.0.0.1:8000/openapi.json` and `Get-NetTCPConnection -LocalPort 8000`
- **Observed**: Port `127.0.0.1:8000` is bound by PID `19264` (`com.docker.backend`) forwarding to running Docker container **`agentvcs-agentvcs-1`** (`127.0.0.1:8000->8000/tcp`). OpenAPI returned:
  ```json
  {"title":"AgentVCS","description":"A shared claims ledger and enforcement layer for AI coding agents.","version":"0.1.0"}
  ```
- **Additional containers running (untouched)**: `agentvcs-clean-test-caddy-1`, `agentvcs-clean-test-agentvcs-1`, `agentvcs-clean-test-postgres-1`.
- **Root cause**: External Docker container (`AgentVCS`) occupies host port `8000`, which is also NEXUS AI's default port.
- **Safety action**: Did NOT stop or alter any AgentVCS container.

### Issue B — NEXUS backend exits immediately on port 8001 (`NOT REPRODUCED AS CRASH; HARDENING NEEDED`)
- **Command / Probe**:
  - `.\.venv\Scripts\uvicorn.exe app.main:app --app-dir backend --host 127.0.0.1 --port 8001`
  - `.\.venv\Scripts\uvicorn.exe app.main:app --app-dir backend --host 127.0.0.1 --port 8001 --reload`
- **Observed**: Both invocations started cleanly, stayed alive, and responded:
  - `GET /openapi.json` → `title: "NEXUS AI", version: "0.1.0"`
  - `GET /health` → `200 {"status":"ok","app":"NEXUS AI","version":"0.1.0","env":"development"}`
  - `GET /health/ready` → `200 {"status":"ready","database":"connected","app":"NEXUS AI","privacy_mode":"local_only"}`
- **Likely cause of earlier exit**: External shell termination (Ctrl+C / EOF / IDE task shutdown), or attempting to bind port `8000` when occupied.
- **Real defects discovered during inspection**:
  1. `/health/ready` only ran `SELECT 1`, so an unmigrated/empty SQLite database would falsely report `ready`.
  2. No `/readyz` alias existed (only `/health/ready`).
  3. `/readyz` was not in `RateLimitMiddleware`'s `_EXEMPT_PATHS`.
  4. Backend default port (`8000`) lacks an obvious non-conflicting setup instruction when AgentVCS occupies `8000`.

### Issue C — Dashboard login displays `Not Found` (`CONFIRMED`)
- **Command / Probe**: `POST http://127.0.0.1:8000/api/v1/auth/login`
- **Observed**: `HTTP 404` from **AgentVCS** (which has no `/api/v1/auth/login` route).
- **Root cause**: `dashboard/vite.config.ts` hardcoded `"/api": "http://127.0.0.1:8000"` and `"/health": "http://127.0.0.1:8000"`.
- **Additional frontend defects found**:
  1. `dashboard/src/api.ts` did not parse FastAPI `422` validation error arrays (`detail: [{loc, msg, type}]` rendered as `[object Object]`).
  2. `dashboard/src/api.ts` did not handle `401` token expiration by clearing stale JWT and returning to login.
  3. `dashboard/src/api.ts` lacked a `checkHealth()` helper verifying `app === "NEXUS AI"`.
  4. `dashboard/src/App.tsx` had no error handling in `handleCreateVault`, no Sign Out/Settings button in the zero-vault state, and did not clear stale auth error when switching Login/Register tabs.
  5. `dashboard/src/pages/SettingsPage.tsx` did not expose a Connection Test button or the active Vault ID (needed for Obsidian plugin configuration).
  6. Several page actions (`MemoryPage`, `GraphPage`, `ProjectsPage`, `HealthPage`, `AssistantPage`, `AgentsPage`) lacked `try/catch` error banners.

### Issue D — Configuration & Secrets (`SECURITY ISSUE FOUND`)
- `.env` exists locally and is gitignored (not tracked). Key names match `.env.example`. Only `SECRET_KEY` differs between `.env` (48 chars) and `.env.example` (43 chars). `LLM_API_KEY`, `QDRANT_API_KEY`, and `DEFAULT_VAULT_PATH` are empty.
- **Finding**: `.env.example` had an uncommitted local modification replacing the placeholder `SECRET_KEY` with a 43-character random-looking value (with a leading space after `=`).
- **Action**: Restore `.env.example` to a safe placeholder (`SECRET_KEY="change-me-in-production-use-secrets-token-urlsafe-32"`) and advise rotating that value if it was ever used anywhere else.

---

## 3. Additional Code-Level Findings

| ID | Area | Severity | Finding |
|---|---|---|---|
| F-01 | `backend/app/services/admin_service.py` | Medium | `restore_sqlite_backup()` calls `.resolve()` before checking `is_symlink()`, so intra-directory symlinks are not rejected prior to dereferencing. |
| F-02 | `obsidian-plugin/src/apiClient.ts` | Medium | `checkHealth()` only checks `data.status === "ok"` without verifying `data.app === "NEXUS AI"`, risking false-positive health checks against another service. |
| F-03 | `obsidian-plugin/src/main.ts` | Low | `flushQueue()` treats missing `response.results[idx]` as success; rename of a non-`.md` file to `.md` should send content as a `create`/`modify` event instead of empty `rename`. |
| F-04 | `backend/app/api/v1/admin.py` | Medium (Design) | `/admin/backup`, `/admin/backups`, `/admin/restore` require auth only (not `is_superuser`). Acceptable in single-user local mode, but must be documented as a multi-user limitation. |
| F-05 | `docker-compose.yml` | Low | Host ports `8000` and `5173` are hardcoded rather than parameterized (`NEXUS_BACKEND_PORT`, `NEXUS_DASHBOARD_PORT`), causing conflict with AgentVCS on `8000`. |
| F-06 | `docker/nginx.conf` | Low | Missing `/readyz` proxy location alongside `/health`. |
| F-07 | Working tree (`NEXUS-AI/`) | Info | Accidental untracked nested clone at `NEXUS-AI/NEXUS-AI/` (commit `5b8fe98`). Left intact per safety rules; user may remove manually if undesired. |
| F-08 | `dashboard/vite.config.ts` | High | Hardcoded `http://127.0.0.1:8000` proxy target caused Issue C; should honor `VITE_API_PROXY_TARGET`. |

---

## 4. Repair Plan

1. **Backend (`backend/app/main.py`, `backend/app/core/middleware.py`, `backend/app/services/admin_service.py`)**:
   - Add `/readyz` alias alongside `/health/ready` and verify schema table presence (`SELECT 1 FROM users LIMIT 1`) plus `SELECT 1`.
   - Exempt `/readyz` in `RateLimitMiddleware`.
   - Fix symlink check in `restore_sqlite_backup()` to run before `.resolve()`.
2. **Configuration & Docker (`.env.example`, `docker-compose.yml`, `docker/nginx.conf`)**:
   - Restore safe placeholder `SECRET_KEY` in `.env.example` (never leaking the modified value).
   - Parameterize `NEXUS_BACKEND_PORT` (default `8000`) and `NEXUS_DASHBOARD_PORT` (default `5173`) in `docker-compose.yml`.
   - Add `/readyz` proxy in `docker/nginx.conf`.
3. **Dashboard (`dashboard/vite.config.ts`, `dashboard/src/api.ts`, `dashboard/src/App.tsx`, pages)**:
   - Make Vite proxy target configurable via `VITE_API_PROXY_TARGET` (default `http://127.0.0.1:8000`, documented as `8001` when port `8000` is occupied).
   - Add `checkHealth()`, `VITE_API_BASE_URL` fallback, FastAPI 422 array formatting, and `401` session-expiry handler.
   - Fix error handling in `App.tsx` and key pages; expose Sign Out/Settings in zero-vault state; add Test Connection + Active Vault ID copy helper in `SettingsPage.tsx`.
4. **Obsidian Plugin (`obsidian-plugin/src/apiClient.ts`, `obsidian-plugin/src/main.ts`, `obsidian-plugin/tests/plugin.test.ts`)**:
   - Verify `data.app === "NEXUS AI"` in `checkHealth()`.
   - Guard missing `response.results[idx]` in `flushQueue()` and handle non-`.md` → `.md` rename safely.
   - Add regression tests in `plugin.test.ts`.
5. **Automated Verification & Deliverables**:
   - Add comprehensive route-coverage test suite (`backend/tests/test_api_audit.py`) exercising all 83 routes.
   - Add `scripts/smoke_test.py` against a live running NEXUS AI backend on port `8001`.
   - Run backend `pytest` + `ruff`, dashboard `typecheck` + `build`, obsidian plugin `typecheck` + `vitest` + `build`, Docker Compose config/build checks, and live smoke test.
   - Write `docs/API_ENDPOINT_AUDIT.md`, `docs/RUNTIME_SETUP_WINDOWS.md`, `docs/OBSIDIAN_CONNECTION_GUIDE.md`, `docs/KNOWN_LIMITATIONS.md`, `docs/FINAL_VALIDATION_REPORT.md`, and update `docs/TASK_TRACKER.md`.
