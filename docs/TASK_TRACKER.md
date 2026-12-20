# NEXUS AI — Task Tracker

Statuses: `NOT_STARTED` | `IN_PROGRESS` | `BLOCKED` | `TESTING` | `COMPLETED`

| ID | Phase | Description | Dependencies | Status | Verification Criteria |
|---|---|---|---|---|---|
| P0-01 | 0 | Inspect repository and development environment | None | COMPLETED | OS, Python, Node, Git, Docker recorded |
| P0-02 | 0 | Initialize isolated Git repo and directory tree | P0-01 | COMPLETED | `git status` clean inside `NEXUS-AI/` |
| P0-03 | 0 | Create 8 Phase 0 architecture & planning docs | P0-02 | COMPLETED | All 8 markdown files exist in `docs/` |
| P0-04 | 0 | Scaffold backend config, logging, FastAPI health API | P0-02 | COMPLETED | `/health` and `/health/ready` return 200 |
| P0-05 | 0 | Install backend deps and run initial pytest | P0-04 | COMPLETED | `pytest` passes with 0 failures |
| P1-01 | 1 | Implement SQLAlchemy ORM (17 entities) + Alembic | P0-05 | NOT_STARTED | Migrations upgrade/downgrade cleanly |
| P1-02 | 1 | Implement JWT auth, password hashing, RBAC helpers | P1-01 | NOT_STARTED | Auth tests pass, unauth rejected 401 |
| P1-03 | 1 | Implement Vault/Note/Project/Task CRUD APIs | P1-02 | NOT_STARTED | CRUD integration tests pass |
| P2-01 | 2 | Build native Obsidian plugin (TypeScript) | P1-03 | NOT_STARTED | `npm run build` produces `main.js` |
| P2-02 | 2 | Implement incremental sync & vault listeners | P2-01 | NOT_STARTED | Create/modify/rename/delete sync tests |
| P3-01 | 3 | Implement multi-format ingestion pipeline | P1-03 | NOT_STARTED | MD/TXT/PDF/DOCX/CSV/code extract & chunk |
| P3-02 | 3 | Implement embedding providers & Qdrant store | P3-01 | NOT_STARTED | Dedup, hashing, reindex & retry tested |
| P4-01 | 4 | Implement hybrid retrieval (vector + BM25 + RRF) | P3-02 | NOT_STARTED | Hybrid search & metadata filters pass |
| P4-02 | 4 | Implement RAG Q&A with verified citations | P4-01 | NOT_STARTED | Citations resolve to existing notes |
| P5-01 | 5 | Implement Adaptive Memory Engine (4 categories) | P3-01 | NOT_STARTED | Extract, score, reinforce, decay, review |
| P5-02 | 5 | Implement memory conflict detection & versioning | P5-01 | NOT_STARTED | Conflicts flagged, history preserved |
| P6-01 | 6 | Implement Knowledge Graph Engine (NetworkX) | P3-01 | NOT_STARTED | Entities, dedup, typed edges w/ evidence |
| P7-01 | 7 | Implement Advanced Intelligence features | P5-02, P6-01 | NOT_STARTED | Gaps, contradictions, consolidation, reuse |
| P8-01 | 8 | Implement 6 controlled agents + approval queue | P4-02, P5-02, P6-01 | NOT_STARTED | Real runs persisted, approvals enforced |
| P9-01 | 9 | Build React + Vite + Tailwind web dashboard | P8-01 | NOT_STARTED | All 8 pages build & hit real APIs |
| P9-02 | 9 | Complete Obsidian sidebar, chat & approval UX | P8-01 | NOT_STARTED | Plugin compiles and connects to backend |
| P10-01 | 10 | Security hardening, rate limit, backup & export | P9-01 | NOT_STARTED | Security, path-traversal, backup tests pass |
| P11-01 | 11 | Full test suite & reproducible benchmark report | P10-01 | NOT_STARTED | Benchmark compares baseline vs NEXUS |
| P12-01 | 12 | Docker Compose, scripts, README, final release | P11-01 | NOT_STARTED | Fresh install & build verified |
