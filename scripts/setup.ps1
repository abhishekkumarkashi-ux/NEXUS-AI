# NEXUS AI — Fresh Setup Script (Windows PowerShell)
$ErrorActionPreference = "Stop"

Write-Host "=== NEXUS AI Setup (Windows) ===" -ForegroundColor Cyan

if (-not (Test-Path ".env")) {
    Copy-Item ".env.example" ".env"
    Write-Host "Created .env from .env.example (please review SECRET_KEY before production)." -ForegroundColor Yellow
}

if (Get-Command uv -ErrorAction SilentlyContinue) {
    uv venv --python 3.12
    uv pip install -e ".[dev]"
} else {
    python -m venv .venv
    .venv\Scripts\pip install --upgrade pip
    .venv\Scripts\pip install -e ".[dev]"
}

Write-Host "Running database migrations..." -ForegroundColor Cyan
.venv\Scripts\alembic.exe upgrade head

Write-Host "Building Obsidian plugin..." -ForegroundColor Cyan
Push-Location obsidian-plugin
npm ci
npm run build
Pop-Location

Write-Host "Building Web Dashboard..." -ForegroundColor Cyan
Push-Location dashboard
npm ci
npm run build
Pop-Location

Write-Host "`nSetup complete!" -ForegroundColor Green
Write-Host "Start backend:   .venv\Scripts\uvicorn.exe app.main:app --app-dir backend --host 127.0.0.1 --port 8000"
Write-Host "Start dashboard: cd dashboard; npm run dev"
