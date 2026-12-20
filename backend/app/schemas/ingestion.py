from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class TextIngestRequest(BaseModel):
    vault_id: str
    relative_path: str = Field(min_length=1, max_length=1024)
    title: str = Field(min_length=1, max_length=500)
    content: str = Field(min_length=1)
    source_type: Literal["paste", "youtube", "text", "markdown"] = "paste"
    tags_json: list[str] = Field(default_factory=list)
    force_reindex: bool = False


class ChunkResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    note_id: str
    vault_id: str
    chunk_index: int
    heading_hierarchy: str
    content: str
    content_hash: str
    token_count: int
    embedding_model: str | None
    embedding_version: str | None
    vector_id: str | None
    created_at: datetime


class IngestionResultResponse(BaseModel):
    note_id: str
    relative_path: str
    status: Literal["indexed", "skipped_unchanged", "error"]
    chunks_created: int
    embeddings_computed: int
    embeddings_reused: int
    duplicate_of_note_id: str | None = None
    embedding_model: str | None = None
    embedding_version: str | None = None
    error_message: str | None = None


class VaultReindexResponse(BaseModel):
    vault_id: str
    indexed: int
    skipped: int
    errors: int
    results: list[IngestionResultResponse]
