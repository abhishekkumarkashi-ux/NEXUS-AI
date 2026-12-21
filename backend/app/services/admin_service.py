import re
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.core.config import get_settings
from app.core.exceptions import BadRequestError, NotFoundError
from app.engines.vector_store import get_vector_store
from app.models.core import AuditLog, User, Vault
from app.models.graph import Entity, Relationship
from app.models.knowledge import Note, NoteVersion
from app.models.memory import Memory, MemorySource
from app.models.workspace import Conversation, Message, Project, Task
from app.services.auth_service import record_audit
from app.services.workspace_service import get_user_vault_or_404
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

_SAFE_BACKUP_NAME_RE = re.compile(r"^[a-zA-Z0-9._-]+\.db$")
_SQLITE_MAGIC = b"SQLite format 3\x00"


def _resolve_sqlite_db_path(sync_url: str | None = None) -> Path:
    url = sync_url or get_settings().database_sync_url
    if not url.startswith("sqlite:///"):
        raise BadRequestError("File backup/restore is currently supported for SQLite databases only")
    raw = url.removeprefix("sqlite:///")
    if not raw or raw == ":memory:":
        raise BadRequestError("Cannot back up an in-memory SQLite database")
    return Path(raw).resolve()


def _backup_dir(db_path: Path | None = None) -> Path:
    base = (db_path.parent / "backups") if db_path else Path("./data/backups").resolve()
    base.mkdir(parents=True, exist_ok=True)
    return base


def _validate_backup_filename(filename: str, bdir: Path) -> Path:
    if "\x00" in filename or "/" in filename or "\\" in filename or ".." in filename:
        raise BadRequestError("Invalid backup filename")
    if not _SAFE_BACKUP_NAME_RE.match(filename):
        raise BadRequestError("Backup filename must match safe pattern ending in .db")
    raw_candidate = bdir / filename
    if raw_candidate.is_symlink():
        raise BadRequestError("Symlink backup files are not allowed")
    candidate = raw_candidate.resolve()
    if candidate.parent != bdir.resolve():
        raise BadRequestError("Backup path escapes backup directory")
    return candidate


async def list_audit_logs(
    db: AsyncSession,
    user: User,
    vault_id: str | None = None,
    action: str | None = None,
    limit: int = 100,
) -> list[AuditLog]:
    stmt = select(AuditLog).where(AuditLog.user_id == user.id)
    if vault_id:
        await get_user_vault_or_404(db, vault_id, user)
        stmt = stmt.where(AuditLog.vault_id == vault_id)
    if action:
        stmt = stmt.where(AuditLog.action == action)
    return list(
        (await db.execute(stmt.order_by(AuditLog.created_at.desc()).limit(limit))).scalars().all()
    )


async def export_vault_data(db: AsyncSession, user: User, vault_id: str) -> dict[str, Any]:
    vault = await get_user_vault_or_404(db, vault_id, user)

    notes = (await db.execute(select(Note).where(Note.vault_id == vault_id))).scalars().all()
    note_ids = [n.id for n in notes]
    versions = (
        (await db.execute(select(NoteVersion).where(NoteVersion.note_id.in_(note_ids)))).scalars().all()
        if note_ids
        else []
    )
    memories = (await db.execute(select(Memory).where(Memory.vault_id == vault_id))).scalars().all()
    mem_ids = [m.id for m in memories]
    sources = (
        (await db.execute(select(MemorySource).where(MemorySource.memory_id.in_(mem_ids)))).scalars().all()
        if mem_ids
        else []
    )
    entities = (await db.execute(select(Entity).where(Entity.vault_id == vault_id))).scalars().all()
    relationships = (
        await db.execute(select(Relationship).where(Relationship.vault_id == vault_id))
    ).scalars().all()
    projects = (await db.execute(select(Project).where(Project.vault_id == vault_id))).scalars().all()
    tasks = (await db.execute(select(Task).where(Task.vault_id == vault_id))).scalars().all()
    convs = (
        await db.execute(select(Conversation).where(Conversation.vault_id == vault_id))
    ).scalars().all()
    conv_ids = [c.id for c in convs]
    messages = (
        (await db.execute(select(Message).where(Message.conversation_id.in_(conv_ids)))).scalars().all()
        if conv_ids
        else []
    )

    await record_audit(
        db,
        action="admin.vault_export",
        resource_type="vault",
        resource_id=vault_id,
        user_id=user.id,
        vault_id=vault_id,
        details={"notes": len(notes), "memories": len(memories)},
    )

    return {
        "schema_version": "1.0",
        "exported_at": datetime.now(UTC).isoformat(),
        "vault": {
            "id": vault.id,
            "name": vault.name,
            "description": vault.description,
            "sync_status": vault.sync_status,
        },
        "notes": [
            {
                "id": n.id,
                "relative_path": n.relative_path,
                "title": n.title,
                "content": n.content,
                "content_hash": n.content_hash,
                "frontmatter_json": n.frontmatter_json,
                "tags_json": n.tags_json,
                "status": n.status,
                "source_type": n.source_type,
                "created_at": n.created_at.isoformat(),
                "updated_at": n.updated_at.isoformat(),
            }
            for n in notes
        ],
        "note_versions": [
            {
                "id": v.id,
                "note_id": v.note_id,
                "version_number": v.version_number,
                "content_hash": v.content_hash,
                "content_snapshot": v.content_snapshot,
                "change_summary": v.change_summary,
                "created_at": v.created_at.isoformat(),
            }
            for v in versions
        ],
        "memories": [
            {
                "id": m.id,
                "project_id": m.project_id,
                "category": m.category,
                "title": m.title,
                "summary": m.summary,
                "content": m.content,
                "status": m.status,
                "importance": m.importance,
                "confidence": m.confidence,
                "composite_score": m.composite_score,
                "is_pinned": m.is_pinned,
                "version": m.version,
                "superseded_by_id": m.superseded_by_id,
                "tags_json": m.tags_json,
            }
            for m in memories
        ],
        "memory_sources": [
            {
                "id": s.id,
                "memory_id": s.memory_id,
                "note_id": s.note_id,
                "excerpt": s.excerpt,
                "reliability": s.reliability,
            }
            for s in sources
        ],
        "entities": [
            {
                "id": e.id,
                "name": e.name,
                "normalized_name": e.normalized_name,
                "entity_type": e.entity_type,
                "mention_count": e.mention_count,
            }
            for e in entities
        ],
        "relationships": [
            {
                "id": r.id,
                "source_entity_id": r.source_entity_id,
                "target_entity_id": r.target_entity_id,
                "relation_type": r.relation_type,
                "confidence": r.confidence,
                "status": r.status,
                "evidence_excerpt": r.evidence_excerpt,
                "source_note_id": r.source_note_id,
            }
            for r in relationships
        ],
        "projects": [
            {
                "id": p.id,
                "name": p.name,
                "description": p.description,
                "status": p.status,
                "objectives_json": p.objectives_json,
                "blockers_json": p.blockers_json,
                "decisions_json": p.decisions_json,
            }
            for p in projects
        ],
        "tasks": [
            {
                "id": t.id,
                "project_id": t.project_id,
                "title": t.title,
                "status": t.status,
                "priority": t.priority,
            }
            for t in tasks
        ],
        "conversations": [
            {"id": c.id, "title": c.title, "context_note_id": c.context_note_id} for c in convs
        ],
        "messages": [
            {
                "id": msg.id,
                "conversation_id": msg.conversation_id,
                "role": msg.role,
                "content": msg.content,
                "citations_json": msg.citations_json,
            }
            for msg in messages
        ],
    }


