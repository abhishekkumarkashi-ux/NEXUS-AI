# NEXUS AI — API Design

Base URL: `/api/v1` (default `http://127.0.0.1:8000/api/v1`)
Authentication: `Authorization: Bearer <jwt_token>` (except health & auth login/register endpoints).

## Health & System
- `GET /health` — Liveness probe (public)
- `GET /health/ready` / `GET /readyz` — Readiness probe verifying DB connectivity and initialized schema (public)
- `GET /api/v1/system/status` — System metadata, privacy mode, `answer_engine`, `answer_mode`, `retrieval_fusion`, embedding & vector config (auth)

## Auth (`/api/v1/auth`)
- `POST /register` — Create user account
- `POST /login` — Obtain JWT access token
- `GET /me` — Current authenticated user

## Vaults & Sync (`/api/v1/vaults`)
- `GET /` — List vaults
- `POST /` — Register a vault
- `GET /{vault_id}` — Get vault details
- `PATCH /{vault_id}` — Update vault
- `DELETE /{vault_id}` — Delete vault
- `POST /{vault_id}/sync/event` — Process single note event (create/modify/rename/delete)
- `POST /{vault_id}/sync/batch` — Batch incremental sync
- `GET /{vault_id}/sync/status` — Indexing status

## Notes & Ingestion (`/api/v1/notes`)
- `GET /` — List/filter notes
- `POST /` — Create/ingest note
- `POST /ingest/file` — Upload & ingest supported document
- `POST /ingest/text` — Ingest pasted text
- `GET /{note_id}` — Note detail + versions
- `PATCH /{note_id}` — Update note metadata
- `DELETE /{note_id}` — Soft-delete note and remove from active retrieval
- `POST /{note_id}/reindex` — Re-run chunking and embedding

## Search & RAG (`/api/v1/search`, `/api/v1/chat`)
- `POST /api/v1/search` — Hybrid / vector / keyword search with metadata filters
- `POST /api/v1/chat/conversations` — Create conversation
- `GET /api/v1/chat/conversations` — List conversations
- `GET /api/v1/chat/conversations/{id}/messages` — Message history
- `POST /api/v1/chat/conversations/{id}/ask` — Model-independent extractive Q&A over hybrid RAG returning `answer_mode: "extractive"`, `answer_engine: "extractive_engine"`, `sufficient_evidence`, `citations`, `evidence`, `subquestion_coverage`, and `retrieval` metadata (`vector_search`, `keyword_search`, `fusion: "rrf"`).

## Adaptive Memory (`/api/v1/memories`)
- `GET /` — List/search memories (filter by category, status, min score, pinned)
- `POST /` — Create memory
- `POST /extract/{note_id}` — Extract structured memories from a note
- `GET /{memory_id}` — Detail + provenance sources
- `PATCH /{memory_id}` — Update / pin / archive
- `POST /{memory_id}/reinforce` — Reinforce memory score
- `GET /reviews/pending` — Pending expiration/conflict/consolidation reviews
- `POST /reviews/{review_id}/resolve` — Resolve review decision

## Knowledge Graph (`/api/v1/graph`)
- `GET /entities` — List/search entities
- `GET /relationships` — List relationships with evidence
- `POST /extract/{note_id}` — Extract entities & relationships from a note
- `GET /subgraph` — Subgraph around an entity or full vault summary
- `GET /related-notes/{note_id}` — Graph-discovered related notes

## Intelligence (`/api/v1/intelligence`)
- `GET /health-report` — Consolidated knowledge health metrics
- `GET /gaps` — Knowledge gap suggestions
- `GET /contradictions` — Contradiction pairs with evidence
- `GET /consolidations` — Overlapping note consolidation proposals
- `GET /cross-project` — Cross-project reuse recommendations
- `GET /recommendations` — Proactive suggestions

## Projects & Tasks (`/api/v1/projects`, `/api/v1/tasks`)
- Standard CRUD endpoints for projects and tasks.

## Agents (`/api/v1/agents`)
- `GET /` — List available agents & descriptions
- `POST /run` — Launch agent task
- `GET /runs` — List agent runs
- `GET /runs/{run_id}` — Run status, output, and actions
- `POST /runs/{run_id}/cancel` — Cancel run
- `GET /approvals/pending` — Actions awaiting human approval
- `POST /approvals/{action_id}` — Approve or reject proposed action

## Data Governance & Audit (`/api/v1/admin`)
- `GET /audit-logs` — View audit trail
- `POST /export` — Export vault knowledge (JSON)
- `POST /backup` — Create SQLite backup snapshot
