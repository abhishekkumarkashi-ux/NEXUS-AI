# NEXUS AI — Technical Decisions Log (ADR)

## ADR-001: Separate Git Repository inside NEXUS-AI
- **Context**: The workspace sits inside a parent directory (`AgentVC`) containing an unrelated Git repository.
- **Decision**: Initialize an independent Git repository inside `NEXUS-AI/`.
- **Rationale**: Keeps commit history, branches, and CI clean and isolated from `AgentVC`.

## ADR-002: SQLite Default with SQLAlchemy Async + Alembic
- **Context**: Local-first installation should work out of the box with zero external database setup.
- **Decision**: Use SQLite (`aiosqlite`) by default, with UUID string PKs and standard SQLAlchemy types so PostgreSQL (`asyncpg`) works by changing `DATABASE_URL`.
- **Rationale**: Minimizes setup friction while preserving production scalability.

## ADR-003: Provider Abstraction with Local-Only Privacy Gate
- **Context**: Users may run Ollama locally, use OpenAI-compatible/Gemini APIs, or run offline without any LLM server.
- **Decision**: Abstract `LLMProvider` and `EmbeddingProvider` behind Python Protocols/ABCs. Enforce `PRIVACY_MODE=local_only` inside providers so cloud calls are blocked unless explicitly permitted. Include a deterministic `local_hash` embedding fallback for zero-dependency testing and offline operation.
- **Rationale**: Keeps NEXUS AI provider-independent, testable, and privacy-respecting.

## ADR-004: Explicit Workflows Instead of Heavy Agent Frameworks
- **Context**: Many agent frameworks obscure execution state, retry policies, and permissions.
- **Decision**: Build explicit, typed Python agent workflows (`backend/app/agents/`) directly calling backend services with logged `AgentRun` and `AgentAction` records.
- **Rationale**: Easier to test, audit, cancel, and enforce human-in-the-loop approval.

## ADR-005: Interpretable Weighted Memory Scoring
- **Context**: Adaptive memory must avoid black-box scores.
- **Decision**: Compute `composite_score` as a transparent weighted sum of normalized factors: `importance`, `recency`, `access_frequency`, `confidence`, and `source_reliability`. Weights are configurable.
- **Rationale**: Users can inspect why a memory ranks high or is flagged for review.

## ADR-006: `uv` + `pyproject.toml` for Python Dependency Management
- **Context**: `uv 0.13.0` is installed locally alongside Python 3.12.10.
- **Decision**: Manage backend dependencies and virtual environment using `pyproject.toml` and `uv` (with standard `pip` compatibility).
- **Rationale**: Fast, reproducible installs and clean lockfile support.
