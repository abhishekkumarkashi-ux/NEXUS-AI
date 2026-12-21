import re
from pathlib import Path
from typing import Any

import yaml
from app.core.exceptions import BadRequestError, ConflictError
from app.db.base import utc_now
from app.engines.vector_store import get_vector_store
from app.models.agents import AgentAction, AgentRun
from app.models.core import AuditLog, User, Vault
from app.models.knowledge import Chunk, Note, NoteVersion
from app.models.memory import Memory, MemoryReview
from app.schemas.sync import (
    SidebarSuggestionItem,
    SyncBatchResponse,
    SyncEventRequest,
    SyncEventResponse,
    SyncStatusResponse,
)
from app.services import ingestion_service
from app.services.auth_service import record_audit
from app.services.workspace_service import (
    compute_content_hash,
    count_words,
    get_user_vault_or_404,
    validate_relative_path,
)
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

_FRONTMATTER_RE = re.compile(r"\A---\r?\n(.*?)\r?\n---(?:\r?\n|\Z)", re.DOTALL)
_WIKILINK_RE = re.compile(r"\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|[^\]]*)?\]\]")
_INLINE_TAG_RE = re.compile(r"(?:^|\s)#([a-zA-Z][a-zA-Z0-9_/-]*)")


def parse_markdown_metadata(content: str) -> tuple[dict[str, Any], list[str], list[str]]:
    """Extract YAML frontmatter, tags, and wikilinks WITHOUT modifying raw content."""
    frontmatter: dict[str, Any] = {}
    tags: set[str] = set()
    body = content

    match = _FRONTMATTER_RE.match(content)
    if match:
        try:
            loaded = yaml.safe_load(match.group(1))
            if isinstance(loaded, dict):
                frontmatter = {str(k): _json_safe(v) for k, v in loaded.items()}
                fm_tags = frontmatter.get("tags") or frontmatter.get("tag")
                if isinstance(fm_tags, list):
                    tags.update(str(t).lstrip("#").strip() for t in fm_tags if str(t).strip())
                elif isinstance(fm_tags, str):
                    tags.update(t.lstrip("#").strip() for t in fm_tags.split(",") if t.strip())
        except yaml.YAMLError:
            # Preserve malformed frontmatter gracefully without breaking sync
            frontmatter = {}
        body = content[match.end() :]

    # Strip fenced code blocks when scanning inline tags/wikilinks
    body_no_code = re.sub(r"```.*?```", "", body, flags=re.DOTALL)
    for tag in _INLINE_TAG_RE.findall(body_no_code):
        tags.add(tag)

    wikilinks = list(dict.fromkeys(link.strip() for link in _WIKILINK_RE.findall(body_no_code)))
    return frontmatter, sorted(tags), wikilinks


def _json_safe(value: Any) -> Any:
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    if isinstance(value, list):
        return [_json_safe(item) for item in value]
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    return str(value)


def _derive_title(relative_path: str, provided_title: str | None) -> str:
    if provided_title and provided_title.strip():
        return provided_title.strip()
    return Path(relative_path).stem or relative_path


async def _is_duplicate_event(db: AsyncSession, vault_id: str, event_id: str | None) -> bool:
    if not event_id:
        return False
    result = await db.execute(
        select(AuditLog)
        .where(AuditLog.vault_id == vault_id, AuditLog.action.like("sync.%"))
        .order_by(AuditLog.created_at.desc())
        .limit(500)
    )
    for log in result.scalars().all():
        if isinstance(log.details_json, dict) and log.details_json.get("event_id") == event_id:
            return True
    return False


async def _next_version_number(db: AsyncSession, note_id: str) -> int:
    result = await db.execute(
        select(func.max(NoteVersion.version_number)).where(NoteVersion.note_id == note_id)
    )
    return (result.scalar_one() or 0) + 1


async def _latest_version_number(db: AsyncSession, note_id: str) -> int:
    result = await db.execute(
        select(func.max(NoteVersion.version_number)).where(NoteVersion.note_id == note_id)
    )
    return result.scalar_one() or 0


