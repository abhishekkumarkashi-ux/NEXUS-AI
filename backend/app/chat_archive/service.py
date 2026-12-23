import json
import logging
from datetime import UTC, datetime
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.chat_archive import repository
from app.chat_archive.deduplication import (
    compute_content_fingerprint,
    derive_stable_archive_id,
)
from app.chat_archive.history import archive_summary
from app.chat_archive.models import ChatArchiveItem
from app.chat_archive.parser import parse_export_bytes
from app.chat_archive.queue import compute_next_retry
from app.chat_archive.schemas import (
    PLATFORM_DISPLAY_NAMES,
    PLATFORM_FOLDER_NAMES,
    ChatAckRequest,
    ChatAckResponse,
    ChatArchiveStatusResponse,
    ChatArchiveSummaryResponse,
    ChatCaptureRequest,
    ChatCaptureResponse,
    ImportExportResponse,
    ImportPreviewItem,
    PendingArchiveItemResponse,
    PlatformId,
    PlatformInfoResponse,
)
from app.chat_archive.security import (
    ALLOWED_PLATFORM_DOMAINS,
    MAX_CAPTURE_BYTES,
    sanitize_text,
    validate_safe_vault_relative_path,
    validate_source_url,
)
from app.core.exceptions import BadRequestError, NotFoundError
from app.models.core import User
from app.models.workspace import Conversation, Message
from app.services import rag_service
from app.services.auth_service import record_audit
from app.services.workspace_service import get_user_vault_or_404

logger = logging.getLogger("nexus.chat_archive")


def list_supported_platforms() -> list[PlatformInfoResponse]:
    return [
        PlatformInfoResponse(
            id=pid,  # type: ignore[arg-type]
            display_name=PLATFORM_DISPLAY_NAMES[pid],
            folder_name=PLATFORM_FOLDER_NAMES[pid],
            domains=list(domains),
            adapter_status="fixture_tested",
            import_formats=(
                ["chatgpt_conversations_json", "generic_json"]
                if pid == "chatgpt"
                else (
                    ["claude_export_json", "generic_json"]
                    if pid == "claude"
                    else ["generic_json"]
                )
            ),
        )
        for pid, domains in ALLOWED_PLATFORM_DOMAINS.items()
    ]


def _serialize_payload(payload: ChatCaptureRequest, archive_id: str, revision: int, fingerprint: str) -> dict:
    ordered = sorted(payload.messages, key=lambda m: (m.sequence, m.message_id))
    return {
        "schema_version": payload.schema_version,
        "archive_id": archive_id,
        "platform": payload.platform,
        "platform_display_name": PLATFORM_DISPLAY_NAMES[payload.platform],
        "platform_folder": PLATFORM_FOLDER_NAMES[payload.platform],
        "title": sanitize_text(payload.title),
        "source_url": payload.source_url,
        "source_conversation_id": payload.source_conversation_id,
        "captured_at": payload.captured_at.isoformat(),
        "updated_at": payload.updated_at.isoformat(),
        "capture_status": payload.capture_status,
        "revision": revision,
        "content_fingerprint": fingerprint,
        "messages": [
            {
                "message_id": m.message_id,
                "role": m.role,
                "sequence": m.sequence,
                "timestamp": m.timestamp.isoformat() if m.timestamp else None,
                "metadata": m.metadata,
                "blocks": [
                    {
                        "type": b.type,
                        "text": sanitize_text(b.text),
                        "language": sanitize_text(b.language),
                        "reference_url": b.reference_url,
                        "label": sanitize_text(b.label) if b.label else None,
                        "mime_type": b.mime_type,
                    }
                    for b in m.blocks
                ],
            }
            for m in ordered
        ],
        "attachments": [a.model_dump(mode="json") for a in payload.attachments],
    }


