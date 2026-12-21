# NEXUS AI — Known Limitations & Residual Risks

> Honest inventory of current design constraints, external dependencies, and unverified areas.

---

## 1. Environment & Port Conflicts

- **Port `8000` occupied by AgentVCS on this machine**: Docker container `agentvcs-agentvcs-1` binds host `127.0.0.1:8000`. Use port `8001` for local development or `NEXUS_BACKEND_PORT=8001` for Docker Compose.
- **Accidental nested repository folder (`NEXUS-AI/`)**: An untracked nested clone exists inside the project root (`NEXUS-AI/NEXUS-AI/` at commit `5b8fe98`). It was preserved untouched per data-safety rules; the owner can remove it manually if not needed.
- **Modified `.env.example` secret rotation**: Before this audit, `.env.example` contained a local uncommitted edit replacing the `SECRET_KEY` placeholder with a 43-character random-looking value. `.env.example` has been restored to a safe placeholder. If that value was ever reused elsewhere, rotate it.

## 2. Extractive Answering, Embeddings & Storage

- **Non-generative (extractive) answering**: By design, NEXUS AI contains **zero generative LLM providers**. It cannot synthesize novel prose explanations, paraphrase concepts beyond source wording, or invent examples/code absent from retrieved vault notes. Answer quality depends directly on vault content and retrieval accuracy.
- **Default embeddings are deterministic hash vectors (`local_hash`, 384d)**: Works completely offline with zero heavy ML downloads, but does not capture deep semantic synonyms the way optional `sentence_transformers` (`all-MiniLM-L6-v2`) or external embedding providers do.
- **Optional external embedding providers (`ollama`, `openai_compatible`)**: Independent of the extractive answer engine; blocked by design when `PRIVACY_MODE="local_only"` points to non-local hosts and not live-tested without external servers/credentials.
- **Qdrant remote mode**: Default vector storage uses persistent JSON files (`LocalVectorStore` under `./data/qdrant/local_vectors`). Remote Qdrant (`qdrant-client` optional extra) was not live-tested without a running Qdrant server.

## 3. Security & Multi-User Governance

- **Backup/restore endpoints are auth-scoped, not superuser-scoped**: `POST /api/v1/admin/backup`, `GET /api/v1/admin/backups`, and `POST /api/v1/admin/restore` allow any authenticated user to operate on the shared SQLite database. Appropriate for single-user local-first deployments, but should be restricted to `is_superuser` before multi-tenant hosting.
- **Intra-directory symlink test on Windows**: `restore_sqlite_backup()` now checks `is_symlink()` before `.resolve()`, but creating symlinks in automated tests on Windows requires Developer Mode or Administrator privileges, so the symlink test skips when Windows denies creation.
- **JWT expiry & refresh flow**: Tokens expire after `ACCESS_TOKEN_EXPIRE_MINUTES` (default 1440m / 24h) with no refresh-token endpoint. The dashboard now clears expired tokens on `401` and redirects to Sign In.
- **In-memory rate limiter**: `RateLimitMiddleware` keeps per-IP buckets in process memory (single-worker local deployment). Multi-worker production deployments should use a shared store (e.g., Redis) or reverse-proxy limiting.
- **NPM transitive dev advisories**: Dev-only tooling (`vite`, `vitest`, `esbuild`) may carry advisories reported by `npm audit`; major upgrades should be tested separately before release.

## 4. Testing & Live Integration Boundaries

- **Live Obsidian Desktop UI**: Obsidian Desktop is installed (`C:\Program Files\Obsidian\Obsidian.exe`), and the plugin builds/passes unit & contract tests, but interactive live pairing/sync inside the Obsidian GUI has **not** been executed against a real user vault.
- **PostgreSQL compatibility**: SQLAlchemy models and Alembic migrations use dialect-neutral types where possible with `render_as_batch=True` for SQLite, but automated tests run against SQLite (not live PostgreSQL).
- **Dashboard component tests**: Dashboard currently verifies TypeScript strict typechecking (`tsc --noEmit`), production Vite build (`vite build`), and live backend integration via API contract tests; dedicated Vitest/React Testing Library component tests are not yet added.
- **Agent execution model**: All 6 agents run deterministic, explicit, savepoint-isolated Python workflows backed by real DB/engine services with human approval gates; they do not run autonomous background loops or shell commands.
