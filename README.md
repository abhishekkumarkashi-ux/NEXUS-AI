# NEXUS AI — Adaptive Personal Knowledge Operating System

**NEXUS AI** is a local-first, **model-independent** Adaptive Personal Knowledge Operating System that integrates with **Obsidian**, builds persistent typed memories, constructs an evidence-backed **Knowledge Graph**, performs **Hybrid RAG** with **deterministic extractive answering** and verified citations, and runs controlled rule-based **Agent Workflows** with human-in-the-loop approval.

No generative LLM, Ollama daemon, cloud API key, or external generation service is required to install, start, or operate NEXUS AI.

> **Status**: v0.1.0 — All 12 development phases (0–12) implemented, tested, audited, and benchmarked.

---

## Unified chat

1. Run `alembic upgrade head` from the repository root and restart the backend. Use one account and vault across the dashboard, Obsidian and extension.
2. Run `npm ci` and `npm run build` inside `browser-extension`. In Chromium extension settings enable Developer mode, load the unpacked `browser-extension` directory and reload open provider tabs. Reload the extension after rebuilding.
3. In the popup save the actual local backend URL (normally `http://127.0.0.1:8000`), vault ID and your access token from `POST /api/v1/auth/login`. Enter the token without the Bearer prefix. Refresh it when it expires. Use a trusted local browser profile because the extension stores the token and offline queue there.
4. Enable capture only for the sites you want. ChatGPT, Gemini, Microsoft Copilot and Claude are supported. Enable **Also answer captured prompts** to create a NEXUS dashboard thread per captured chat. After a changed, complete capture, NEXUS answers the latest visible user prompt (up to 4,000 characters). Open or reload Assistant to see the thread. Use **Re-capture** to explicitly restore a deleted archive or process a previously saved chat. Use **Retry Queue** after an outage.
5. Ask directly in the popup, dashboard or Obsidian. **Recent summary** shows up to five recent exchanges. With **Use chat history**, matching excerpts are selected from the most recent 50 captured threads and 200 NEXUS messages in this vault. The backend also exposes authenticated `GET /api/v1/chat-archive/summary?vault_id=...&query=...`. API clients opt into recall with `use_history: true` on the conversation ask route. Note-specific and filtered queries stay scoped to notes.

By default replies show cited notes and relevant unverified chat excerpts. To synthesize replies, set `CHAT_OLLAMA_MODEL` in `.env` to a model installed on your local Ollama server at `127.0.0.1:11434` and restart the backend. Generation falls back to excerpts on failure. Only the attached note extracts have verified citations. Provider sites continue to answer independently. NEXUS does not submit your other chats to them.

**Retention and limits.** Each capture replaces the latest normalized snapshot in SQLite. Obsidian acknowledgement clears the delivery payload and keeps history. Previously acknowledged conversations with no remaining payload need recapture or import. Deleting an archive removes that snapshot from recall. Separately saved NEXUS turns, backups and synced Markdown remain. The extension reads rendered messages after streaming settles. Hidden or unloaded turns, fast navigation, provider markup changes and expired tokens can cause missed captures. Opening an old chat on an enabled site can capture it. Review site settings before browsing private conversations.

## Problem Statement
Conventional note-taking apps store disconnected Markdown files, while standard RAG chatbots remain stateless: they forget important decisions over time, cannot distinguish facts from workflows or project blockers, miss contradictions and outdated knowledge, and risk hallucinating references.

## Central Innovation — Adaptive Memory Intelligence Engine
NEXUS AI classifies, scores, tracks, and audits persistent memory across **four categories**:
- **Semantic Memory** — Facts, concepts, definitions, technologies
- **Episodic Memory** — Events, decisions, experiences, learning history
- **Procedural Memory** — Workflows, step-by-step methods, instructions
- **Project Memory** — Objectives, architecture, blockers, lessons learned

Every memory carries:
- **Interpretable weighted scoring** (`importance`, `recency`, `access_frequency`, `relevance`, `confidence`, `source_reliability`)
- **Full provenance** linking back to source notes and excerpts (`MemorySource`)
- **Non-destructive lifecycle**: reinforcement, configurable review periods, pinned protection, expiration warnings, conflict detection, and versioned superseding (never silently deleted)

---