async def capture_conversation(
    db: AsyncSession, user: User, payload: ChatCaptureRequest
) -> ChatCaptureResponse:
    await get_user_vault_or_404(db, payload.vault_id, user)
    safe_url = validate_source_url(payload.platform, payload.source_url)
    payload.source_url = safe_url

    encoded_size = len(json.dumps(payload.model_dump(mode="json")).encode("utf-8"))
    if encoded_size > MAX_CAPTURE_BYTES:
        raise BadRequestError("Capture payload exceeds the 5 MB limit")

    archive_id = derive_stable_archive_id(payload)
    fingerprint = compute_content_fingerprint(payload.messages)
    existing = await repository.get_by_vault_and_archive_id(db, payload.vault_id, archive_id)
    now = datetime.now(UTC)

    if existing is None:
        item = ChatArchiveItem(
            owner_id=user.id,
            vault_id=payload.vault_id,
            archive_id=archive_id,
            platform=payload.platform,
            title=sanitize_text(payload.title)[:500],
            source_url=safe_url,
            source_conversation_id=payload.source_conversation_id,
            content_fingerprint=fingerprint,
            revision=1,
            schema_version=payload.schema_version,
            capture_status=payload.capture_status,
            delivery_status="pending",
            message_count=len(payload.messages),
            attachment_count=len(payload.attachments),
            captured_at=payload.captured_at,
            source_updated_at=payload.updated_at,
            attempts=0,
            pending_payload_json=_serialize_payload(payload, archive_id, 1, fingerprint),
        )
        item.history_json = item.pending_payload_json["messages"]
        db.add(item)
        await db.flush()
        await record_audit(
            db,
            action="chat_archive.queued",
            resource_type="chat_archive_item",
            resource_id=item.id,
            user_id=user.id,
            vault_id=payload.vault_id,
            details={"platform": item.platform, "archive_id": archive_id, "messages": item.message_count},
        )
        logger.info(
            "chat_archive.queued",
            extra={
                "extra_data": {
                    "id": item.id,
                    "archive_id": archive_id,
                    "platform": item.platform,
                    "message_count": item.message_count,
                    "capture_status": item.capture_status,
                }
            },
        )
        return ChatCaptureResponse(
            id=item.id,
            archive_id=item.archive_id,
            platform=payload.platform,
            status="queued",
            delivery_status="pending",
            revision=item.revision,
            content_fingerprint=fingerprint,
            message_count=item.message_count,
            message="Queued for delivery to Obsidian vault (not yet archived until plugin acknowledges write).",
        )

    if existing.platform != payload.platform:
        raise BadRequestError("Archive ID belongs to another platform")
    if existing.delivery_status == "deleted" and not payload.explicit_recapture:
        raise BadRequestError("Deleted chat. Use Re-capture to restore it.")
    if not payload.explicit_recapture:
        previous = existing.source_updated_at
        incoming = payload.updated_at
        if (incoming if incoming.tzinfo else incoming.replace(tzinfo=UTC)) < (
            previous if previous.tzinfo else previous.replace(tzinfo=UTC)
        ):
            raise BadRequestError("Stale capture. Re-capture explicitly to replace newer history.")

    # Deduplication: identical fingerprint skips re-upload unless explicit_recapture requested
    if (
        existing.content_fingerprint == fingerprint
        and existing.delivery_status != "deleted"
        and not payload.explicit_recapture
        and existing.capture_status == payload.capture_status
    ):
        existing.history_json = _serialize_payload(payload, archive_id, existing.revision, fingerprint)["messages"]
        return ChatCaptureResponse(
            id=existing.id,
            archive_id=existing.archive_id,
            platform=payload.platform,
            status="unchanged",
            delivery_status=existing.delivery_status,  # type: ignore[arg-type]
            revision=existing.revision,
            content_fingerprint=fingerprint,
            message_count=existing.message_count,
            message="Conversation content unchanged; skipped duplicate archive delivery.",
        )

    existing.attempts = 0
    existing.acknowledged_at = None
    existing.title = sanitize_text(payload.title)[:500]
    existing.source_url = safe_url or existing.source_url
    existing.source_conversation_id = payload.source_conversation_id or existing.source_conversation_id
    existing.content_fingerprint = fingerprint
    existing.revision += 1
    existing.capture_status = payload.capture_status
    existing.delivery_status = "pending"
    existing.message_count = len(payload.messages)
    existing.attachment_count = len(payload.attachments)
    existing.source_updated_at = payload.updated_at or now
    existing.last_error = None
    existing.next_retry_at = None
    existing.pending_payload_json = _serialize_payload(
        payload, existing.archive_id, existing.revision, fingerprint
    )
    existing.history_json = existing.pending_payload_json["messages"]
    await db.flush()
    await record_audit(
        db,
        action="chat_archive.updated",
        resource_type="chat_archive_item",
        resource_id=existing.id,
        user_id=user.id,
        vault_id=payload.vault_id,
        details={"platform": existing.platform, "archive_id": existing.archive_id, "revision": existing.revision},
    )
    return ChatCaptureResponse(
        id=existing.id,
        archive_id=existing.archive_id,
        platform=payload.platform,
        status="updated",
        delivery_status="pending",
        revision=existing.revision,
        content_fingerprint=fingerprint,
        message_count=existing.message_count,
        message="Updated conversation queued for Obsidian vault delivery.",
    )


