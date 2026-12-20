# NEXUS AI — Database Design

All primary keys are UUID strings (36 chars) for cross-database compatibility (SQLite & PostgreSQL). All mutable entities include `created_at` and `updated_at` UTC timestamps.

## Entities (17 Core Tables)
1. **users**: `id`, `email` (unique), `username` (unique), `hashed_password`, `is_active`, `is_superuser`, timestamps.
2. **vaults**: `id`, `owner_id` (FK users), `name`, `path`, `description`, `sync_status`, `last_synced_at`, timestamps.
3. **notes**: `id`, `vault_id` (FK vaults), `relative_path` (unique per vault), `title`, `content_hash`, `frontmatter_json`, `tags_json`, `word_count`, `status` (active/deleted/error), `file_mtime`, `last_indexed_at`, `source_type`, `error_message`, timestamps.
4. **note_versions**: `id`, `note_id` (FK notes), `version_number`, `content_hash`, `content_snapshot`, `change_summary`, `created_at`.
5. **chunks**: `id`, `note_id` (FK notes), `vault_id` (FK vaults), `chunk_index`, `heading_hierarchy`, `content`, `content_hash`, `token_count`, `embedding_model`, `embedding_version`, `vector_id`, timestamps.
6. **memories**: `id`, `vault_id` (FK vaults), `project_id` (FK projects, nullable), `category` (semantic/episodic/procedural/project), `title`, `content`, `summary`, `status` (active/review_due/archived/conflicted/superseded), `importance`, `confidence`, `recency_score`, `access_count`, `source_reliability`, `composite_score`, `is_pinned`, `version`, `superseded_by_id`, `last_accessed_at`, `review_after`, `tags_json`, `metadata_json`, timestamps.
7. **memory_sources**: `id`, `memory_id` (FK memories), `note_id` (FK notes, nullable), `chunk_id` (FK chunks, nullable), `excerpt`, `reliability`, `created_at`.
8. **entities**: `id`, `vault_id` (FK vaults), `name`, `normalized_name`, `entity_type` (concept/person/technology/project/organization/event/topic), `description`, `aliases_json`, `mention_count`, timestamps. Unique `(vault_id, normalized_name, entity_type)`.
9. **relationships**: `id`, `vault_id` (FK vaults), `source_entity_id` (FK entities), `target_entity_id` (FK entities), `relation_type` (RELATED_TO/PART_OF/USES/DEPENDS_ON/IMPLEMENTS/LEARNED_FROM/CONTRADICTS/EXTENDS/APPLIED_TO), `confidence`, `status` (verified/suggested/rejected), `evidence_excerpt`, `source_note_id` (FK notes, nullable), timestamps.
10. **projects**: `id`, `vault_id` (FK vaults), `name`, `description`, `status` (active/paused/completed/archived), `objectives_json`, `blockers_json`, `decisions_json`, timestamps.
11. **conversations**: `id`, `vault_id` (FK vaults), `user_id` (FK users), `title`, `context_note_id` (FK notes, nullable), timestamps.
12. **messages**: `id`, `conversation_id` (FK conversations), `role` (user/assistant/system), `content`, `citations_json`, `metadata_json`, `created_at`.
13. **agent_runs**: `id`, `vault_id` (FK vaults), `user_id` (FK users), `agent_name`, `task_type`, `status` (queued/running/awaiting_approval/completed/failed/cancelled), `input_json`, `output_json`, `error_message`, `started_at`, `completed_at`, timestamps.
14. **agent_actions**: `id`, `agent_run_id` (FK agent_runs), `action_type`, `target_path`, `description`, `proposed_payload_json`, `requires_approval`, `approval_status` (auto/pending/approved/rejected), `executed_at`, timestamps.
15. **tasks**: `id`, `vault_id` (FK vaults), `project_id` (FK projects, nullable), `title`, `description`, `status` (todo/in_progress/done/blocked), `priority` (low/medium/high/critical), `due_date`, `source_note_id` (FK notes, nullable), timestamps.
16. **memory_reviews**: `id`, `memory_id` (FK memories), `review_type` (expiration/conflict/consolidation/quality), `status` (pending/accepted/dismissed/resolved), `reason`, `suggested_action_json`, `resolved_at`, timestamps.
17. **audit_logs**: `id`, `user_id` (FK users, nullable), `vault_id` (FK vaults, nullable), `action`, `resource_type`, `resource_id`, `details_json`, `ip_address`, `created_at`.

## Storage Interfaces
- **SQLite** (default local installation): `sqlite+aiosqlite:///./data/nexus.db` with foreign keys enabled (`PRAGMA foreign_keys=ON`).
- **PostgreSQL** (optional scalable deployment): swap `DATABASE_URL` to `postgresql+asyncpg://...`.
- **Qdrant**: local disk persistence at `./data/qdrant` or remote HTTP URL via `QDRANT_MODE`.
- **NetworkX**: rebuilt/updated incrementally from `entities` and `relationships` SQL tables (single source of truth).
