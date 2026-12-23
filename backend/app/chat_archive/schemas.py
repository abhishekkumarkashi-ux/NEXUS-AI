from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

PlatformId = Literal["chatgpt", "gemini", "claude", "copilot"]
SpeakerRole = Literal["user", "assistant", "system", "tool", "unknown"]
CaptureStatus = Literal["complete", "streaming", "incomplete", "partial"]
DeliveryStatus = Literal["pending", "delivered", "acknowledged", "failed", "deleted"]
ContentBlockType = Literal["text", "code", "image_ref", "file_ref", "unsupported"]

PLATFORM_DISPLAY_NAMES: dict[str, str] = {
    "chatgpt": "ChatGPT",
    "gemini": "Gemini",
    "claude": "Claude",
    "copilot": "Microsoft Copilot",
}

PLATFORM_FOLDER_NAMES: dict[str, str] = {
    "chatgpt": "ChatGPT",
    "gemini": "Gemini",
    "claude": "Claude",
    "copilot": "Microsoft Copilot",
}


class ContentBlock(BaseModel):
    type: ContentBlockType
    text: str = ""
    language: str = ""
    reference_url: str | None = Field(default=None, max_length=2048)
    label: str | None = Field(default=None, max_length=500)
    mime_type: str | None = Field(default=None, max_length=128)


class ArchiveMessage(BaseModel):
    message_id: str = Field(min_length=1, max_length=128)
    role: SpeakerRole
    sequence: int = Field(ge=0)
    blocks: list[ContentBlock] = Field(min_length=1, max_length=200)
    timestamp: datetime | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class ArchiveAttachmentRef(BaseModel):
    attachment_id: str = Field(min_length=1, max_length=128)
    kind: Literal["image", "file", "other"] = "other"
    filename: str = Field(default="attachment", max_length=255)
    mime_type: str | None = Field(default=None, max_length=128)
    reference_url: str | None = Field(default=None, max_length=2048)
    archived: bool = False
    reason: str | None = Field(default=None, max_length=500)


class ChatCaptureRequest(BaseModel):
    vault_id: str = Field(min_length=1, max_length=64)
    archive_id: str | None = Field(default=None, max_length=128)
    platform: PlatformId
    title: str = Field(min_length=1, max_length=500)
    source_url: str | None = Field(default=None, max_length=2048)
    source_conversation_id: str | None = Field(default=None, max_length=256)
    captured_at: datetime
    updated_at: datetime
    capture_status: CaptureStatus = "complete"
    messages: list[ArchiveMessage] = Field(min_length=1, max_length=2000)
    attachments: list[ArchiveAttachmentRef] = Field(default_factory=list, max_length=200)
    schema_version: str = Field(default="1.0", max_length=16)
    explicit_recapture: bool = False
    request_reply: bool = False

    @field_validator("title")
    @classmethod
    def strip_title(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Conversation title must not be blank")
        return cleaned


class ChatCaptureResponse(BaseModel):
    conversation_id: str | None = None
    id: str
    archive_id: str
    platform: PlatformId
    status: Literal["queued", "updated", "unchanged"]
    delivery_status: DeliveryStatus
    revision: int
    content_fingerprint: str
    message_count: int
    message: str


class PendingArchiveItemResponse(BaseModel):
    id: str
    vault_id: str
    archive_id: str
    platform: PlatformId
    platform_folder: str
    title: str
    source_url: str | None
    source_conversation_id: str | None
    revision: int
    capture_status: CaptureStatus
    message_count: int
    attempts: int
    captured_at: datetime
    updated_at: datetime
    payload: dict[str, Any]


class ChatAckRequest(BaseModel):
    revision: int | None = Field(default=None, ge=1)
    id: str = Field(min_length=1, max_length=64)
    status: Literal["written", "failed"]
    vault_relative_path: str | None = Field(default=None, max_length=1024)
    error_message: str | None = Field(default=None, max_length=2000)


class ChatAckResponse(BaseModel):
    id: str
    archive_id: str
    delivery_status: DeliveryStatus
    vault_relative_path: str | None
    attempts: int
    next_retry_at: datetime | None
    message: str


class ChatArchiveSummaryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    vault_id: str
    archive_id: str
    platform: str
    title: str
    source_url: str | None
    source_conversation_id: str | None
    content_fingerprint: str
    revision: int
    schema_version: str
    capture_status: str
    delivery_status: str
    message_count: int
    attachment_count: int
    vault_relative_path: str | None
    captured_at: datetime
    source_updated_at: datetime
    acknowledged_at: datetime | None
    attempts: int
    max_attempts: int
    last_error: str | None
    created_at: datetime
    updated_at: datetime


class ChatArchiveStatusResponse(BaseModel):
    vault_id: str
    total: int
    pending: int
    delivered: int
    acknowledged: int
    failed: int
    incomplete_captures: int
    by_platform: dict[str, int]
    items: list[ChatArchiveSummaryResponse]


class PlatformInfoResponse(BaseModel):
    id: PlatformId
    display_name: str
    folder_name: str
    domains: list[str]
    adapter_status: Literal["fixture_tested", "live_validated"]
    import_formats: list[str]


class ImportPreviewItem(BaseModel):
    archive_id: str
    platform: PlatformId
    title: str
    message_count: int
    source_conversation_id: str | None
    capture_status: CaptureStatus
    already_archived: bool = False


class ImportExportResponse(BaseModel):
    committed: bool
    total_parsed: int
    queued: int
    updated: int
    unchanged: int
    errors: list[str]
    items: list[ImportPreviewItem]