async def reply_to_capture(
    db: AsyncSession, user: User, payload: ChatCaptureRequest, result: ChatCaptureResponse
) -> str | None:
    """One NEXUS thread per source, with a separate answer for each new prompt."""
    turns = sorted(payload.messages, key=lambda m: (m.sequence, m.message_id))
    questions = [m for m in turns if m.role == "user"]
    if not questions:
        return None
    question = "\n".join(b.text for b in questions[-1].blocks if b.type in ("text", "code")).strip()
    if not question or len(question) > 4000:
        result.message += " Automatic reply requires a text prompt of 1 to 4000 characters."
        return None
    thread = str(uuid5(NAMESPACE_URL, f"nexus:{user.id}:{payload.vault_id}:{result.id}"))
    try:
        async with db.begin_nested():
            conv = await db.get(Conversation, thread)
            if conv is None:
                conv = Conversation(
                    id=thread, vault_id=payload.vault_id, user_id=user.id,
                    title=f"{PLATFORM_DISPLAY_NAMES[payload.platform]} | {payload.title}"[:300],
                )
                db.add(conv)
                await db.flush()
            elif conv.user_id != user.id or conv.vault_id != payload.vault_id:
                raise BadRequestError("Invalid chat thread")
            previous = await db.scalar(
                select(Message).where(Message.conversation_id == thread, Message.role == "user")
                .order_by(Message.created_at.desc()).limit(1)
            )
            if previous and previous.content == question and previous.metadata_json.get("turn") == len(questions):
                return thread
            await rag_service.ask_question(
                db, user, thread, question, use_history=True, source_turn=len(questions),
                source_archive=result.id,
            )
            return thread
    except Exception:
        # A provider failure must not discard the original captured messages.
        logger.warning("Automatic chat reply failed", extra={"archive_id": result.id})
        result.message += " Automatic reply failed. Ask again in NEXUS."
        return None


async def get_pending_items(
    db: AsyncSession, user: User, vault_id: str, limit: int = 20
) -> list[PendingArchiveItemResponse]:
    await get_user_vault_or_404(db, vault_id, user)
    items = await repository.list_pending_for_vault(db, vault_id, limit=limit)
    now = datetime.now(UTC)
    out: list[PendingArchiveItemResponse] = []
    for item in items:
        if not item.pending_payload_json:
            continue
        item.delivery_status = "delivered"
        item.last_attempt_at = now
        out.append(
            PendingArchiveItemResponse(
                id=item.id,
                vault_id=item.vault_id,
                archive_id=item.archive_id,
                platform=item.platform,  # type: ignore[arg-type]
                platform_folder=PLATFORM_FOLDER_NAMES.get(item.platform, item.platform),
                title=item.title,
                source_url=item.source_url,
                source_conversation_id=item.source_conversation_id,
                revision=item.revision,
                capture_status=item.capture_status,  # type: ignore[arg-type]
                message_count=item.message_count,
                attempts=item.attempts,
                captured_at=item.captured_at,
                updated_at=item.source_updated_at,
                payload={
                    **item.pending_payload_json,
                    "summary": archive_summary(item.pending_payload_json["messages"]),
                },
            )
        )
    await db.flush()
    return out


async def acknowledge_delivery(
    db: AsyncSession, user: User, payload: ChatAckRequest
) -> ChatAckResponse:
    item = await repository.get_by_id(db, payload.id, user.id)
    if item is None:
        raise NotFoundError("ChatArchiveItem", payload.id)
    now = datetime.now(UTC)

    if item.delivery_status == "deleted" or (payload.revision is not None and item.revision != payload.revision):
        raise BadRequestError("Archive was deleted or has a newer revision")
    if payload.status == "written":
        if not payload.vault_relative_path:
            raise BadRequestError("vault_relative_path is required when status='written'")
        safe_path = validate_safe_vault_relative_path(payload.vault_relative_path)
        item.delivery_status = "acknowledged"
        item.vault_relative_path = safe_path
        item.acknowledged_at = now
        item.last_error = None
        item.next_retry_at = None
        # Clear temporary conversation payload now that Obsidian Markdown is canonical!
        item.pending_payload_json = None
        await db.flush()
        await record_audit(
            db,
            action="chat_archive.acknowledged",
            resource_type="chat_archive_item",
            resource_id=item.id,
            user_id=user.id,
            vault_id=item.vault_id,
            details={"archive_id": item.archive_id, "vault_relative_path": safe_path},
        )
        return ChatAckResponse(
            id=item.id,
            archive_id=item.archive_id,
            delivery_status="acknowledged",
            vault_relative_path=safe_path,
            attempts=item.attempts,
            next_retry_at=None,
            message="Vault write confirmed; temporary backend queue payload cleared.",
        )

    item.attempts += 1
    item.delivery_status = "failed"
    item.last_attempt_at = now
    item.last_error = sanitize_text(payload.error_message or "Obsidian plugin failed to write file")[:2000]
    item.next_retry_at = compute_next_retry(item.attempts, now=now) if item.attempts < item.max_attempts else None
    await db.flush()
    await record_audit(
        db,
        action="chat_archive.delivery_failed",
        resource_type="chat_archive_item",
        resource_id=item.id,
        user_id=user.id,
        vault_id=item.vault_id,
        details={"attempts": item.attempts, "error": item.last_error[:200]},
    )
    return ChatAckResponse(
        id=item.id,
        archive_id=item.archive_id,
        delivery_status="failed",
        vault_relative_path=item.vault_relative_path,
        attempts=item.attempts,
        next_retry_at=item.next_retry_at,
        message="Delivery failure recorded with bounded retry backoff.",
    )


