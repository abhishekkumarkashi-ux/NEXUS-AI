import re
from hashlib import sha256

from app.core.exceptions import BadRequestError, ConflictError, NotFoundError
from app.engines.vector_store import get_vector_store
from app.models.core import User, Vault
from app.models.knowledge import Note, NoteVersion
from app.models.workspace import Project, Task
from app.services.auth_service import record_audit
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

_WINDOWS_DRIVE_RE = re.compile(r"^[a-zA-Z]:")


def compute_content_hash(content: str) -> str:
    return sha256(content.encode("utf-8")).hexdigest()


def count_words(content: str) -> int:
    return len(content.split())


def validate_relative_path(relative_path: str) -> str:
    if "\x00" in relative_path:
        raise BadRequestError("Null bytes are not allowed in relative_path")
    normalized = relative_path.replace("\\", "/").strip()
    if _WINDOWS_DRIVE_RE.match(normalized):
        raise BadRequestError("Absolute drive paths are not allowed")
    normalized = normalized.lstrip("/")
    if not normalized:
        raise BadRequestError("relative_path must not be empty")
    parts = [part for part in normalized.split("/") if part not in ("", ".")]
    if not parts:
        raise BadRequestError("relative_path must reference a valid file path")
    if ".." in parts:
        raise BadRequestError("Path traversal segments ('..') are not allowed")
    return "/".join(parts)


async def get_user_vault_or_404(db: AsyncSession, vault_id: str, user: User) -> Vault:
    result = await db.execute(select(Vault).where(Vault.id == vault_id, Vault.owner_id == user.id))
    vault = result.scalar_one_or_none()
    if vault is None:
        raise NotFoundError("Vault", vault_id)
    return vault


async def list_vaults(db: AsyncSession, user: User) -> list[Vault]:
    result = await db.execute(
        select(Vault).where(Vault.owner_id == user.id).order_by(Vault.created_at.desc())
    )
    return list(result.scalars().all())


async def create_vault(
    db: AsyncSession,
    user: User,
    name: str,
    path: str | None = None,
    description: str | None = None,
) -> Vault:
    vault = Vault(owner_id=user.id, name=name, path=path, description=description)
    db.add(vault)
    await db.flush()
    await record_audit(
        db,
        action="vault.create",
        resource_type="vault",
        resource_id=vault.id,
        user_id=user.id,
        vault_id=vault.id,
    )
    return vault


async def update_vault(db: AsyncSession, vault: Vault, user: User, updates: dict) -> Vault:
    if "name" in updates and updates["name"] is None:
        raise BadRequestError("Vault name cannot be null")
    for field, value in updates.items():
        setattr(vault, field, value)
    await db.flush()
    await record_audit(
        db,
        action="vault.update",
        resource_type="vault",
        resource_id=vault.id,
        user_id=user.id,
        vault_id=vault.id,
        details={"fields": sorted(updates.keys())},
    )
    return vault


async def delete_vault(db: AsyncSession, vault: Vault, user: User) -> None:
    vault_id = vault.id
    await db.delete(vault)
    await db.flush()
    get_vector_store().delete_vault(vault_id)
    await record_audit(
        db,
        action="vault.delete",
        resource_type="vault",
        resource_id=vault_id,
        user_id=user.id,
    )


async def create_note(
    db: AsyncSession,
    user: User,
    vault_id: str,
    relative_path: str,
    title: str,
    content: str = "",
    frontmatter_json: dict | None = None,
    tags_json: list[str] | None = None,
    source_type: str = "markdown",
) -> Note:
    await get_user_vault_or_404(db, vault_id, user)
    safe_path = validate_relative_path(relative_path)
    existing = await db.execute(
        select(Note).where(Note.vault_id == vault_id, Note.relative_path == safe_path)
    )
    if existing.scalar_one_or_none() is not None:
        raise ConflictError(f"Note already exists at path: {safe_path}")

    content_hash = compute_content_hash(content)
    note = Note(
        vault_id=vault_id,
        relative_path=safe_path,
        title=title,
        content=content,
        content_hash=content_hash,
        frontmatter_json=frontmatter_json or {},
        tags_json=tags_json or [],
        word_count=count_words(content),
        source_type=source_type,
        status="active",
    )
    db.add(note)
    await db.flush()

    db.add(
        NoteVersion(
            note_id=note.id,
            version_number=1,
            content_hash=content_hash,
            content_snapshot=content,
            change_summary="Initial version",
        )
    )
    await db.flush()
    await record_audit(
        db,
        action="note.create",
        resource_type="note",
        resource_id=note.id,
        user_id=user.id,
        vault_id=vault_id,
        details={"relative_path": safe_path},
    )
    return note


