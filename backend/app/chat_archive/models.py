from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class ChatArchiveItem(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Operational delivery queue & metadata index for Universal Chat Archive.

    NOTE: `pending_payload_json` holds the conversation payload ONLY temporarily
    until the Obsidian plugin writes the permanent Markdown file and confirms via
    POST /api/v1/chat-archive/ack, at which point it is cleared to None.
    history_json keeps the latest normalized messages for local recall until deletion.
    """

    __tablename__ = "chat_archive_items"
    __table_args__ = (
        UniqueConstraint("vault_id", "archive_id", name="uq_chat_archive_vault_archive_id"),
        Index("ix_chat_archive_vault_delivery", "vault_id", "delivery_status"),
        Index("ix_chat_archive_platform", "vault_id", "platform"),
        Index("ix_chat_archive_next_retry", "delivery_status", "next_retry_at"),
    )

    owner_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    vault_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("vaults.id", ondelete="CASCADE"), index=True, nullable=False
    )
    archive_id: Mapped[str] = mapped_column(String(128), nullable=False)
    platform: Mapped[str] = mapped_column(String(32), nullable=False)
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    source_url: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    source_conversation_id: Mapped[str | None] = mapped_column(String(256), nullable=True)
    content_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    revision: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    schema_version: Mapped[str] = mapped_column(String(16), default="1.0", nullable=False)
    capture_status: Mapped[str] = mapped_column(String(32), default="complete", nullable=False)
    delivery_status: Mapped[str] = mapped_column(String(32), default="pending", nullable=False)
    message_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    attachment_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    vault_relative_path: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    source_updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    next_retry_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    max_attempts: Mapped[int] = mapped_column(Integer, default=5, nullable=False)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    history_json: Mapped[list[dict[str, Any]] | None] = mapped_column(
        JSON(none_as_null=True), nullable=True, deferred=True
    )
    # Temporary queue payload — cleared to NULL upon vault write acknowledgment!
    pending_payload_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
