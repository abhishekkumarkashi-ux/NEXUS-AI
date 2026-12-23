# Universal Chat Archive — Architecture Compatibility Report

## Existing Repository Findings

- **LLM-free status**: Verified. No generative LLM providers or dependencies exist. Answering uses `ExtractiveAnswerEngine` (`answer_mode="extractive"`) over Hybrid RAG (`local_hash` 384d + `BM25Okapi` + RRF `k=60` + verified citations).
- **Database & Migrations**: Async SQLAlchemy 2 (`backend/app/db/base.py`, `session.py`) with Alembic (`backend/alembic/versions/9d1e1ddcdf23_initial_schema_17_core_tables.py`, `render_as_batch=True`). Adding a single operational delivery queue table `chat_archive_items` via a new reversible Alembic migration fits existing conventions cleanly.
- **Auth & Vault Ownership**: Existing `get_current_user` (`backend/app/api/deps.py`), `get_user_vault_or_404` (`backend/app/services/workspace_service.py`), and `record_audit` (`backend/app/services/auth_service.py`) are reused unchanged.
- **Obsidian Sync & Indexing**: `sync_service.process_sync_event()` already creates/updates/indexes notes immediately (chunking + `local_hash` vectors). When the Obsidian plugin writes `NEXUS AI/Chat Archive/<Platform>/<File>.md` and calls `sendSyncEvent()`, the archived conversation becomes searchable through existing Hybrid RAG with **zero duplicate RAG implementation**.
- **Plugin Readiness**: `obsidian-plugin/` already has `NexusApiClient`, `NexusSettingTab`, `NexusSidebarView`, `SyncQueue`, and `app.vault` access. Extending it cleanly avoids creating a second plugin.
- **Ports**: Default backend port in config is `8000` (local Windows dev uses `8001` when `AgentVCS` holds `8000`); dashboard Vite dev server uses `5173` with `VITE_API_PROXY_TARGET`.
- **Canonical Storage Rule**: `chat_archive_items` stores metadata and a **temporary** `pending_payload_json` column cleared to `NULL` immediately upon plugin vault-write acknowledgment (`POST /api/v1/chat-archive/ack`). The latest normalized messages also remain in `history_json` for NEXUS recall until archive deletion. Separate NEXUS replies and Markdown persist independently.

## Integration Boundaries

| Layer | Addition | Existing Code Reused |
|---|---|---|
| Backend (`backend/app/chat_archive/`) | `models`, `schemas`, `security`, `deduplication`, `parser`, `repository`, `queue`, `service`, `routes` | `get_current_user`, `get_user_vault_or_404`, `record_audit`, `Base`, `api_router`, `RateLimitMiddleware` |
| Migration | `a1b2c3d4e5f6_add_chat_archive_items.py` | Alembic `render_as_batch=True` |
| Extension (`browser-extension/`) | Manifest V3 TS extension + 4 adapters + capture engine + popup | Authenticates directly to `/api/v1/chat-archive/*` |
| Obsidian Plugin | `src/chatArchive.ts` + settings/sidebar/commands | `NexusApiClient`, `sendSyncEvent()`, `app.vault` |
| Dashboard | `src/pages/ChatArchivePage.tsx` + `api.ts` methods | `ui.tsx`, existing Tailwind classes, `/api/v1/search` |