async def process_sync_event(
    db: AsyncSession,
    user: User,
    vault_id: str,
    event: SyncEventRequest,
    vault: Vault | None = None,
) -> SyncEventResponse:
    target_vault = vault or await get_user_vault_or_404(db, vault_id, user)
    safe_path = validate_relative_path(event.relative_path)

    if await _is_duplicate_event(db, vault_id, event.event_id):
        return SyncEventResponse(
            status="duplicate_skipped",
            relative_path=safe_path,
            message=f"Duplicate event_id skipped: {event.event_id}",
        )

    if event.event_type in ("create", "modify"):
        content = event.content if event.content is not None else ""
        computed_hash = compute_content_hash(content)
        if event.content_hash and event.content_hash != computed_hash:
            raise BadRequestError("Provided content_hash does not match content SHA-256")

        parsed_fm, parsed_tags, wikilinks = parse_markdown_metadata(content)
        merged_fm = {**parsed_fm, **(event.frontmatter_json or {})}
        merged_fm.setdefault("_wikilinks", wikilinks)
        merged_tags = sorted(set(parsed_tags) | set(event.tags_json or []))
        title = _derive_title(safe_path, event.title)

        existing = (
            await db.execute(
                select(Note).where(Note.vault_id == vault_id, Note.relative_path == safe_path)
            )
        ).scalar_one_or_none()

        now = utc_now()
        if existing is None:
            note = Note(
                vault_id=vault_id,
                relative_path=safe_path,
                title=title,
                content=content,
                content_hash=computed_hash,
                frontmatter_json=merged_fm,
                tags_json=merged_tags,
                word_count=count_words(content),
                status="active",
                source_type="markdown",
                file_mtime=event.file_mtime,
                last_indexed_at=None,
            )
            db.add(note)
            await db.flush()
            db.add(
                NoteVersion(
                    note_id=note.id,
                    version_number=1,
                    content_hash=computed_hash,
                    content_snapshot=content,
                    change_summary="Synced initial version from Obsidian",
                )
            )
            await ingestion_service.index_note(db, user, note, force=True)
            target_vault.last_synced_at = now
            target_vault.sync_status = "idle"
            await record_audit(
                db,
                action="sync.create",
                resource_type="note",
                resource_id=note.id,
                user_id=user.id,
                vault_id=vault_id,
                details={"event_id": event.event_id, "relative_path": safe_path},
            )
            return SyncEventResponse(
                status="created",
                note_id=note.id,
                relative_path=safe_path,
                content_hash=computed_hash,
                version_number=1,
                message="Note created, synced, and indexed",
            )

        # Existing note: check if content & status actually changed
        was_deleted = existing.status != "active"
        if existing.content_hash == computed_hash and not was_deleted:
            existing.file_mtime = event.file_mtime if event.file_mtime is not None else existing.file_mtime
            existing.frontmatter_json = merged_fm
            existing.tags_json = merged_tags
            target_vault.last_synced_at = now
            # Repair previously synced notes that were never chunked/embedded
            existing_chunk_count = (
                await db.execute(select(func.count(Chunk.id)).where(Chunk.note_id == existing.id))
            ).scalar_one() or 0
            if content.strip() and existing_chunk_count == 0:
                await ingestion_service.index_note(db, user, existing, force=True)
            ver = await _latest_version_number(db, existing.id)
            await record_audit(
                db,
                action="sync.unchanged",
                resource_type="note",
                resource_id=existing.id,
                user_id=user.id,
                vault_id=vault_id,
                details={"event_id": event.event_id, "relative_path": safe_path},
            )
            return SyncEventResponse(
                status="unchanged",
                note_id=existing.id,
                relative_path=safe_path,
                content_hash=computed_hash,
                version_number=ver,
                message="Content unchanged; skipped re-versioning",
            )

        existing.title = title
        existing.content = content
        existing.content_hash = computed_hash
        existing.frontmatter_json = merged_fm
        existing.tags_json = merged_tags
        existing.word_count = count_words(content)
        existing.status = "active"
        existing.file_mtime = event.file_mtime
        # Clear last_indexed_at & stale vectors then immediately re-index updated content
        existing.last_indexed_at = None
        get_vector_store().delete_by_note(vault_id, existing.id)
        next_ver = await _next_version_number(db, existing.id)
        db.add(
            NoteVersion(
                note_id=existing.id,
                version_number=next_ver,
                content_hash=computed_hash,
                content_snapshot=content,
                change_summary="Restored and synced" if was_deleted else "Synced modification",
            )
        )
        await ingestion_service.index_note(db, user, existing, force=True)
        target_vault.last_synced_at = now
        target_vault.sync_status = "idle"
        await record_audit(
            db,
            action="sync.modify",
            resource_type="note",
            resource_id=existing.id,
            user_id=user.id,
            vault_id=vault_id,
            details={"event_id": event.event_id, "relative_path": safe_path, "version": next_ver},
        )
        return SyncEventResponse(
            status="updated",
            note_id=existing.id,
            relative_path=safe_path,
            content_hash=computed_hash,
            version_number=next_ver,
            message="Note updated, version recorded, and re-indexed",
        )

    if event.event_type == "rename":
        if not event.old_relative_path:
            raise BadRequestError("old_relative_path is required for rename events")
        old_safe_path = validate_relative_path(event.old_relative_path)
        note = (
            await db.execute(
                select(Note).where(Note.vault_id == vault_id, Note.relative_path == old_safe_path)
            )
        ).scalar_one_or_none()
        if note is None:
            return SyncEventResponse(
                status="not_found",
                relative_path=safe_path,
                message=f"Source note not found for rename: {old_safe_path}",
            )

        conflict = (
            await db.execute(
                select(Note).where(
                    Note.vault_id == vault_id,
                    Note.relative_path == safe_path,
                    Note.id != note.id,
                )
            )
        ).scalar_one_or_none()
        if conflict is not None:
            if conflict.status == "deleted":
                await db.delete(conflict)
                await db.flush()
            else:
                raise ConflictError(f"Destination path already occupied: {safe_path}")

        note.relative_path = safe_path
        note.title = _derive_title(safe_path, event.title)
        get_vector_store().update_note_payload(
            vault_id,
            note.id,
            {"relative_path": note.relative_path, "title": note.title},
        )
        target_vault.last_synced_at = utc_now()
        ver = await _latest_version_number(db, note.id)
        await record_audit(
            db,
            action="sync.rename",
            resource_type="note",
            resource_id=note.id,
            user_id=user.id,
            vault_id=vault_id,
            details={
                "event_id": event.event_id,
                "old_path": old_safe_path,
                "new_path": safe_path,
            },
        )
        return SyncEventResponse(
            status="renamed",
            note_id=note.id,
            relative_path=safe_path,
            content_hash=note.content_hash,
            version_number=ver,
            message=f"Renamed note preserving identity from {old_safe_path}",
        )

    # delete event: soft-delete so note is removed from active retrieval safely
    note = (
        await db.execute(
            select(Note).where(Note.vault_id == vault_id, Note.relative_path == safe_path)
        )
    ).scalar_one_or_none()
    if note is None:
        return SyncEventResponse(
            status="not_found",
            relative_path=safe_path,
            message=f"Note not found for delete: {safe_path}",
        )
    note.status = "deleted"
    get_vector_store().delete_by_note(vault_id, note.id)
    target_vault.last_synced_at = utc_now()
    await record_audit(
        db,
        action="sync.delete",
        resource_type="note",
        resource_id=note.id,
        user_id=user.id,
        vault_id=vault_id,
        details={"event_id": event.event_id, "relative_path": safe_path},
    )
    return SyncEventResponse(
        status="deleted",
        note_id=note.id,
        relative_path=safe_path,
        content_hash=note.content_hash,
        message="Note marked deleted and removed from active retrieval",
    )


