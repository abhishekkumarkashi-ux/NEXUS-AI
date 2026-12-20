# NEXUS AI — Project Overview

## Identity
- **Project Name**: NEXUS AI
- **Full Name**: Adaptive Personal Knowledge Operating System
- **Primary Integration**: Obsidian (vault remains the single source of truth)
- **Interfaces**: Native Obsidian Plugin (TypeScript) + Web Dashboard (React / TypeScript / Vite / Tailwind CSS)
- **Backend**: Python 3.12+ / FastAPI / SQLAlchemy / Alembic / Qdrant / NetworkX

## Vision
NEXUS AI is a local-first Adaptive Personal Knowledge Operating System that connects to an Obsidian vault, understands the user's knowledge, extracts persistent typed memories, constructs an evidence-backed knowledge graph, and proactively assists with research, learning, and project management.

Unlike a conventional RAG chatbot or auto-note-taker, NEXUS AI centers on an **Adaptive Memory Intelligence Engine** with:
1. Four memory categories: **Semantic**, **Episodic**, **Procedural**, and **Project**.
2. Interpretable, configurable scoring (importance, recency, access frequency, relevance, confidence, source reliability).
3. Non-destructive lifecycle: reinforcement, review periods, pinned protection, expiration warnings, and user-controlled archival.
4. Contradiction detection, knowledge gap detection, consolidation suggestions, and cross-project reuse.
5. Full provenance tracing every memory, relationship, and citation back to source notes.
6. Human-in-the-loop approval for all vault modifications.

## Repository Layout
```
NEXUS-AI/
├── backend/              # FastAPI backend, engines, agents, DB models, tests
│   ├── app/
│   │   ├── api/v1/       # Versioned REST API routers
│   │   ├── core/         # Config, security, logging, exceptions
│   │   ├── db/           # SQLAlchemy engine, sessions, base
│   │   ├── models/       # ORM entities
│   │   ├── schemas/      # Pydantic request/response schemas
│   │   ├── services/     # Application service layer
│   │   ├── providers/    # LLM & embedding provider abstractions
│   │   ├── engines/      # Ingestion, Retrieval, Memory, Graph, Intelligence
│   │   ├── agents/       # Controlled multi-agent workflows
│   │   └── tasks/        # Background task runners
│   ├── alembic/          # Database migrations
│   └── tests/            # Pytest test suite
├── obsidian-plugin/      # Native Obsidian plugin (TypeScript)
├── dashboard/            # Web dashboard (React + TypeScript + Vite + Tailwind)
├── docs/                 # Architecture, design, roadmap, tracker
├── scripts/              # Dev/setup/benchmark utilities
└── data/                 # Local runtime data (gitignored)
```

## Development Environment Discovered (Phase 0)
- **OS**: Windows NT 10.0.26300.0 (PowerShell 5.1)
- **Python**: 3.12.10 (`python`), 3.13.7 (`py`)
- **Package Manager**: `uv` 0.13.0, `pip` 25.0.1
- **Node.js / npm**: v24.12.0 / 11.6.2
- **Git**: 2.52.0.windows.1
- **Docker**: 29.10.1
- **Ollama**: Not currently installed locally (provider abstraction supports Ollama, OpenAI-compatible APIs, Gemini, and offline fallback)
