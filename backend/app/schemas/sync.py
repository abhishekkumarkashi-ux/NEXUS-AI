from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

SyncEventType = Literal["create", "modify", "rename", "delete"]


class SyncEventRequest(BaseModel):
    event_id: str | None = Field(default=None, max_length=128)
    event_type: SyncEventType
    relative_path: str = Field(min_length=1, max_length=1024)
    old_relative_path: str | None = Field(default=None, max_length=1024)
    title: str | None = Field(default=None, max_length=500)
    content: str | None = None
    content_hash: str | None = Field(default=None, max_length=64)
    frontmatter_json: dict[str, Any] | None = None
    tags_json: list[str] | None = None
    file_mtime: float | None = None


class SyncEventResponse(BaseModel):
    status: Literal[
        "created",
        "updated",
        "unchanged",
        "renamed",
        "deleted",
        "duplicate_skipped",
        "not_found",
        "error",
    ]
    note_id: str | None = None
    relative_path: str
    content_hash: str | None = None
    version_number: int | None = None
    message: str


class SyncBatchRequest(BaseModel):
    events: list[SyncEventRequest] = Field(min_length=1, max_length=500)


class SyncBatchResponse(BaseModel):
    processed: int
    skipped: int
    errors: int
    results: list[SyncEventResponse]


class SyncStatusResponse(BaseModel):
    vault_id: str
    sync_status: str
    last_synced_at: datetime | None
    active_notes: int
    indexed_notes: int = 0
    deleted_notes: int
    error_notes: int
    total_versions: int


class SidebarSuggestionItem(BaseModel):
    id: str
    kind: Literal["memory_review", "agent_action"]
    title: str
    description: str
    status: str
    target_path: str | None = None
    created_at: datetime