async def list_notes(
    db: AsyncSession, user: User, vault_id: str | None = None, status: str = "active"
) -> list[Note]:
    stmt = (
        select(Note).join(Vault, Note.vault_id == Vault.id).where(Vault.owner_id == user.id)
    )
    if vault_id:
        stmt = stmt.where(Note.vault_id == vault_id)
    if status != "all":
        stmt = stmt.where(Note.status == status)
    result = await db.execute(stmt.order_by(Note.updated_at.desc()))
    return list(result.scalars().all())


async def get_user_note_or_404(db: AsyncSession, note_id: str, user: User) -> Note:
    result = await db.execute(
        select(Note)
        .join(Vault, Note.vault_id == Vault.id)
        .where(Note.id == note_id, Vault.owner_id == user.id)
    )
    note = result.scalar_one_or_none()
    if note is None:
        raise NotFoundError("Note", note_id)
    return note


async def list_note_versions(db: AsyncSession, note: Note) -> list[NoteVersion]:
    result = await db.execute(
        select(NoteVersion)
        .where(NoteVersion.note_id == note.id)
        .order_by(NoteVersion.version_number.desc())
    )
    return list(result.scalars().all())


async def update_note(
    db: AsyncSession,
    note: Note,
    user: User,
    title: str | None = None,
    content: str | None = None,
    frontmatter_json: dict | None = None,
    tags_json: list[str] | None = None,
    change_summary: str | None = None,
) -> Note:
    if title is not None:
        note.title = title
    if frontmatter_json is not None:
        note.frontmatter_json = frontmatter_json
    if tags_json is not None:
        note.tags_json = tags_json
    version_created = False
    if content is not None:
        new_hash = compute_content_hash(content)
        if new_hash != note.content_hash:
            note.content = content
            note.content_hash = new_hash
            note.word_count = count_words(content)
            # Invalidate indexed timestamp & stale vectors so next index_note re-embeds
            note.last_indexed_at = None
            get_vector_store().delete_by_note(note.vault_id, note.id)
            max_ver_result = await db.execute(
                select(func.max(NoteVersion.version_number)).where(NoteVersion.note_id == note.id)
            )
            next_ver = (max_ver_result.scalar_one() or 0) + 1
            db.add(
                NoteVersion(
                    note_id=note.id,
                    version_number=next_ver,
                    content_hash=new_hash,
                    content_snapshot=content,
                    change_summary=change_summary or "Content updated",
                )
            )
            version_created = True
    await db.flush()
    await record_audit(
        db,
        action="note.update",
        resource_type="note",
        resource_id=note.id,
        user_id=user.id,
        vault_id=note.vault_id,
        details={"version_created": version_created},
    )
    return note


async def soft_delete_note(db: AsyncSession, note: Note, user: User) -> None:
    note.status = "deleted"
    get_vector_store().delete_by_note(note.vault_id, note.id)
    await db.flush()
    await record_audit(
        db,
        action="note.delete",
        resource_type="note",
        resource_id=note.id,
        user_id=user.id,
        vault_id=note.vault_id,
    )


async def list_projects(
    db: AsyncSession, user: User, vault_id: str | None = None
) -> list[Project]:
    stmt = (
        select(Project)
        .join(Vault, Project.vault_id == Vault.id)
        .where(Vault.owner_id == user.id)
    )
    if vault_id:
        stmt = stmt.where(Project.vault_id == vault_id)
    result = await db.execute(stmt.order_by(Project.updated_at.desc()))
    return list(result.scalars().all())


async def get_user_project_or_404(db: AsyncSession, project_id: str, user: User) -> Project:
    result = await db.execute(
        select(Project)
        .join(Vault, Project.vault_id == Vault.id)
        .where(Project.id == project_id, Vault.owner_id == user.id)
    )
    project = result.scalar_one_or_none()
    if project is None:
        raise NotFoundError("Project", project_id)
    return project


