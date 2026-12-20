# NEXUS AI — System Architecture

## Logical Architecture
```
                          USER
                           │
            ┌──────────────┴──────────────┐
            ▼                             ▼
    OBSIDIAN PLUGIN                 WEB DASHBOARD
    (TypeScript / API)          (React / Vite / Tailwind)
            │                             │
            └────────── API LAYER ────────┘
                           │
                    FASTAPI (/api/v1)
                           │
                  APPLICATION SERVICES
                           │
     ┌──────────┬──────────┼──────────┬──────────┐
     ▼          ▼          ▼          ▼          ▼
 INGESTION  RETRIEVAL   MEMORY      GRAPH      AGENT
  ENGINE     ENGINE     ENGINE     ENGINE     ENGINE
     │          │          │          │          │
     └──────────┴──────────┼──────────┴──────────┘
                           │
                    KNOWLEDGE LAYER
            ┌──────────────┼──────────────┐
            ▼              ▼              ▼
      SQL DATABASE     VECTOR DB    KNOWLEDGE GRAPH
     (SQLite / PG)  (Qdrant Local)    (NetworkX)
            │              │              │
            └──────────────┼──────────────┘
                           ▼
                    OBSIDIAN VAULT
                (Single Source of Truth)
```

## Architectural Boundaries
1. **API Layer (`backend/app/api/v1/`)**: HTTP routing, request validation (Pydantic), auth enforcement, response serialization. Zero business logic.
2. **Service Layer (`backend/app/services/`)**: Orchestrates engines, transactions, audit logging, and permissions.
3. **Engine Layer (`backend/app/engines/`)**: Pure domain logic for ingestion, hybrid retrieval, adaptive memory, knowledge graph, and advanced intelligence.
4. **Provider Layer (`backend/app/providers/`)**: Swappable interfaces for LLMs (`LLMProvider`) and embeddings (`EmbeddingProvider`).
5. **Data Layer (`backend/app/db/`, `backend/app/models/`)**: SQLAlchemy async ORM models, Alembic migrations, Qdrant vector repository, NetworkX graph store.
6. **Agent Layer (`backend/app/agents/`)**: Explicit, bounded workflows using real backend services with timeouts, retry limits, permission gates, and human-approval queues.
7. **UI Layers (`obsidian-plugin/`, `dashboard/`)**: Stateless clients communicating exclusively over authenticated REST APIs.

## Security & Privacy Design
- Default bind: `127.0.0.1` (localhost-only).
- Privacy modes: `local_only` (blocks all external LLM/embedding calls), `hybrid`, `cloud`.
- Authentication: JWT bearer tokens + password hashing (bcrypt/PBKDF2).
- Path traversal protection on all vault/file operations.
- Audit log records mutations, agent executions, and approval decisions.
- No silent overwrites or deletions of user vault files.