async def process_sync_batch(
    db: AsyncSession,
    user: User,
    vault_id: str,
    events: list[SyncEventRequest],
) -> SyncBatchResponse:
    vault = await get_user_vault_or_404(db, vault_id, user)
    vault.sync_status = "syncing"
    await db.flush()

    results: list[SyncEventResponse] = []
    processed = 0
    skipped = 0
    errors = 0

    for event in events:
        try:
            async with db.begin_nested():
                res = await process_sync_event(db, user, vault_id, event, vault=vault)
            results.append(res)
            if res.status in ("unchanged", "duplicate_skipped", "not_found"):
                skipped += 1
            else:
                processed += 1
        except Exception as exc:
            errors += 1
            results.append(
                SyncEventResponse(
                    status="error",
                    relative_path=event.relative_path,
                    message=str(exc),
                )
            )

    vault.sync_status = "error" if errors > 0 and processed == 0 else "idle"
    vault.last_synced_at = utc_now()
    await db.flush()
    return SyncBatchResponse(
        processed=processed, skipped=skipped, errors=errors, results=results
    )


async def get_sync_status(db: AsyncSession, user: User, vault_id: str) -> SyncStatusResponse:
    vault = await get_user_vault_or_404(db, vault_id, user)

    status_counts = await db.execute(
        select(Note.status, func.count(Note.id))
        .where(Note.vault_id == vault_id)
        .group_by(Note.status)
    )
    counts = dict(status_counts.all())

    versions_count = (
        await db.execute(
            select(func.count(NoteVersion.id))
            .join(Note, NoteVersion.note_id == Note.id)
            .where(Note.vault_id == vault_id)
        )
    ).scalar_one()

    indexed_notes_count = (
        await db.execute(
            select(func.count(func.distinct(Chunk.note_id)))
            .join(Note, Chunk.note_id == Note.id)
            .where(Note.vault_id == vault_id, Note.status == "active")
        )
    ).scalar_one()

    return SyncStatusResponse(
        vault_id=vault.id,
        sync_status=vault.sync_status,
        last_synced_at=vault.last_synced_at,
        active_notes=counts.get("active", 0),
        indexed_notes=indexed_notes_count or 0,
        deleted_notes=counts.get("deleted", 0),
        error_notes=counts.get("error", 0),
        total_versions=versions_count or 0,
    )