async def create_project(db: AsyncSession, user: User, data: dict) -> Project:
    await get_user_vault_or_404(db, data["vault_id"], user)
    project = Project(**data)
    db.add(project)
    await db.flush()
    await record_audit(
        db,
        action="project.create",
        resource_type="project",
        resource_id=project.id,
        user_id=user.id,
        vault_id=project.vault_id,
    )
    return project


async def update_project(
    db: AsyncSession, project: Project, user: User, updates: dict
) -> Project:
    for field in ("name", "status"):
        if field in updates and updates[field] is None:
            raise BadRequestError(f"Project {field} cannot be null")
    for field, value in updates.items():
        setattr(project, field, value)
    await db.flush()
    await record_audit(
        db,
        action="project.update",
        resource_type="project",
        resource_id=project.id,
        user_id=user.id,
        vault_id=project.vault_id,
    )
    return project


async def delete_project(db: AsyncSession, project: Project, user: User) -> None:
    project_id, vault_id = project.id, project.vault_id
    await db.delete(project)
    await db.flush()
    await record_audit(
        db,
        action="project.delete",
        resource_type="project",
        resource_id=project_id,
        user_id=user.id,
        vault_id=vault_id,
    )


async def _validate_task_references(
    db: AsyncSession,
    user: User,
    vault_id: str,
    project_id: str | None = None,
    source_note_id: str | None = None,
) -> None:
    if project_id is not None:
        project = await get_user_project_or_404(db, project_id, user)
        if project.vault_id != vault_id:
            raise BadRequestError("Task project_id must belong to the same vault")
    if source_note_id is not None:
        note = await get_user_note_or_404(db, source_note_id, user)
        if note.vault_id != vault_id:
            raise BadRequestError("Task source_note_id must belong to the same vault")


async def list_tasks(
    db: AsyncSession,
    user: User,
    vault_id: str | None = None,
    project_id: str | None = None,
) -> list[Task]:
    stmt = (
        select(Task).join(Vault, Task.vault_id == Vault.id).where(Vault.owner_id == user.id)
    )
    if vault_id:
        stmt = stmt.where(Task.vault_id == vault_id)
    if project_id:
        stmt = stmt.where(Task.project_id == project_id)
    result = await db.execute(stmt.order_by(Task.updated_at.desc()))
    return list(result.scalars().all())


async def get_user_task_or_404(db: AsyncSession, task_id: str, user: User) -> Task:
    result = await db.execute(
        select(Task)
        .join(Vault, Task.vault_id == Vault.id)
        .where(Task.id == task_id, Vault.owner_id == user.id)
    )
    task = result.scalar_one_or_none()
    if task is None:
        raise NotFoundError("Task", task_id)
    return task


async def create_task(db: AsyncSession, user: User, data: dict) -> Task:
    vault_id = data["vault_id"]
    await get_user_vault_or_404(db, vault_id, user)
    await _validate_task_references(
        db,
        user=user,
        vault_id=vault_id,
        project_id=data.get("project_id"),
        source_note_id=data.get("source_note_id"),
    )
    task = Task(**data)
    db.add(task)
    await db.flush()
    await record_audit(
        db,
        action="task.create",
        resource_type="task",
        resource_id=task.id,
        user_id=user.id,
        vault_id=task.vault_id,
    )
    return task


async def update_task(db: AsyncSession, task: Task, user: User, updates: dict) -> Task:
    for field in ("title", "status", "priority"):
        if field in updates and updates[field] is None:
            raise BadRequestError(f"Task {field} cannot be null")
    await _validate_task_references(
        db,
        user=user,
        vault_id=task.vault_id,
        project_id=updates.get("project_id"),
        source_note_id=updates.get("source_note_id"),
    )
    for field, value in updates.items():
        setattr(task, field, value)
    await db.flush()
    await record_audit(
        db,
        action="task.update",
        resource_type="task",
        resource_id=task.id,
        user_id=user.id,
        vault_id=task.vault_id,
    )
    return task


async def delete_task(db: AsyncSession, task: Task, user: User) -> None:
    task_id, vault_id = task.id, task.vault_id
    await db.delete(task)
    await db.flush()
    await record_audit(
        db,
        action="task.delete",
        resource_type="task",
        resource_id=task_id,
        user_id=user.id,
        vault_id=vault_id,
    )
