# NEXUS AI — Runtime Setup Guide (Windows PowerShell)

> Two independent startup modes are supported so local development and Docker deployment never accidentally collide with another service on port `8000` (such as `AgentVCS`).

---

## Before You Start: Check Port 8000

On machines running AgentVCS or another service via Docker Desktop, `127.0.0.1:8000` may already be bound:

```powershell
Get-NetTCPConnection -State Listen -LocalPort 8000 -ErrorAction SilentlyContinue
```

To verify which service owns a port, inspect its OpenAPI title:

```powershell
(Invoke-RestMethod http://127.0.0.1:8000/openapi.json).info.title
```

If it does **not** return `NEXUS AI`, use port **`8001`** for NEXUS AI instead of stopping unrelated containers.

---

## Mode A — Local Windows Development (Recommended when port 8000 is occupied)

### 1. Environment & Database

```powershell
# Only copy if .env does not exist yet
if (-not (Test-Path ".env")) { Copy-Item ".env.example" ".env" }

# Generate a strong secret and place it in .env under SECRET_KEY
.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(32))"

# Initialize / upgrade SQLite schema (safe to re-run)
.\.venv\Scripts\alembic.exe upgrade head
```

### 2. Start the Backend (Terminal 1)

Use port `8001` if `8000` is in use:

```powershell
.\.venv\Scripts\uvicorn.exe app.main:app --app-dir backend --host 127.0.0.1 --port 8001
```

Optional auto-reload during development:

```powershell
.\.venv\Scripts\uvicorn.exe app.main:app --app-dir backend --host 127.0.0.1 --port 8001 --reload
```

Verify identity and readiness:

```powershell
Invoke-RestMethod http://127.0.0.1:8001/health
Invoke-RestMethod http://127.0.0.1:8001/readyz
(Invoke-RestMethod http://127.0.0.1:8001/openapi.json).info.title   # Must print: NEXUS AI
```

### 3. Start the Web Dashboard (Terminal 2)

Point the Vite dev proxy at the NEXUS AI backend port:

```powershell
cd dashboard
$env:VITE_API_PROXY_TARGET = "http://127.0.0.1:8001"
npm run dev
```

Open `http://localhost:5173`. If the dashboard cannot reach NEXUS AI (or hits a different app), a warning banner appears right on the sign-in screen.

> Alternative: set **Backend Connection** directly inside **Settings → Backend Connection** (e.g., `http://127.0.0.1:8001`) if running without the Vite proxy. Leave blank when using the Vite proxy or Docker nginx.

### 4. Run the Live Smoke Test (Terminal 3)

```powershell
.\.venv\Scripts\python.exe scripts/smoke_test.py --base-url http://127.0.0.1:8001
```

The smoke test registers a unique temporary user, checks auth guards, exercises core endpoints, deletes its temporary user, and exits non-zero if any critical check fails.

---

## Mode B — Docker Compose Deployment

Parameterize `NEXUS_BACKEND_PORT` to avoid colliding with port `8000` on the host:

```powershell
# Ensure .env contains a strong SECRET_KEY first (docker compose fails fast without it)
$env:NEXUS_BACKEND_PORT = "8001"
$env:NEXUS_DASHBOARD_PORT = "5173"
docker compose config --quiet
docker compose up -d --build
```

Check status & health:

```powershell
docker compose ps
Invoke-RestMethod http://127.0.0.1:8001/health
Invoke-RestMethod http://127.0.0.1:8001/readyz
```

Stop without deleting persistent data volumes:

```powershell
docker compose down
```

> **Safety**: Never run `docker compose down -v` unless you intentionally want to wipe the `nexus_data` volume.

---

## Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| Login screen says `Not Found` or warning says server is not `NEXUS AI` | Port `8000` serves another app (e.g. `AgentVCS`) and Vite proxied `/api` to it | Run NEXUS AI on `8001` and set `$env:VITE_API_PROXY_TARGET="http://127.0.0.1:8001"` |
| `/readyz` returns HTTP `503` | Database schema not initialized | Run `.\.venv\Scripts\alembic.exe upgrade head` |
| `SECRET_KEY must be explicitly set...` | `APP_ENV=production` with default dev secret | Generate a strong secret and set `SECRET_KEY` in `.env` |
| `Session expired. Please sign in again.` | JWT expired or user was deleted | Sign in again (dashboard automatically clears stale token on `401`) |
| RAG answers show `extractive_local` / `fallback_used: true` | Ollama is not running locally | Expected offline behavior; start Ollama with `llama3.2` or set `LLM_PROVIDER="none"` |