async def list_sidebar_suggestions(
    db: AsyncSession, user: User, vault_id: str
) -> list[SidebarSuggestionItem]:
    await get_user_vault_or_404(db, vault_id, user)
    items: list[SidebarSuggestionItem] = []

    reviews = (
        await db.execute(
            select(MemoryReview, Memory.title)
            .join(Memory, MemoryReview.memory_id == Memory.id)
            .where(Memory.vault_id == vault_id, MemoryReview.status == "pending")
            .order_by(MemoryReview.created_at.desc())
            .limit(20)
        )
    ).all()
    for review, memory_title in reviews:
        items.append(
            SidebarSuggestionItem(
                id=review.id,
                kind="memory_review",
                title=f"Review: {memory_title}",
                description=review.reason,
                status=review.status,
                created_at=review.created_at,
            )
        )

    actions = (
        await db.execute(
            select(AgentAction)
            .join(AgentRun, AgentAction.agent_run_id == AgentRun.id)
            .where(AgentRun.vault_id == vault_id, AgentAction.approval_status == "pending")
            .order_by(AgentAction.created_at.desc())
            .limit(20)
        )
    ).scalars().all()
    for action in actions:
        items.append(
            SidebarSuggestionItem(
                id=action.id,
                kind="agent_action",
                title=f"Approval: {action.action_type}",
                description=action.description,
                status=action.approval_status,
                target_path=action.target_path,
                created_at=action.created_at,
            )
        )

    items.sort(key=lambda item: item.created_at, reverse=True)
    return items
