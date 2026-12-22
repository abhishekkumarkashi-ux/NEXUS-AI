# NEXUS AI — Phase Change Log

This file records every feature, fix, audit resolution, file addition, and verification result across every development phase. Update this file at the end of every phase.

---

## Universal Chat Archive (LLM-Free)
- **Status**: COMPLETED (live browser validation against chatbot accounts pending)
- **Verification**:
  - Alembic round-trip (`9d1e1ddcdf23 → a1b2c3d4e5f6 → downgrade → upgrade`): exit `0`
  - Backend `ruff check`: `All checks passed!`; `pytest -q`: **`61 passed, 1 skipped in 50.84s`**
  - Dashboard: `tsc --noEmit` & `vite build` exit `0` (`dist/assets/index-BTDnzJru.js` `208.71 kB` / gzip `61.18 kB`)
  - Obsidian Plugin: `tsc --noEmit`, **`13/13` Vitest**, `esbuild production` exit `0`
  - MV3 Browser Extension: `npm install`, `tsc --noEmit`, **`7/7` Vitest**, `esbuild` exit `0`
- **Added**:
  - `backend/app/chat_archive/` (`models`, `schemas`, `security`, `deduplication`, `parser`, `repository`, `queue`, `service`, `routes`) + migration `a1b2c3d4e5f6_add_chat_archive_items.py`
  - `browser-extension/` (Manifest V3 TypeScript extension, 4 independent adapters, normalizer, capture engine, popup UI, DOM-fixture Vitest suite)
  - `obsidian-plugin/src/chatArchive.ts` & `tests/chatArchive.test.ts` (safe `nexus_archive_id` collision protection, `Archive Index.md`, immediate sync + ack-after-write)
  - `dashboard/src/pages/ChatArchivePage.tsx` (browse, platform filter, title filter, Hybrid RAG content search, retry/delete, export import preview/queue)
  - `backend/tests/test_chat_archive.py`, `docs/CHAT_ARCHIVE_COMPATIBILITY.md`, `docs/CHAT_ARCHIVE_GUIDE.md`

---

## Model-Independent Extractive Intelligence Migration
- **Status**: COMPLETED
- **Verification**:
  - `ruff check backend scripts/run_benchmark.py scripts/smoke_test.py`: `All checks passed!`
  - `pytest -q`: **`58 passed, 1 skipped in 65.22s`** (Windows symlink privilege test skipped)
  - Zero-LLM code scan: `0` remaining runtime generative LLM imports/configs (only negative test assertions remain)
  - Dashboard: `tsc --noEmit` (0 errors), `vite build` (`dist/assets/index-BKy00HgP.js` `198.96 kB` / gzip `58.99 kB`)
  - Obsidian Plugin: `tsc --noEmit` (0 errors), `vitest` (`9 passed`), `esbuild production` exit `0`
  - Docker Compose: `docker compose config --quiet` exit `0`
  - Benchmark refreshed (`scripts/run_benchmark.py`, `local_hash v1.0 384d`, `extractive_engine`): hybrid MRR `0.95`, Recall@5 `1.0`, citations `50/50 (100%)`, adaptive memory boost `+0.2883`
- **Removed**:
  - `backend/app/providers/llm.py` (`OllamaLLMProvider`, `OpenAICompatibleLLMProvider`, `GeminiLLMProvider`, `ExtractiveLocalLLMProvider`, `get_llm_provider`)
  - `LLMProvider` protocol from `backend/app/providers/base.py`
  - `LLM_PROVIDER`, `LLM_MODEL`, `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_TIMEOUT_SECONDS` from `config.py`, `.env.example`, `docker-compose.yml`
  - `model_used`, `fallback_used`, `generation_error` from `AskResponse` and dashboard badges
- **Added**:
  - `backend/app/engines/answer_engine.py`: Standalone deterministic `ExtractiveAnswerEngine` with configurable normalized scoring (`query_overlap`, `phrase_match`, `retrieval_score`, `keyword_score`, `vector_score`, `heading_match`, `source_confidence`, `completeness`, `duplicate_penalty`), technical token preservation (`C++`, `C#`, `SQL`, `BFS`, `DFS`, `API`, `HTTP`), Markdown list/heading/fenced-code handling, deduplication, comparison & multi-part question coverage.
  - `backend/tests/test_extractive_answer_engine.py`: Unit, determinism, comparison, multi-part, config-absence, and outbound-HTTP-blocked model-independence tests.