## Key Features
- **Native Obsidian Plugin (`obsidian-plugin/`)**: Incremental create/modify/rename/delete sync, YAML frontmatter & `[[wikilink]]` preservation, persistent causal-order offline queue, sidebar chat with `[S#]` citations, note/selection commands, related-notes search, and inline Approve/Reject controls.
- **React Web Dashboard (`dashboard/`)**: Dark/light mode, auth, vault selector, and 8 live API-connected sections — Overview, AI Assistant, Memory Explorer, Knowledge Graph, Agent Center, Knowledge Health, Projects, Settings.
- **Multi-Format Ingestion**: Markdown, TXT, PDF (`pypdf`), DOCX (`python-docx`), CSV, 19 code extensions, pasted text, heading-aware chunking, SHA-256 deduplication, chunk vector reuse, and retry recovery.
- **Hybrid RAG & Extractive Answering**: Cosine vector search (`local_hash` 384d default) + `BM25Okapi` keyword search fused with **Reciprocal Rank Fusion (RRF k=60)**, interpretable reranking, adjacent-chunk expansion, follow-up-gated query rewriting, **standalone `ExtractiveAnswerEngine`** preserving prose/lists/code blocks, DB-verified citations, and honest insufficient-evidence refusal.
- **Knowledge Graph Engine (NetworkX)**: Alias deduplication, 7 entity types, 9 typed relationships with verbatim evidence excerpts and calibrated confidence (`suggested` vs `verified`), ego-graph traversal, shortest path, and related-note discovery.
- **Advanced Knowledge Intelligence**: Knowledge gap detection, contradiction comparison & two-sided resolution, consolidation proposals, temporal evolution, cross-project reuse, dismissible recommendations, and `0–100` health score.
- **Controlled Multi-Agent System**: 6 explicit agents (`research`, `memory`, `knowledge_graph`, `learning`, `project_intelligence`, `maintenance`) with explicit permissions, timeouts, bounded retries, cancellation, savepoint-safe execution, and human approval queue.
- **Local-First Security & Governance**: `127.0.0.1` default bind, `PRIVACY_MODE=local_only` blocking external embedding egress, JWT + `bcrypt`, security headers, sliding-window rate limiting (`429`), secret/token log redaction, audit logs, SQLite online backup/restore, JSON export, and full account/vector deletion.

---

## Architecture
```text
                          USER
                           │
            ┌──────────────┴──────────────┐
            ▼                             ▼
    OBSIDIAN PLUGIN                 WEB DASHBOARD
    (TypeScript / API)          (React / Vite / Tailwind)
            │                             │
            └────────── /api/v1 ──────────┘
                           │
                    FASTAPI BACKEND
                           │
                  APPLICATION SERVICES
                           │
   ┌──────────┬──────────┼──────────┬──────────┐
   ▼          ▼          ▼          ▼          ▼
INGESTION  RETRIEVAL   MEMORY     GRAPH      AGENT
 ENGINE     ENGINE     ENGINE    ENGINE     ENGINE
   │          │          │          │          │
   └──────────┴──────────┼──────────┴──────────┘
                           ▼
        SQL (SQLite/PG) • VECTOR STORE • NETWORKX
                           ▼
                    OBSIDIAN VAULT
                (Single Source of Truth)
```

---

## Technology Stack
- **Backend**: Python 3.12+, FastAPI, Pydantic v2, SQLAlchemy 2 (async), Alembic, NetworkX, `rank-bm25`, `pypdf`, `python-docx`, `bcrypt`, `python-jose`
- **Retrieval & Answering (model-independent)**: Deterministic `ExtractiveAnswerEngine` (zero generative LLM dependencies), `local_hash` 384d embeddings (default offline), optional independent embedding providers (`sentence_transformers`, `ollama`, `openai_compatible`)
- **Storage**: SQLite (`aiosqlite` default, WAL + FKs), PostgreSQL-compatible schema, persistent `LocalVectorStore` (cosine similarity, optional Qdrant extra `[vector]`), NetworkX graph
- **Obsidian Plugin**: TypeScript (strict), Obsidian Plugin API, `esbuild`, Vitest
- **Web Dashboard**: React 18, TypeScript (strict), Vite, Tailwind CSS v3, `lucide-react`
- **Infrastructure**: Docker, Docker Compose, Nginx, GitHub Actions, Pytest, Ruff

---

## Installation

### Option A — Automated Local Setup
**Windows (PowerShell):**
```powershell
.\scripts\setup.ps1
```
**Linux / macOS:**
```bash
chmod +x scripts/setup.sh && ./scripts/setup.sh
```

Start the backend & dashboard:
```powershell
# Terminal 1 (Backend)
.venv\Scripts\uvicorn.exe app.main:app --app-dir backend --host 127.0.0.1 --port 8000

# Terminal 2 (Dashboard)
cd dashboard && npm run dev
```

### Option B — Docker Compose
```bash
cp .env.example .env
# Edit .env and set a strong random SECRET_KEY!
docker compose up --build -d
```
- Backend API & Swagger UI: `http://127.0.0.1:8000/docs`
- Web Dashboard: `http://127.0.0.1:5173`

---

## Configuration
Copy `.env.example` to `.env`. Key settings:
- `APP_ENV`: `development` | `testing` | `production` (production rejects default `SECRET_KEY`)
- `SECRET_KEY`: Strong random signing key for JWTs
- `PRIVACY_MODE`: `local_only` (default — blocks external embedding calls) | `hybrid` | `cloud`
- `EMBEDDING_PROVIDER`: `local_hash` (default offline, 384d) | `sentence_transformers` | `ollama` | `openai_compatible`
- `EMBEDDING_BASE_URL` / `EMBEDDING_API_KEY` / `EMBEDDING_TIMEOUT_SECONDS`: Optional settings for independent embedding services
- `RATE_LIMIT_PER_MINUTE`: Default `120`

