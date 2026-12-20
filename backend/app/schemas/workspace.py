from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

NoteSourceType = Literal[
    "markdown", "text", "pdf", "docx", "csv", "code", "paste", "youtube"
]
ProjectStatus = Literal["active", "paused", "completed", "archived"]
TaskStatus = Literal["todo", "in_progress", "done", "blocked"]
TaskPriority = Literal["low", "medium", "high", "critical"]


class VaultCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    path: str | None = Field(default=None, max_length=1024)
    description: str | None = None


class VaultUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    path: str | None = Field(default=None, max_length=1024)
    description: str | None = None


class VaultResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    owner_id: str
    name: str
    path: str | None
    description: str | None
    sync_status: str
    last_synced_at: datetime | None
    created_at: datetime
    updated_at: datetime


class NoteCreate(BaseModel):
    vault_id: str
    relative_path: str = Field(min_length=1, max_length=1024)
    title: str = Field(min_length=1, max_length=500)
    content: str = ""
    frontmatter_json: dict[str, Any] = Field(default_factory=dict)
    tags_json: list[str] = Field(default_factory=list)
    source_type: NoteSourceType = "markdown"


class NoteUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=500)
    content: str | None = None
    frontmatter_json: dict[str, Any] | None = None
    tags_json: list[str] | None = None
    change_summary: str | None = None


class NoteResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    vault_id: str
    relative_path: str
    title: str
    content: str
    content_hash: str
    frontmatter_json: dict[str, Any]
    tags_json: list[str]
    word_count: int
    status: str
    source_type: str
    created_at: datetime
    updated_at: datetime


class NoteVersionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    note_id: str
    version_number: int
    content_hash: str
    content_snapshot: str
    change_summary: str | None
    created_at: datetime


class ProjectCreate(BaseModel):
    vault_id: str
    name: str = Field(min_length=1, max_length=200)
    description: str | None = None
    status: ProjectStatus = "active"
    objectives_json: list[str] = Field(default_factory=list)
    blockers_json: list[str] = Field(default_factory=list)
    decisions_json: list[dict[str, Any]] = Field(default_factory=list)


class ProjectUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = None
    status: ProjectStatus | None = None
    objectives_json: list[str] | None = None
    blockers_json: list[str] | None = None
    decisions_json: list[dict[str, Any]] | None = None


class ProjectResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    vault_id: str
    name: str
    description: str | None
    status: str
    objectives_json: list[str]
    blockers_json: list[str]
    decisions_json: list[dict[str, Any]]
    created_at: datetime
    updated_at: datetime


class TaskCreate(BaseModel):
    vault_id: str
    project_id: str | None = None
    title: str = Field(min_length=1, max_length=300)
    description: str | None = None
    status: TaskStatus = "todo"
    priority: TaskPriority = "medium"
    due_date: datetime | None = None
    source_note_id: str | None = None


class TaskUpdate(BaseModel):
    project_id: str | None = None
    title: str | None = Field(default=None, min_length=1, max_length=300)
    description: str | None = None
    status: TaskStatus | None = None
    priority: TaskPriority | None = None
    due_date: datetime | None = None
    source_note_id: str | None = None


class TaskResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    vault_id: str
    project_id: str | None
    title: str
    description: str | None
    status: str
    priority: str
    due_date: datetime | None
    source_note_id: str | None
    created_at: datetime
    updated_at: datetime
