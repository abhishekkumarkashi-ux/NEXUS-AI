# NEXUS AI — Testing Guide

## Backend Tests & Linting (Python / Pytest / Ruff)
```powershell
# Run full backend unit, integration, security, audit, and E2E suite
.venv\Scripts\pytest.exe -v

# Run linter
.venv\Scripts\ruff.exe check backend
```

## Obsidian Plugin (TypeScript / Vitest / esbuild)
```powershell
Set-Location obsidian-plugin
npm run typecheck
npm test
npm run build
```

## Web Dashboard (React / TypeScript / Vite / Tailwind)
```powershell
Set-Location dashboard
npm run typecheck
npm run build
```

## Reproducible Benchmark
```powershell
.venv\Scripts\python.exe scripts\run_benchmark.py
```

## Alembic Migration Round-Trip (Safe Temp DB)
```powershell
$tmpDb = "data/_test_mig.db"
.venv\Scripts\alembic.exe -x "sqlalchemy.url=sqlite:///$tmpDb" upgrade head
.venv\Scripts\alembic.exe -x "sqlalchemy.url=sqlite:///$tmpDb" downgrade base
.venv\Scripts\alembic.exe -x "sqlalchemy.url=sqlite:///$tmpDb" upgrade head
Remove-Item $tmpDb
```

## Test Categories Covered
- `test_health.py`: Liveness, DB readiness, auth-protected non-secret `/system/status`
- `test_phase1_api.py` & `test_phase1_audit.py`: 17-table schema, JWT/bcrypt security, ownership & cross-vault FK isolation, path traversal, versioning, cascades, FK enforcement, `503` DB error handling
- `test_phase2_sync.py`: Incremental create/modify/rename/delete sync, frontmatter/wikilink/tag preservation, idempotency, batch savepoints, suggestions API
- `test_phase3_ingestion.py`: Multi-format extraction (MD/TXT/CSV/DOCX/PDF/code), heading-aware chunking, embedding similarity & privacy gate, dedup/reuse, retries & recovery, stale-vector invalidation, vault delete cleanup
- `test_phase4_rag.py` & `test_phase4_5_audit.py`: Hybrid/vector/keyword retrieval, tag filters, deleted exclusion, verified contiguous citations, follow-up query rewriting, insufficient-evidence refusal
- `test_phase5_memory.py` & `test_phase4_5_audit.py`: 4 categories, interpretable scoring & decay, reinforcement, versioning, conflict flagging (including edits), sweep pinned protection, review resolution
- `test_phase6_graph.py` & `test_phase6_7_audit.py`: Normalization/aliases, typed edges w/ evidence, NetworkX traversal, related notes, edge rejection, soft-deleted note filtering
- `test_phase7_intelligence.py` & `test_phase6_7_audit.py`: Gaps, contradictions, consolidations, temporal evolution, cross-project reuse, dismissible recommendations, health score, double-resolve `409`
- `test_phase8_agents.py`: All 6 agents, failure persistence, timeout/retry controller, cancellation, human approvals executing real safe actions, cross-vault note rejection
- `test_phase10_security.py`: Security headers, sliding-window `429` rate limit, secret/token log redaction, vault export, SQLite online backup/restore & traversal blocking, full account deletion
- `test_phase11_e2e.py`: Full end-to-end vertical user journey + valid PDF parsing
