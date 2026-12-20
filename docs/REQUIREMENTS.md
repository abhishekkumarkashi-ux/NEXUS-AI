# NEXUS AI — Requirements Specification

## Functional Requirements
- **FR-01 Vault Sync**: Create, modify, rename/move, delete events from Obsidian synchronize incrementally without duplicate processing or silent overwrites.
- **FR-02 Multi-Format Ingestion**: Extract, normalize, clean, classify, chunk (heading-aware + token-aware), hash, embed, and index MD, TXT, PDF, DOCX, CSV, code, pasted text.
- **FR-03 Hybrid RAG**: Combine semantic vector search and keyword search via Reciprocal Rank Fusion (RRF), apply reranking and metadata filtering, and return answers with verified note citations.
- **FR-04 Adaptive Memory**: Support Semantic, Episodic, Procedural, and Project memories with interpretable scoring, provenance, reinforcement, review periods, pinned protection, versioning, and conflict flags.
- **FR-05 Knowledge Graph**: Extract and deduplicate entities, build typed relationships with evidence spans and confidence scores, and support graph traversal and related-note discovery.
- **FR-06 Advanced Intelligence**: Detect knowledge gaps, contradictions, overlapping notes for consolidation, temporal evolution, cross-project connections, and proactive recommendations.
- **FR-07 Controlled Agents**: Execute Research, Memory, Knowledge Graph, Learning, Project Intelligence, and Maintenance agents using real backend services, logged runs, timeouts, retries, and human approval queues.
- **FR-08 Dual Interfaces**: Provide both a native Obsidian plugin and a React web dashboard backed by the same `/api/v1` API.
- **FR-09 Data Governance**: Support backup, restore, JSON/Markdown export, and user-controlled deletion.

## Non-Functional Requirements
- **NFR-01 Local-First Privacy**: Default `localhost` binding and `local_only` privacy mode preventing external data egress.
- **NFR-02 Provider Independence**: Swappable LLM and embedding providers via abstract interfaces.
- **NFR-03 Reliability**: Graceful handling of provider outages, corrupted files, interrupted sync, and partial failures.
- **NFR-04 Maintainability**: Typed Python 3.12+, strict TypeScript, Alembic migrations, modular services, automated tests.
- **NFR-05 Auditability**: Immutable audit logs for sensitive operations, memory changes, and agent actions.
- **NFR-06 Cross-Platform**: Support Windows, Linux, and macOS where practical.
