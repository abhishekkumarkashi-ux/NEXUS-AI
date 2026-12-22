# NEXUS AI — Task Tracker

Statuses: `NOT_STARTED` | `IN_PROGRESS` | `BLOCKED` | `TESTING` | `COMPLETED`

| ID | Phase | Description | Dependencies | Status | Verification Criteria |
|---|---|---|---|---|---|
| P0-01 | 0 | Inspect repository and development environment | None | COMPLETED | OS, Python, Node, Git, Docker recorded |
| P0-02 | 0 | Initialize isolated Git repo and directory tree | P0-01 | COMPLETED | `git status` clean inside `NEXUS-AI/` |
| P0-03 | 0 | Create 8 Phase 0 architecture & planning docs | P0-02 | COMPLETED | All 8 markdown files exist in `docs/` |
| P0-04 | 0 | Scaffold backend config, logging, FastAPI health API | P0-02 | COMPLETED | `/health` and `/health/ready` return 200 |
| P0-05 | 0 | Install backend deps and run initial pytest | P0-04 | COMPLETED | `pytest` passes with 0 failures |
| P1-01 | 1 | Implement SQLAlchemy ORM (17 entities) + Alembic | P0-05 | COMPLETED | Migrations upgrade/downgrade cleanly |
| P1-02 | 1 | Implement JWT auth, password hashing, RBAC helpers | P1-01 | COMPLETED | Auth tests pass, unauth rejected 401 |
| P1-03 | 1 | Implement Vault/Note/Project/Task CRUD APIs | P1-02 | COMPLETED | CRUD integration tests pass |
| P2-01 | 2 | Build native Obsidian plugin (TypeScript) | P1-03 | COMPLETED | `npm run build` produces `main.js` |
| P2-02 | 2 | Implement incremental sync & vault listeners | P2-01 | COMPLETED | Create/modify/rename/delete sync tests |
| P3-01 | 3 | Implement multi-format ingestion pipeline | P1-03 | COMPLETED | MD/TXT/PDF/DOCX/CSV/code extract & chunk |
| P3-02 | 3 | Implement embedding providers & Qdrant store | P3-01 | COMPLETED | Dedup, hashing, reindex & retry tested |
| P4-01 | 4 | Implement hybrid retrieval (vector + BM25 + RRF) | P3-02 | COMPLETED | Hybrid search & metadata filters pass |
| P4-02 | 4 | Implement RAG Q&A with verified citations | P4-01 | COMPLETED | Citations resolve to existing notes |
| P5-01 | 5 | Implement Adaptive Memory Engine (4 categories) | P3-01 | COMPLETED | Extract, score, reinforce, decay, review |
| P5-02 | 5 | Implement memory conflict detection & versioning | P5-01 | COMPLETED | Conflicts flagged, history preserved |
| P6-01 | 6 | Implement Knowledge Graph Engine (NetworkX) | P3-01 | COMPLETED | Entities, dedup, typed edges w/ evidence |
| P7-01 | 7 | Implement Advanced Intelligence features | P5-02, P6-01 | COMPLETED | Gaps, contradictions, consolidation, reuse |
| P8-01 | 8 | Implement 6 controlled agents + approval queue | P4-02, P5-02, P6-01 | COMPLETED | Real runs persisted, approvals enforced |
| P9-01 | 9 | Build React + Vite + Tailwind web dashboard | P8-01 | COMPLETED | All 8 pages build & hit real APIs |
| P9-02 | 9 | Complete Obsidian sidebar, chat & approval UX | P8-01 | COMPLETED | Plugin compiles and connects to backend |
| P10-01 | 10 | Security hardening, rate limit, backup & export | P9-01 | COMPLETED | Security, path-traversal, backup tests pass |
| P11-01 | 11 | Full test suite & reproducible benchmark report | P10-01 | COMPLETED | Benchmark compares baseline vs NEXUS |
| P12-01 | 12 | Docker Compose, scripts, README, final release | P11-01 | COMPLETED | Fresh install & build verified |
| AUD-01 | Audit | Project discovery, reproduce Issues A–D, write audit doc | P12-01 | COMPLETED | `docs/COMPLETE_PROJECT_AUDIT.md` |
| AUD-02 | Audit | Harden `/readyz` + `/health/ready` schema check & symlink check | AUD-01 | COMPLETED | 503 on blank DB; 200 on initialized DB |
| AUD-03 | Audit | Restore safe `.env.example` placeholder (no leaked secret) | AUD-01 | COMPLETED | Diff checked without exposing secret |
| AUD-04 | Audit | Parameterize Docker ports & add nginx `/readyz` proxy | AUD-01 | COMPLETED | `docker compose config --quiet` exit 0 |
| AUD-05 | Audit | Repair dashboard Vite proxy, 422/401 handling, UI errors, pairing UI | AUD-01 | COMPLETED | `tsc` + `vite build` + live proxy 401 verified |
| AUD-06 | Audit | Harden Obsidian plugin identity check, rename & batch result guards | AUD-01 | COMPLETED | `tsc` + 9/9 Vitest + `esbuild` OK |
| AUD-07 | Audit | Inventory & test all 83 FastAPI routes (`test_api_audit.py`) | AUD-02 | COMPLETED | `docs/API_ENDPOINT_AUDIT.md` |
| AUD-08 | Audit | Live API smoke test (`scripts/smoke_test.py`) on port `8001` | AUD-02 | COMPLETED | 21 PASS, 0 FAIL, 1 BLOCKED |
| AUD-09 | Audit | Live Obsidian Desktop GUI pairing & sync check | AUD-06 | UNVERIFIED | Requires user-chosen vault in Obsidian GUI |
| AUD-10 | Audit | Live external LLM (Ollama/Gemini/OpenAI) & remote Qdrant tests | AUD-08 | BLOCKED | Not installed / no credentials provided |
| BUG-01 | Bugfix | Fix `sync_service.py` stamping `last_indexed_at` without chunking/embedding | AUD-07 | COMPLETED | `test_rag_repetition_regression.py` + live vault backfill |
| BUG-02 | Bugfix | Fix conversation topic bleed & bogus plurals in `retrieval.py` | BUG-01 | COMPLETED | Standalone short queries stay isolated |
| BUG-03 | Bugfix | Add structured RAG debug logs, `indexed_notes`, & LLM error fallback badge | BUG-01 | COMPLETED | `ruff`, full `pytest`, dashboard & plugin builds pass |
| EXT-01 | Migration | Audit & remove all generative LLM providers/configs/protocols | BUG-03 | COMPLETED | `llm.py` deleted; 0 runtime LLM refs remain |
| EXT-02 | Migration | Build standalone `ExtractiveAnswerEngine` & refactor RAG pipeline/schemas | EXT-01 | COMPLETED | Deterministic, code-preserving, comparison & multi-part |
| EXT-03 | Migration | Update dashboard, plugin, Docker Compose, scripts, and docs | EXT-02 | COMPLETED | Builds & `docker compose config --quiet` exit `0` |
| EXT-04 | Migration | Add extractive & zero-outbound-HTTP model-independence tests | EXT-02 | COMPLETED | `58 passed, 1 skipped` (`pytest`), `9/9` plugin Vitest |
| CA-01 | Chat Archive | Architecture compatibility audit & Alembic queue table migration | EXT-04 | COMPLETED | `alembic` round-trip exit `0` (`a1b2c3d4e5f6`) |
| CA-02 | Chat Archive | Backend `chat_archive` package (capture/pending/ack/status/retry/delete/import) | CA-01 | COMPLETED | `61 passed, 1 skipped` (`pytest`), payload cleared on ack |
| CA-03 | Chat Archive | MV3 browser extension + 4 adapters (ChatGPT/Gemini/Claude/Copilot) | CA-02 | COMPLETED | `tsc`, `7/7` Vitest (DOM fixtures), `esbuild` OK |
| CA-04 | Chat Archive | Extend Obsidian plugin Markdown writer, collision guard & Index | CA-02 | COMPLETED | `tsc`, `13/13` Vitest, `esbuild` OK |
| CA-05 | Chat Archive | Dashboard `Chat Archive` page, RAG content search & import UI | CA-02 | COMPLETED | `tsc`, `vite build` (`208.71 kB`) OK |
| CA-06 | Chat Archive | Live authenticated browser validation against chatbot sites | CA-03 | UNVERIFIED | Pending user's live browser session |
