---
title: Deployment Workflow
tags: [ops, deployment]
---
# Deployment Workflow

Step 1: Run `alembic upgrade head` to initialize the 17 database tables.
Step 2: Start FastAPI with `uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000`.
Step 3: Connect the Obsidian plugin using your Backend URL, Vault ID, and JWT token.