- **Modified**:
  - `backend/app/core/config.py`, `middleware.py`, `providers/embedding.py`: Decoupled optional embedding endpoint settings (`EMBEDDING_BASE_URL`, `EMBEDDING_API_KEY`, `EMBEDDING_TIMEOUT_SECONDS`).
  - `backend/app/api/v1/system.py`, `schemas/rag.py`, `services/rag_service.py`, `engines/retrieval.py`: Wired RAG pipeline directly to `ExtractiveAnswerEngine` returning `answer_mode: "extractive"`, `answer_engine: "extractive_engine"`, `evidence`, `subquestion_coverage`, and `retrieval` metadata.
  - `dashboard/src/types.ts`, `AssistantPage.tsx`, `SettingsPage.tsx`, `obsidian-plugin/src/apiClient.ts`.
  - `scripts/smoke_test.py`, `scripts/run_benchmark.py`, `docs/benchmark_results.json`, `README.md`, `docs/ARCHITECTURE.md`, `docs/USER_GUIDE.md`, `docs/API_DESIGN.md`, `docs/KNOWN_LIMITATIONS.md`, `docs/TASK_TRACKER.md`.

---

## Phase 10–12 Final Release Audit Fixes
- **Status**: COMPLETED
- **Verification**: `45 passed in 37.81s` (`pytest`), `All checks passed!` (`ruff backend scripts/run_benchmark.py`), `docker compose config --quiet` (exit `0`).
- **Fixed**:
  - `docker/nginx.conf`: Raised `client_max_body_size` from default `1m` to `25m` (preventing `413` on valid PDF/DOCX uploads up to 20 MB), added `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy` headers, and set `proxy_read_timeout 120s`.
  - `docker-compose.yml`: Switched dashboard `depends_on` to `backend: condition: service_healthy` and added `extra_hosts: ["host.docker.internal:host-gateway"]` for Linux Ollama reachability.
  - `backend/app/services/admin_service.py`: Rejected symlink backup files and validated SQLite magic header bytes (`SQLite format 3\x00`) before restoring; added `project_id`, `summary`, and `superseded_by_id` to exported memory JSON.
  - `backend/app/api/v1/admin.py`: Recorded `admin.backup_created` and `admin.backup_restored` audit events.
  - `backend/tests/test_phase10_security.py`: Added regression tests for invalid SQLite header rejection and expanded memory export fields.

---

## Phase 12 — Final Release & Deployment (`v0.1.0`)
- **Status**: COMPLETED
- **Verification**:
  - `ruff check backend scripts/run_benchmark.py`: `All checks passed!`
  - Alembic round-trip (`upgrade head → downgrade base → upgrade head`): exit `0`
  - `docker compose config --quiet`: exit `0`
  - Obsidian Plugin: `tsc --noEmit` (0 errors), `vitest` (`8 passed`), `esbuild` build succeeded
  - Web Dashboard: `tsc --noEmit` (0 errors), `vite build` (`193.00 kB` / gzip `57.47 kB`)
  - Backend `pytest`: `44 passed` + `test_production_rejects_default_secret_key` re-verified clean (`7/7 passed in test_phase1_audit.py` without inline `SECRET_KEY` env override)
- **Added**:
  - `Dockerfile.backend`, `Dockerfile.dashboard`, `docker/nginx.conf`, `docker-compose.yml`, `.dockerignore`
  - `.github/workflows/ci.yml`: Automated CI for backend, Obsidian plugin, and web dashboard
  - `scripts/setup.ps1`, `scripts/setup.sh`: Fresh install scripts for Windows and Linux/macOS
  - `demo-vault/`: 5 sample Obsidian notes demonstrating frontmatter, wikilinks, workflows, contradictions, and knowledge gaps
  - `docs/USER_GUIDE.md`, `docs/DEMO_SCRIPT.md`, and comprehensive root `README.md`
- **Modified**:
  - `docs/TASK_TRACKER.md`, `docs/DEVELOPMENT_ROADMAP.md`: Marked Phase 12 `COMPLETED`.

---