async def get_status(
    db: AsyncSession,
    user: User,
    vault_id: str,
    platform: str | None = None,
    query: str | None = None,
    delivery_status: str | None = None,
    sort_by: str = "updated_at",
) -> ChatArchiveStatusResponse:
    await get_user_vault_or_404(db, vault_id, user)
    all_items = await repository.list_items_for_vault(db, vault_id, limit=500)
    filtered = await repository.list_items_for_vault(
        db,
        vault_id,
        platform=platform,
        query=query,
        delivery_status=delivery_status,
        sort_by=sort_by,
        limit=200,
    )
    by_platform: dict[str, int] = {}
    pending = delivered = acknowledged = failed = incomplete = 0
    for it in all_items:
        by_platform[it.platform] = by_platform.get(it.platform, 0) + 1
        if it.delivery_status == "pending":
            pending += 1
        elif it.delivery_status == "delivered":
            delivered += 1
        elif it.delivery_status == "acknowledged":
            acknowledged += 1
        elif it.delivery_status == "failed":
            failed += 1
        if it.capture_status in ("incomplete", "partial", "streaming"):
            incomplete += 1

    return ChatArchiveStatusResponse(
        vault_id=vault_id,
        total=len(all_items),
        pending=pending,
        delivered=delivered,
        acknowledged=acknowledged,
        failed=failed,
        incomplete_captures=incomplete,
        by_platform=by_platform,
        items=[ChatArchiveSummaryResponse.model_validate(i) for i in filtered],
    )


async def retry_item(db: AsyncSession, user: User, item_id: str) -> ChatAckResponse:
    item = await repository.get_by_id(db, item_id, user.id)
    if item is None:
        raise NotFoundError("ChatArchiveItem", item_id)
    if not item.pending_payload_json:
        raise BadRequestError(
            "Temporary queue payload was already cleared after archival; re-capture from the browser extension to update."
        )
    item.delivery_status = "pending"
    item.attempts = 0
    item.next_retry_at = None
    item.last_error = None
    await db.flush()
    return ChatAckResponse(
        id=item.id,
        archive_id=item.archive_id,
        delivery_status="pending",
        vault_relative_path=item.vault_relative_path,
        attempts=item.attempts,
        next_retry_at=None,
        message="Item re-queued for Obsidian vault delivery.",
    )


async def delete_item(db: AsyncSession, user: User, item_id: str) -> dict[str, str]:
    item = await repository.get_by_id(db, item_id, user.id)
    if item is None:
        raise NotFoundError("ChatArchiveItem", item_id)
    item.delivery_status = "deleted"
    item.history_json = None
    item.pending_payload_json = None
    await db.flush()
    await record_audit(
        db,
        action="chat_archive.deleted",
        resource_type="chat_archive_item",
        resource_id=item.id,
        user_id=user.id,
        vault_id=item.vault_id,
        details={"archive_id": item.archive_id},
    )
    return {"status": "deleted", "id": item.id}


async def import_export_file(
    db: AsyncSession,
    user: User,
    vault_id: str,
    filename: str,
    raw_bytes: bytes,
    platform_hint: PlatformId = "chatgpt",
    commit: bool = False,
) -> ImportExportResponse:
    await get_user_vault_or_404(db, vault_id, user)
    parsed_reqs, errors = parse_export_bytes(filename, raw_bytes, vault_id, platform_hint=platform_hint)

    queued = updated = unchanged = 0
    previews: list[ImportPreviewItem] = []

    for req in parsed_reqs:
        aid = derive_stable_archive_id(req)
        existing = await repository.get_by_vault_and_archive_id(db, vault_id, aid)
        previews.append(
            ImportPreviewItem(
                archive_id=aid,
                platform=req.platform,
                title=req.title,
                message_count=len(req.messages),
                source_conversation_id=req.source_conversation_id,
                capture_status=req.capture_status,
                already_archived=existing is not None,
            )
        )
        if commit:
            res = await capture_conversation(db, user, req)
            if res.status == "queued":
                queued += 1
            elif res.status == "updated":
                updated += 1
            else:
                unchanged += 1

    return ImportExportResponse(
        committed=commit,
        total_parsed=len(parsed_reqs),
        queued=queued,
        updated=updated,
        unchanged=unchanged,
        errors=errors,
        items=previews,
    )