def create_sqlite_backup(sync_url: str | None = None) -> dict[str, Any]:
    db_path = _resolve_sqlite_db_path(sync_url)
    if not db_path.exists():
        raise NotFoundError("SQLite database file", db_path.name)
    bdir = _backup_dir(db_path)
    stamp = datetime.now(UTC).strftime("%Y%m%d_%H%M%S_%f")
    filename = f"nexus_backup_{stamp}.db"
    target = bdir / filename

    src_conn = sqlite3.connect(str(db_path))
    dst_conn = sqlite3.connect(str(target))
    try:
        src_conn.backup(dst_conn)
    finally:
        dst_conn.close()
        src_conn.close()

    return {
        "filename": filename,
        "size_bytes": target.stat().st_size,
        "created_at": datetime.now(UTC).isoformat(),
    }


def list_sqlite_backups(sync_url: str | None = None) -> list[dict[str, Any]]:
    db_path = _resolve_sqlite_db_path(sync_url)
    bdir = _backup_dir(db_path)
    items = []
    for path in sorted(bdir.glob("*.db"), reverse=True):
        stat = path.stat()
        items.append(
            {
                "filename": path.name,
                "size_bytes": stat.st_size,
                "created_at": datetime.fromtimestamp(stat.st_mtime, tz=UTC).isoformat(),
            }
        )
    return items


def restore_sqlite_backup(filename: str, sync_url: str | None = None) -> dict[str, Any]:
    db_path = _resolve_sqlite_db_path(sync_url)
    bdir = _backup_dir(db_path)
    backup_path = _validate_backup_filename(filename, bdir)
    if not backup_path.exists():
        raise NotFoundError("Backup", filename)
    if backup_path.is_symlink():
        raise BadRequestError("Symlink backup files are not allowed")
    with backup_path.open("rb") as fh:
        header = fh.read(len(_SQLITE_MAGIC))
    if header != _SQLITE_MAGIC:
        raise BadRequestError("Backup file is not a valid SQLite database")

    src_conn = sqlite3.connect(str(backup_path))
    dst_conn = sqlite3.connect(str(db_path))
    try:
        src_conn.backup(dst_conn)
    finally:
        dst_conn.close()
        src_conn.close()

    return {
        "restored_from": filename,
        "status": "restored",
        "restored_at": datetime.now(UTC).isoformat(),
    }


async def delete_user_account(db: AsyncSession, user: User) -> dict[str, Any]:
    vaults = (await db.execute(select(Vault).where(Vault.owner_id == user.id))).scalars().all()
    vault_ids = [v.id for v in vaults]
    store = get_vector_store()
    for vid in vault_ids:
        store.delete_vault(vid)

    await db.delete(user)
    await db.flush()
    return {
        "status": "deleted",
        "vaults_deleted": len(vault_ids),
    }