---

## API Usage Quickstart
```bash
# 1. Register & login
curl -X POST http://127.0.0.1:8000/api/v1/auth/register \
  -H "Content-Type: application/json" \
  -d '{"email":"you@example.com","username":"you","password":"StrongPassword123!"}'

TOKEN=$(curl -s -X POST http://127.0.0.1:8000/api/v1/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email":"you@example.com","password":"StrongPassword123!"}' | jq -r .access_token)

# 2. Create vault
curl -X POST http://127.0.0.1:8000/api/v1/vaults \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"name":"Second Brain"}'

# 3. Hybrid search
curl -X POST http://127.0.0.1:8000/api/v1/search \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"vault_id":"<VAULT_ID>","query":"adaptive memory scoring","mode":"hybrid"}'
```

---

## Testing & Verification
```powershell
# Backend (45 tests + lint)
.venv\Scripts\pytest.exe -v
.venv\Scripts\ruff.exe check backend scripts/run_benchmark.py

# Obsidian plugin (typecheck + 8 Vitest tests + build)
cd obsidian-plugin && npm run typecheck && npm test && npm run build

# Web dashboard (typecheck + production build)
cd dashboard && npm run typecheck && npm run build

# Reproducible benchmark
.venv\Scripts\python.exe scripts\run_benchmark.py
```

See [TESTING_GUIDE.md](docs/TESTING_GUIDE.md) for full details.

---

## Benchmarks (Actually Measured)
From `scripts/run_benchmark.py` (15-note synthetic vault, 10 labeled queries, `local_hash v1.0 384d`, `extractive_local`):

| Mode | Precision@5* | Recall@5 | MRR | Avg Latency (ms) | Max Latency (ms) |
|---|---|---|---|---|---|
| Baseline (`vector`) | `0.2000` | `1.0000` | `0.9333` | `4.72` | `5.52` |
| Keyword (`BM25`) | `0.2000` | `1.0000` | `0.9500` | `4.18` | `6.70` |
| **NEXUS (`hybrid` RRF k=60)** | **`0.2000`** | **`1.0000`** | **`0.9500`** | **`5.80`** | **`7.12`** |

- **Citation Correctness**: `50/50 (100.0%)`
- **Indexing + Extraction Throughput**: `27.62 notes/sec`
- **Adaptive Memory Boost** (fresh reinforced vs stale unreinforced): `+0.2883` (`0.7233` vs `0.4350`)

Full methodology & raw JSON: [BENCHMARK_REPORT.md](docs/BENCHMARK_REPORT.md) and [benchmark_results.json](docs/benchmark_results.json).

---

## Documentation Index
- [CHANGELOG.md](CHANGELOG.md) — Cumulative phase-by-phase change log
- [docs/PROJECT_OVERVIEW.md](docs/PROJECT_OVERVIEW.md) | [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | [docs/DATABASE_DESIGN.md](docs/DATABASE_DESIGN.md) | [docs/API_DESIGN.md](docs/API_DESIGN.md)
- [docs/REQUIREMENTS.md](docs/REQUIREMENTS.md) | [docs/TECHNICAL_DECISIONS.md](docs/TECHNICAL_DECISIONS.md) | [docs/DEVELOPMENT_ROADMAP.md](docs/DEVELOPMENT_ROADMAP.md) | [docs/TASK_TRACKER.md](docs/TASK_TRACKER.md)
- [docs/USER_GUIDE.md](docs/USER_GUIDE.md) | [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md) | [docs/TESTING_GUIDE.md](docs/TESTING_GUIDE.md) | [docs/BENCHMARK_REPORT.md](docs/BENCHMARK_REPORT.md)

---

## Known Limitations & Future Improvements
- **Extractive (non-generative) answers**: By design, NEXUS AI cannot generate novel prose explanations or invent examples/code absent from your vault. Answer quality depends directly on your indexed notes and retrieval quality.
- **`local_hash` embeddings**: Lightweight, zero-download, deterministic 384d feature hashing may be less semantically accurate on paraphrases than optional neural embeddings (`sentence_transformers`).
- **Qdrant server adapter**: Default vector storage uses `LocalVectorStore` (real cosine similarity + atomic JSON persistence); wiring `qdrant-client` for HNSW scaling (>100k chunks) is next.
- **Single-node rate limiter & SQLite**: Designed for local-first single-user operation; use PostgreSQL + Redis + superuser-gated `/admin/backup` for multi-tenant production hosting.
- **Large-scale benchmarking**: Current benchmark uses 15 synthetic notes; larger real-world corpora with paraphrase queries should be evaluated when dense models are active.
- **Physics graph & Playwright E2E**: Dashboard uses a lightweight circular SVG graph layout and has not yet had automated headless browser E2E tests wired into CI.