## Phase 11 — Testing, Benchmarking & Research Validation
- **Status**: COMPLETED
- **Verification**: `45 passed in 33.78s` (`pytest`), `All checks passed!` (`ruff backend scripts/run_benchmark.py`).
- **Measured Benchmark Highlights** (`scripts/run_benchmark.py`, 15-note synthetic vault, 10 labeled queries, `local_hash v1.0 384d`):
  - Baseline `vector`: Recall@5 `1.0000`, MRR `0.9333`, Avg Latency `4.72 ms`.
  - Keyword `BM25`: Recall@5 `1.0000`, MRR `0.9500`, Avg Latency `4.18 ms`.
  - NEXUS `hybrid` (RRF k=60 + reranker): Recall@5 `1.0000`, MRR `0.9500` (`+0.0167` vs baseline), Avg Latency `5.80 ms`.
  - Citation Correctness: `50/50 (100.0%)`.
  - Indexing + Memory + Graph Throughput: `27.62 notes/sec`.
  - Adaptive Memory Boost (fresh reinforced vs stale unreinforced): `+0.2883` (`0.7233` vs `0.4350`).
- **Added**:
  - `scripts/run_benchmark.py`: Reproducible benchmark runner.
  - `docs/benchmark_results.json`, `docs/BENCHMARK_REPORT.md`: Raw measured results, methodology, and honest limitations.
  - `docs/TESTING_GUIDE.md`: Full testing & verification guide across backend, plugin, dashboard, migrations, and benchmark.
  - `backend/tests/test_phase11_e2e.py`: Full end-to-end user journey test + valid PDF parsing test (closing Phase 3 positive PDF gap).
- **Modified**:
  - `docs/TASK_TRACKER.md`, `docs/DEVELOPMENT_ROADMAP.md`: Marked Phase 11 `COMPLETED`.

---

