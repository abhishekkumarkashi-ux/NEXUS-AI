from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

MemoryCategory = Literal["semantic", "episodic", "procedural", "project"]
MemoryStatus = Literal["active", "review_due", "archived", "conflicted", "superseded"]
ReviewStatus = Literal["pending", "accepted", "dismissed", "resolved"]


class MemoryCreate(BaseModel):
    vault_id: str
    project_id: str | None = None
    category: MemoryCategory
    title: str = Field(min_length=1, max_length=300)
    content: str = Field(min_length=1)
    summary: str | None = None
    importance: float = Field(default=0.6, ge=0.0, le=1.0)
    confidence: float = Field(default=0.8, ge=0.0, le=1.0)
    source_reliability: float = Field(default=0.85, ge=0.0, le=1.0)
    is_pinned: bool = False
    tags_json: list[str] = Field(default_factory=list)
    source_note_id: str | None = None
    source_excerpt: str = ""


class MemoryUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    content: str | None = Field(default=None, min_length=1)
    summary: str | None = None
    category: MemoryCategory | None = None
    importance: float | None = Field(default=None, ge=0.0, le=1.0)
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    is_pinned: bool | None = None
    status: Literal["active", "archived"] | None = None
    tags_json: list[str] | None = None
    create_new_version: bool = True


class MemorySourceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    memory_id: str
    note_id: str | None
    chunk_id: str | None
    excerpt: str
    reliability: float
    created_at: datetime


class MemoryReviewResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    memory_id: str
    review_type: str
    status: str
    reason: str
    suggested_action_json: dict[str, Any]
    resolved_at: datetime | None
    created_at: datetime


class MemoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    vault_id: str
    project_id: str | None
    category: str
    title: str
    content: str
    summary: str | None
    status: str
    importance: float
    confidence: float
    recency_score: float
    access_count: int
    source_reliability: float
    composite_score: float
    is_pinned: bool
    version: int
    superseded_by_id: str | None
    last_accessed_at: datetime | None
    review_after: datetime | None
    tags_json: list[str]
    metadata_json: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class MemoryDetailResponse(MemoryResponse):
    sources: list[MemorySourceResponse] = Field(default_factory=list)
    reviews: list[MemoryReviewResponse] = Field(default_factory=list)


class MemoryExtractionResponse(BaseModel):
    note_id: str
    memories_created: int
    duplicates_skipped: int
    conflicts_flagged: int
    memories: list[MemoryResponse]


class MemorySweepResponse(BaseModel):
    vault_id: str
    memories_evaluated: int
    review_due_flagged: int
    protected_pinned: int


class MemoryReviewResolveRequest(BaseModel):
    status: Literal["accepted", "dismissed", "resolved"]
    action: Literal["keep_active", "archive", "none"] = "none"
