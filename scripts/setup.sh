#!/usr/bin/env bash
set -euo pipefail

echo "=== NEXUS AI Setup (Linux/macOS) ==="

if [ ! -f .env ]; then
  cp .env.example .env
  echo "Created .env from .env.example (please review SECRET_KEY before production)."
fi

if command -v uv >/dev/null 2>&1; then
  uv venv --python 3.12
  uv pip install -e ".[dev]"
else
  python3.12 -m venv .venv
  .venv/bin/pip install --upgrade pip
  .venv/bin/pip install -e ".[dev]"
fi

echo "Running database migrations..."
.venv/bin/alembic upgrade head

echo "Building Obsidian plugin..."
(cd obsidian-plugin && npm ci && npm run build)

echo "Building Web Dashboard..."
(cd dashboard && npm ci && npm run build)

echo ""
echo "Setup complete!"
echo "Start backend:   .venv/bin/uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000"
echo "Start dashboard: cd dashboard && npm run dev"