## Phase 10 — Security, Privacy & Reliability
- **Status**: COMPLETED
- **Verification**: `43 passed in 31.07s` (`pytest`), `All checks passed!` (`ruff`).
- **Added**:
  - `backend/app/core/middleware.py`: `SecurityHeadersMiddleware` (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy`, `Cache-Control: no-store` on `/api/*`), sliding-window `RateLimitMiddleware` (`429` + `Retry-After`, health/docs exempt), and `redact_sensitive_value()`.
  - `backend/app/services/admin_service.py`, `backend/app/api/v1/admin.py`: User-scoped `GET /api/v1/admin/audit-logs`, full vault JSON `POST /export/{vault_id}`, SQLite online `backup()` / list / path-validated `restore` APIs, and full `DELETE /account` wiping SQL data and vector stores.
  - `backend/tests/test_phase10_security.py`: 4 tests covering log secret/bearer redaction, SQLite backup/restore round-trip & traversal blocking, security headers & `429` rate limiting, export/audit isolation, and full account deletion.
- **Modified**:
  - `backend/app/core/logging.py`: Wired automatic secret & bearer-token redaction into `StructuredJsonFormatter`.
  - `backend/app/main.py`: Registered `SecurityHeadersMiddleware` and `RateLimitMiddleware`.
  - `backend/app/api/v1/router.py`: Mounted `admin` router.
  - `backend/tests/conftest.py`: Reset rate limiter state between tests.
  - `docs/TASK_TRACKER.md`, `docs/DEVELOPMENT_ROADMAP.md`: Marked Phase 10 `COMPLETED`.

---

## Phase 8 & Phase 9 Audit Fixes
- **Status**: COMPLETED
- **Verification**:
  - Dashboard: `tsc --noEmit` (0 errors), `vite build` (`193.00 kB` / gzip `57.47 kB`).
  - Obsidian Plugin: `tsc --noEmit` (0 errors), `vitest` (`8 passed`), `esbuild` production build succeeded.
  - Backend: `39 passed in 28.89s` (`pytest`), `All checks passed!` (`ruff`).
- **Fixed**:
  - `backend/app/agents/registry.py`: Enforced target-vault scoping on `input_json["note_id"]` in `run_memory_agent()`.
  - `backend/app/services/agent_service.py`: Wrapped `_execute_approved_action()` in a `db.begin_nested()` savepoint and only mark `approval_status="approved"` after execution succeeds.
  - `dashboard/src/api.ts` & `dashboard/src/pages/SettingsPage.tsx`: Validated custom backend URL starts with `http://` or `https://` and surfaced inline validation errors.
  - `dashboard/src/pages/AssistantPage.tsx`, `MemoryPage.tsx`, `GraphPage.tsx`: Reset stale selected conversation/memory/node/edge state when switching active vaults.
  - `obsidian-plugin/src/apiClient.ts`: Cached active conversation ID per vault across `askVault()` calls so Obsidian sidebar chat retains multi-turn follow-up context.
  - `backend/tests/test_phase8_agents.py` & `obsidian-plugin/tests/plugin.test.ts`: Added regression tests for cross-vault `note_id`, double-cancel `409`, `verify_relationship` approval execution, and per-vault conversation reuse.

---

## Phase 9 — Web Dashboard & Obsidian Experience
- **Status**: COMPLETED
- **Verification**:
  - Dashboard: `tsc --noEmit` (0 errors), `vite build` (`dist/assets/index-ipaiZpWW.js` 192.66 kB / gzip 57.35 kB).
  - Obsidian Plugin: `tsc --noEmit` (0 errors), `vitest` (`7 passed`), `esbuild` production build succeeded.
  - Backend: `38 passed in 29.04s` (`pytest`), `All checks passed!` (`ruff`).
- **Added**:
  - `backend/app/api/v1/system.py`: Authenticated `GET /api/v1/system/status` exposing safe non-secret runtime metadata (privacy mode, providers, models, vector mode, review period).
  - `dashboard/`: Full React 18 + TypeScript (strict) + Vite + Tailwind CSS v3 web application with dark/light mode, register/login auth, vault selector, and all 8 live API-connected sections:
    - `OverviewPage.tsx`, `AssistantPage.tsx`, `MemoryPage.tsx`, `GraphPage.tsx`, `AgentsPage.tsx`, `HealthPage.tsx`, `ProjectsPage.tsx`, `SettingsPage.tsx`.
    - Shared typed API client (`src/api.ts`), types (`src/types.ts`), reusable UI components (`src/components/ui.tsx`).
- **Modified**:
  - `obsidian-plugin/src/apiClient.ts`, `sidebarView.ts`, `main.ts`: Added inline Ask AI chat with verified citations, Ask About Current Note, Ask About Selected Text, Find Related Notes, Run Maintenance Agent, and inline Approve/Reject controls.
  - `backend/app/api/v1/router.py`: Mounted `system` router.
  - `backend/tests/test_health.py`: Added `test_system_status_requires_auth_and_hides_secrets`.
  - `docs/TASK_TRACKER.md`, `docs/DEVELOPMENT_ROADMAP.md`: Marked Phase 9 `COMPLETED`.

---

## Phase 8 — Agentic AI System
- **Status**: COMPLETED
- **Verification**: `37 passed in 27.42s` (`pytest`), `All checks passed!` (`ruff`).
- **Added**:
  - `backend/app/agents/registry.py`: 6 explicit, controlled agent workflows using real backend services (zero unrestricted delete/overwrite permissions): `research`, `memory`, `knowledge_graph`, `learning`, `project_intelligence`, and `maintenance` (with `_safe_filename()` path sanitization on proposed actions).
  - `backend/app/schemas/agents.py`, `backend/app/services/agent_service.py`, `backend/app/api/v1/agents.py`: Persisted `AgentRun` & `AgentAction` lifecycle, timeouts (`asyncio.wait_for`), bounded retries, cancellation, human approval queue (`POST /agents/approvals/{id}` executing approved safe actions), double-decision `409` guard, auto-completion of parent run, and `AuditLog` tracking.
  - `backend/tests/test_phase8_agents.py`: End-to-end test covering all 6 agents, failure persistence, approval execution, double-decision rejection, cancellation, and cross-user isolation.
- **Modified**:
  - `backend/app/api/v1/router.py`: Mounted `agents` router.
  - `docs/TASK_TRACKER.md`, `docs/DEVELOPMENT_ROADMAP.md`: Marked Phase 8 `COMPLETED`.

---

## Phase 6 & Phase 7 Audit Fixes
- **Status**: COMPLETED
- **Verification**: `36 passed in 26.72s` (`pytest`), `All checks passed!` (`ruff`).
- **Fixed**:
  - `backend/app/services/graph_service.py`: Excluded relationships whose `source_note_id` points to a soft-deleted note from `_load_vault_graph_rows()` (subgraph, path, disconnected) and `list_relationships()`.
  - `backend/app/services/intelligence_service.py`: Scoped contradiction partner lookup (`mem_b`) to `mem_a.vault_id`; rejected re-resolving non-pending conflict reviews with `409 Conflict`; excluded `superseded` historical memory versions from active temporal evolution counts; switched unfinished-marker detection to word-boundary regex `\b(todo|tbd|fixme)\b|wip:`.
  - `backend/tests/test_phase6_7_audit.py`: Added 2 regression tests covering soft-deleted note exclusion from graph, word-boundary stub detection, superseded evolution filtering, double-resolve `409`, and cross-user isolation across all intelligence endpoints.

---

## Phase 7 — Advanced Knowledge Intelligence
- **Status**: COMPLETED
- **Verification**: `34 passed in 24.21s` (`pytest`), `All checks passed!` (`ruff`).
- **Added**:
  - `backend/app/schemas/intelligence.py`, `backend/app/services/intelligence_service.py`, `backend/app/api/v1/intelligence.py`:
    - Knowledge gap detection (unresolved `[[wikilinks]]`, underexplained multi-mention graph entities, unfinished/TODO stub notes).
    - Contradiction comparison (side-by-side evidence & timestamps, newer-source detection, and full two-sided resolution endpoint closing Phase 5 limitation).
    - Knowledge consolidation proposals for overlapping notes & memories (`requires_approval=True`, preserves originals).
    - Temporal knowledge evolution timeline & outdated item tracking.
    - Cross-project intelligence matching prior project memories & technical decisions against other projects.
    - Proactive, prioritized, user-dismissible recommendations persisted in `AuditLog`.
    - Consolidated `/health-report` endpoint with `0–100` knowledge health score.
  - `backend/tests/test_phase7_intelligence.py`: Full end-to-end test covering all 6 intelligence capabilities + health report.
- **Modified**:
  - `backend/app/api/v1/router.py`: Mounted `intelligence` router.
  - `docs/TASK_TRACKER.md`, `docs/DEVELOPMENT_ROADMAP.md`: Marked Phase 7 `COMPLETED`.

---

## Phase 6 — Knowledge Graph Engine
- **Status**: COMPLETED
- **Verification**: `33 passed in 24.00s` (`pytest`), `All checks passed!` (`ruff`).
- **Added**:
  - `backend/app/engines/graph.py`: Entity normalization & alias deduplication, deterministic evidence-backed extractor across 7 entity types (`concept`, `person`, `technology`, `project`, `organization`, `event`, `topic`) and 9 typed relationships (`RELATED_TO`, `PART_OF`, `USES`, `DEPENDS_ON`, `IMPLEMENTS`, `LEARNED_FROM`, `CONTRADICTS`, `EXTENDS`, `APPLIED_TO`), calibrated `suggested` vs `verified` status, NetworkX `MultiDiGraph` builder, ego-graph traversal, shortest path discovery, and disconnected entity detection.
  - `backend/app/schemas/graph.py`, `backend/app/services/graph_service.py`, `backend/app/api/v1/graph.py`: Incremental extraction (single-note & vault-wide), relationship status curation, subgraph, shortest path, related-note discovery with shared entity evidence, disconnected entities, and full audit logging.
  - `backend/tests/test_phase6_graph.py`: 2 unit/integration tests covering normalization, typed evidence edges, dedup, incremental extraction, related notes, subgraph/path traversal, rejecting edges, and cross-user isolation.
- **Modified**:
  - `backend/app/api/v1/router.py`: Mounted `graph` router.
  - `docs/TASK_TRACKER.md`, `docs/DEVELOPMENT_ROADMAP.md`: Marked Phase 6 `COMPLETED`.

---

## Phase 4 & Phase 5 Audit Fixes
- **Status**: COMPLETED
- **Verification**: `31 passed in 22.88s` (`pytest`), `All checks passed!` (`ruff`).
- **Fixed**:
  - `backend/app/services/rag_service.py`: Added `Vault.owner_id` join in `get_user_conversation_or_404()`; preserved `context_note_id` scope when explicit `filters.tags` are passed; ensured contiguous `[S1]`, `[S2]` citation labels after filtering inactive notes; guarded against returning `sufficient_evidence=True` if `_verify_citations()` returns empty.
  - `backend/app/services/memory_service.py`: Re-run `_flag_conflicts_for_memory()` on newly created versioned memories (`PATCH /memories/{id}`); auto-resolve stale pending `expiration` reviews on superseded versions.
  - `backend/app/api/v1/memories.py`: Added bounds validation (`min_score` in `[0.0, 1.0]`, `query` max length `1000`).
  - `backend/tests/test_phase4_5_audit.py`: Added 2 regression tests covering context-note scoping, contiguous citation labeling, cross-vault FK rejection, version conflict re-check, stale expiration closing, `min_score` bounds, and cross-user isolation.

---

## Phase 5 — Adaptive Memory Intelligence Engine
- **Status**: COMPLETED
- **Verification**: `29 passed in 19.37s` (`pytest`), `All checks passed!` (`ruff`).
- **Fixed during Phase 5 testing**:
  - `backend/app/services/memory_service.py`: Fixed async `MissingGreenlet` in `get_memory_detail()` by explicitly constructing `MemoryDetailResponse` from `MemoryResponse.model_validate(mem).model_dump()`; ensured pinned memories in `conflicted` status remain protected/counted in `run_decay_and_review_sweep()` without altering conflict status.
- **Added**:
  - `backend/app/engines/memory.py`: 4 memory categories (`semantic`, `episodic`, `procedural`, `project`), configurable `MemoryScoreWeights`, exponential recency decay with pinned protection, saturating log access-frequency score, interpretable `score_breakdown`, deterministic structured memory extractor, polarity & numeric conflict detector, and overlapping-memory consolidation pair finder.
  - `backend/app/schemas/memory.py`: Pydantic request/response schemas for memories, provenance sources, reviews, extractions, sweeps, and resolution actions.
  - `backend/app/services/memory_service.py`: CRUD, note extraction with duplicate suppression, provenance links (`MemorySource`), conflict flagging (`MemoryReview`), reinforcement, non-destructive versioning (`superseded` + `superseded_by_id` + copied provenance), non-destructive decay/review sweep, review resolution (`keep_active`/`archive`), history traversal, and full `AuditLog` tracking.
  - `backend/app/api/v1/memories.py`: REST endpoints under `/api/v1/memories` (`GET/POST`, `/extract/{note_id}`, `/sweep/{vault_id}`, `/reviews/pending`, `/reviews/{id}/resolve`, `/{id}`, `/{id}/history`, `PATCH /{id}`, `/{id}/reinforce`).
  - `backend/tests/test_phase5_memory.py`: Unit and integration tests covering scoring/decay, conflict detection, 4-category extraction, provenance, reinforcement, versioning history, sweep pinned protection, and review resolution.
- **Modified**:
  - `backend/app/api/v1/router.py`: Mounted `memories` router.
  - `docs/TASK_TRACKER.md`, `docs/DEVELOPMENT_ROADMAP.md`: Marked Phase 5 `COMPLETED`.
  - `CHANGELOG.md`: Created cumulative phase change log.

---

## Phase 4 — Hybrid RAG Intelligence
- **Status**: COMPLETED
- **Commit**: `7703ad3`
- **Verification**: `25 passed in 17.68s` (`pytest`), `All checks passed!` (`ruff`).
- **Added**:
  - `backend/app/providers/llm.py`: `OllamaLLMProvider`, `OpenAICompatibleLLMProvider`, `GeminiLLMProvider` (with `local_only` privacy gating), and deterministic `ExtractiveLocalLLMProvider` fallback citing `[S#]` inline.
  - `backend/app/engines/retrieval.py`: Query rewriting/expansion (stopwords, exact phrases, morphological variants, follow-up history), vector + `BM25Okapi` keyword search, Reciprocal Rank Fusion (`RRF k=60`), interpretable linear reranker, and adjacent-chunk context expansion.
  - `backend/app/schemas/rag.py`, `backend/app/services/rag_service.py`, `backend/app/api/v1/rag.py`: `POST /api/v1/search`, conversation CRUD, `POST /api/v1/chat/conversations/{id}/ask` with DB-verified citations, explicit `sufficient_evidence` flag, separated facts vs suggestions, and persisted message history.
  - `backend/tests/test_phase4_rag.py`: 4 tests covering privacy gates, extractive citations, hybrid/vector/keyword modes, case-insensitive tag filtering, deleted-note exclusion, citations, follow-up context, insufficient-evidence refusal, and cross-user isolation.
- **Fixed**:
  - `backend/app/engines/vector_store.py`: Made tag metadata filtering case-insensitive to match SQL/BM25 filtering.
- **Modified**:
  - `backend/app/api/v1/router.py`: Mounted `rag` router.

---

## Phase 3 Audit Fixes
- **Status**: COMPLETED
- **Commit**: `c18d7e9`
- **Verification**: `21 passed in 10.88s` (`pytest`), `All checks passed!` (`ruff`), plugin `typecheck` (0 errors) & `vitest` (`7/7`).
- **Fixed**:
  - `backend/app/api/v1/ingestion.py`: Bounded upload read to `MAX_UPLOAD_BYTES + 1` to prevent unbounded RAM usage before size validation.
  - `backend/app/engines/vector_store.py`: Added `delete_vault()` and `update_note_payload()` to `VectorStore` / `LocalVectorStore`.
  - `backend/app/services/workspace_service.py`: Wipe vault vectors on `delete_vault()`; invalidate `last_indexed_at` and delete stale vectors on note content update.
  - `backend/app/services/sync_service.py`: Invalidate `last_indexed_at` & stale vectors on `modify`; update vector payload `relative_path` & `title` on `rename`.
  - `backend/app/services/ingestion_service.py`: Verify vault ownership and path safety before parsing untrusted upload bytes; reject empty extracted text with `400`.
  - `backend/tests/test_phase3_ingestion.py`: Added regression test `test_phase3_audit_regressions_stale_index_rename_and_vault_delete`.

---

## Phase 3 — Intelligent Knowledge Ingestion
- **Status**: COMPLETED
- **Commit**: `c8889aa`
- **Verification**: `20 passed in 11.12s` (`pytest`), `All checks passed!` (`ruff`). Pushed repository to GitHub `origin/main`.
- **Added**:
  - `backend/app/providers/base.py`: `EmbeddingProvider` and `LLMProvider` Protocols.
  - `backend/app/providers/embedding.py`: `LocalHashEmbeddingProvider`, `OllamaEmbeddingProvider`, `OpenAICompatibleEmbeddingProvider` (privacy-gated), and optional `SentenceTransformersEmbeddingProvider`.
  - `backend/app/engines/vector_store.py`: Persistent cosine-similarity `LocalVectorStore` (atomic JSON persistence + in-memory test mode).
  - `backend/app/engines/extractors.py`: Extractors for `.md`, `.markdown`, `.txt`, `.pdf`, `.docx`, `.csv`, 19 code extensions, normalization, and error handling.
  - `backend/app/engines/chunking.py`: Heading-aware and token-aware chunker with overlap and SHA-256 chunk hashes.
  - `backend/app/schemas/ingestion.py`, `backend/app/services/ingestion_service.py`, `backend/app/api/v1/ingestion.py`: Text/file ingest, chunk inspection, single-note and vault-wide incremental reindexing, chunk embedding deduplication/reuse, and exponential retry with error recovery.
  - `backend/tests/test_phase3_ingestion.py`: 5 test cases covering chunking, extraction, similarity/privacy gate, dedup/incremental/delete, and retry recovery.
- **Modified**:
  - `backend/app/services/workspace_service.py`, `backend/app/services/sync_service.py`: Remove vectors on soft-delete.
  - `backend/tests/conftest.py`: Added autouse isolated in-memory vector store fixture.

---

## Phase 2 — Obsidian Integration
- **Status**: COMPLETED
- **Commit**: `1fedd1b`
- **Verification**: `15 passed in 7.28s` (`pytest`), `All checks passed!` (`ruff`), plugin `tsc --noEmit` (0 errors), `vitest` (`7/7`), `esbuild` produced `obsidian-plugin/main.js` (`23,955` bytes).
- **Added**:
  - Backend sync API (`backend/app/schemas/sync.py`, `backend/app/services/sync_service.py`, `backend/app/api/v1/sync.py`): `POST /sync/event`, `POST /sync/batch`, `GET /sync/status`, `GET /suggestions`, YAML frontmatter/tag/wikilink parser, `event_id` deduplication, savepoint batch isolation, rename preserving `note_id` & version history, soft-delete.
  - Native Obsidian TypeScript plugin (`obsidian-plugin/`): `manifest.json`, `package.json`, `tsconfig.json`, `esbuild.config.mjs`, `styles.css`, `src/types.ts`, `src/markdown.ts`, `src/syncQueue.ts` (causal-order-preserving offline retry queue), `src/apiClient.ts`, `src/settings.ts`, `src/sidebarView.ts`, `src/main.ts`, `tests/plugin.test.ts`.
  - `backend/tests/test_phase2_sync.py`: 3 backend sync & suggestions tests.

---

## Phase 1 Audit Fixes
- **Status**: COMPLETED
- **Commit**: `6d41986`
- **Verification**: `12 passed in 5.68s` (`pytest`), `All checks passed!` (`ruff`), Alembic round-trip on clean temp DB (`upgrade head` → `downgrade base` → `upgrade head`).
- **Fixed**:
  - Cross-tenant and cross-vault FK injection prevention on task `project_id` and `source_note_id` (both create & update).
  - Refactored `projects.py` and `tasks.py` to thin routers delegating all ORM logic to `workspace_service.py`.
  - Hardened `validate_relative_path()` (blocks `\x00`, Windows drive letters, empty paths, `..`).
  - Blocked startup in `APP_ENV=production` with default dev `SECRET_KEY`.
  - Added strict `Literal` enum validation, null guards on updates, UTF-8 72-byte bcrypt password validation, clean `409` `IntegrityError` handler, `503` readiness error handling, expanded audit logging, and `GET /api/v1/notes/{note_id}/versions`.
  - Added `backend/tests/test_phase1_audit.py` (7 regression tests).

---

## Phase 1 — Backend Foundation
- **Status**: COMPLETED
- **Commit**: `0c0760f`
- **Verification**: `5 passed in 2.28s` (`pytest`), `All checks passed!` (`ruff`), Alembic initial migration round-trip passed.
- **Added**:
  - Async SQLAlchemy engine & session (`backend/app/db/base.py`, `backend/app/db/session.py`) with SQLite `PRAGMA foreign_keys=ON` and WAL mode.
  - 17 ORM models (`users`, `vaults`, `notes`, `note_versions`, `chunks`, `memories`, `memory_sources`, `entities`, `relationships`, `projects`, `conversations`, `messages`, `agent_runs`, `agent_actions`, `tasks`, `memory_reviews`, `audit_logs`).
  - Alembic setup (`alembic.ini`, `backend/alembic/env.py`, `script.py.mako`, `9d1e1ddcdf23_initial_schema_17_core_tables.py`).
  - JWT auth (`bcrypt` + `python-jose`), `get_current_user`, audit logging (`backend/app/core/security.py`, `backend/app/api/deps.py`, `backend/app/services/auth_service.py`).
  - CRUD APIs (`/api/v1/auth`, `/vaults`, `/notes`, `/projects`, `/tasks`) and `/health/ready` DB ping.
  - Tests (`backend/tests/conftest.py`, `backend/tests/test_phase1_api.py`).

---

## Phase 0 — Project Discovery & Engineering Foundation
- **Status**: COMPLETED
- **Commit**: `7acb195`
- **Verification**: `uv venv --python 3.12` + editable install (57 packages), `2 passed in 2.25s` (`pytest`), `All checks passed!` (`ruff`).
- **Added**:
  - Isolated Git repo inside `NEXUS-AI/` and multi-component folder layout.
  - `.gitignore`, `.env.example`, `pyproject.toml`.
  - 8 planning/architecture docs: `PROJECT_OVERVIEW.md`, `ARCHITECTURE.md`, `DEVELOPMENT_ROADMAP.md`, `REQUIREMENTS.md`, `DATABASE_DESIGN.md`, `API_DESIGN.md`, `TECHNICAL_DECISIONS.md`, `TASK_TRACKER.md`.
  - FastAPI foundation (`backend/app/core/config.py`, `logging.py`, `exceptions.py`, `backend/app/main.py`, `backend/tests/test_health.py`).
