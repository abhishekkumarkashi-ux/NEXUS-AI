"""Official conversation export parser (import fallback pipeline)."""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from typing import Any

from app.chat_archive.schemas import (
    ArchiveMessage,
    ChatCaptureRequest,
    ContentBlock,
    PlatformId,
    SpeakerRole,
)
from app.chat_archive.security import MAX_IMPORT_BYTES
from app.core.exceptions import BadRequestError

_FENCE_RE = re.compile(r"```([a-zA-Z0-9_+-]*)\r?\n([\s\S]*?)```")


def _parse_role(raw: str | None) -> SpeakerRole:
    val = (raw or "").strip().lower()
    if val in ("user", "human"):
        return "user"
    if val in ("assistant", "model", "chatgpt", "claude", "gemini", "copilot", "bot"):
        return "assistant"
    if val == "system":
        return "system"
    if val == "tool":
        return "tool"
    return "unknown"


def _parse_dt(value: Any) -> datetime:
    if isinstance(value, (int, float)) and value > 0:
        try:
            return datetime.fromtimestamp(float(value), tz=UTC)
        except (OSError, ValueError):
            return datetime.now(UTC)
    if isinstance(value, str) and value.strip():
        try:
            dt = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
            return dt if dt.tzinfo else dt.replace(tzinfo=UTC)
        except ValueError:
            pass
    return datetime.now(UTC)


def _text_to_blocks(text: str) -> list[ContentBlock]:
    blocks: list[ContentBlock] = []
    cursor = 0
    for m in _FENCE_RE.finditer(text):
        before = text[cursor : m.start()].strip()
        if before:
            blocks.append(ContentBlock(type="text", text=before))
        code = m.group(2).strip("\r\n")
        if code:
            blocks.append(ContentBlock(type="code", text=code, language=(m.group(1) or "").strip()))
        cursor = m.end()
    after = text[cursor:].strip()
    if after:
        blocks.append(ContentBlock(type="text", text=after))
    if not blocks:
        blocks.append(ContentBlock(type="text", text=text.strip() or "(empty message)"))
    return blocks


def _parse_chatgpt_conversations(raw_list: list[dict[str, Any]], vault_id: str) -> list[ChatCaptureRequest]:
    results: list[ChatCaptureRequest] = []
    for conv in raw_list:
        mapping = conv.get("mapping")
        if not isinstance(mapping, dict):
            continue
        title = str(conv.get("title") or "Untitled ChatGPT Conversation").strip()
        conv_id = str(conv.get("id") or conv.get("conversation_id") or "").strip() or None
        created_at = _parse_dt(conv.get("create_time"))
        updated_at = _parse_dt(conv.get("update_time") or conv.get("create_time"))

        nodes: list[tuple[float, str, dict[str, Any]]] = []
        for node_id, node in mapping.items():
            if not isinstance(node, dict):
                continue
            msg = node.get("message")
            if not isinstance(msg, dict):
                continue
            ts = float(msg.get("create_time") or 0.0)
            nodes.append((ts, str(node_id), msg))
        nodes.sort(key=lambda item: (item[0], item[1]))

        messages: list[ArchiveMessage] = []
        for _, node_id, msg in nodes:
            author = msg.get("author") or {}
            role = _parse_role(author.get("role") if isinstance(author, dict) else None)
            content = msg.get("content") or {}
            parts = content.get("parts") if isinstance(content, dict) else None
            if not isinstance(parts, list):
                continue
            text_parts = [p for p in parts if isinstance(p, str) and p.strip()]
            blocks: list[ContentBlock] = []
            for tp in text_parts:
                blocks.extend(_text_to_blocks(tp))
            for p in parts:
                if isinstance(p, dict):
                    blocks.append(
                        ContentBlock(
                            type="unsupported",
                            label=str(p.get("content_type") or "attachment"),
                            text="[Attachment/rich object omitted during export import]",
                        )
                    )
            if not blocks:
                continue
            messages.append(
                ArchiveMessage(
                    message_id=str(msg.get("id") or node_id)[:128],
                    role=role,
                    sequence=len(messages),
                    blocks=blocks,
                    timestamp=_parse_dt(msg.get("create_time")) if msg.get("create_time") else None,
                )
            )
        if not messages:
            continue
        results.append(
            ChatCaptureRequest(
                vault_id=vault_id,
                platform="chatgpt",
                title=title[:500],
                source_conversation_id=conv_id,
                source_url=f"https://chatgpt.com/c/{conv_id}" if conv_id else None,
                captured_at=created_at,
                updated_at=updated_at,
                capture_status="complete",
                messages=messages,
            )
        )
    return results


def _parse_claude_conversations(raw_list: list[dict[str, Any]], vault_id: str) -> list[ChatCaptureRequest]:
    results: list[ChatCaptureRequest] = []
    for conv in raw_list:
        chat_messages = conv.get("chat_messages")
        if not isinstance(chat_messages, list):
            continue
        title = str(conv.get("name") or conv.get("title") or "Untitled Claude Conversation").strip()
        conv_id = str(conv.get("uuid") or conv.get("id") or "").strip() or None
        created_at = _parse_dt(conv.get("created_at"))
        updated_at = _parse_dt(conv.get("updated_at") or conv.get("created_at"))
        messages: list[ArchiveMessage] = []
        for idx, msg in enumerate(chat_messages):
            if not isinstance(msg, dict):
                continue
            role = _parse_role(msg.get("sender") or msg.get("role"))
            text = str(msg.get("text") or "")
            blocks = _text_to_blocks(text) if text.strip() else []
            for att in msg.get("attachments") or []:
                if isinstance(att, dict):
                    blocks.append(
                        ContentBlock(
                            type="file_ref",
                            label=str(att.get("file_name") or "attachment"),
                            text="[Attachment reference from Claude export]",
                        )
                    )
            if not blocks:
                continue
            messages.append(
                ArchiveMessage(
                    message_id=str(msg.get("uuid") or msg.get("id") or f"msg-{idx}")[:128],
                    role=role,
                    sequence=len(messages),
                    blocks=blocks,
                    timestamp=_parse_dt(msg.get("created_at")) if msg.get("created_at") else None,
                )
            )
        if not messages:
            continue
        results.append(
            ChatCaptureRequest(
                vault_id=vault_id,
                platform="claude",
                title=title[:500],
                source_conversation_id=conv_id,
                source_url=f"https://claude.ai/chat/{conv_id}" if conv_id else None,
                captured_at=created_at,
                updated_at=updated_at,
                capture_status="complete",
                messages=messages,
            )
        )
    return results


def _parse_generic_conversations(
    raw_list: list[dict[str, Any]], default_platform: PlatformId, vault_id: str
) -> list[ChatCaptureRequest]:
    results: list[ChatCaptureRequest] = []
    for conv in raw_list:
        raw_msgs = conv.get("messages")
        if not isinstance(raw_msgs, list):
            continue
        plat = str(conv.get("platform") or default_platform).lower()
        if plat not in ("chatgpt", "gemini", "claude", "copilot"):
            plat = default_platform
        title = str(conv.get("title") or f"Imported {plat} Conversation").strip()
        conv_id = str(conv.get("source_conversation_id") or conv.get("id") or "").strip() or None
        messages: list[ArchiveMessage] = []
        for idx, msg in enumerate(raw_msgs):
            if not isinstance(msg, dict):
                continue
            role = _parse_role(msg.get("role"))
            if isinstance(msg.get("blocks"), list) and msg["blocks"]:
                blocks = [ContentBlock.model_validate(b) for b in msg["blocks"]]
            else:
                blocks = _text_to_blocks(str(msg.get("content") or msg.get("text") or ""))
            messages.append(
                ArchiveMessage(
                    message_id=str(msg.get("message_id") or msg.get("id") or f"msg-{idx}")[:128],
                    role=role,
                    sequence=int(msg.get("sequence", idx)),
                    blocks=blocks,
                    timestamp=_parse_dt(msg.get("timestamp")) if msg.get("timestamp") else None,
                )
            )
        if not messages:
            continue
        now = datetime.now(UTC)
        results.append(
            ChatCaptureRequest(
                vault_id=vault_id,
                platform=plat,  # type: ignore[arg-type]
                title=title[:500],
                source_conversation_id=conv_id,
                source_url=conv.get("source_url"),
                captured_at=_parse_dt(conv.get("captured_at") or now),
                updated_at=_parse_dt(conv.get("updated_at") or conv.get("captured_at") or now),
                capture_status="complete",
                messages=messages,
            )
        )
    return results


def parse_export_bytes(
    filename: str,
    raw_bytes: bytes,
    vault_id: str,
    platform_hint: PlatformId = "chatgpt",
) -> tuple[list[ChatCaptureRequest], list[str]]:
    if not raw_bytes:
        raise BadRequestError("Uploaded export file is empty")
    if len(raw_bytes) > MAX_IMPORT_BYTES:
        raise BadRequestError("Export file exceeds 20 MB limit")
    if not filename.lower().endswith(".json"):
        raise BadRequestError("Only official JSON export files (.json) are supported")

    try:
        parsed = json.loads(raw_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise BadRequestError(f"Invalid UTF-8 JSON export file: {exc}") from exc

    errors: list[str] = []
    items = parsed if isinstance(parsed, list) else (parsed.get("conversations") if isinstance(parsed, dict) and isinstance(parsed.get("conversations"), list) else [parsed])
    dict_items = [x for x in items if isinstance(x, dict)]
    if not dict_items:
        raise BadRequestError("Export JSON contains no conversation objects")

    if any("mapping" in d for d in dict_items):
        return _parse_chatgpt_conversations(dict_items, vault_id), errors
    if any("chat_messages" in d for d in dict_items):
        return _parse_claude_conversations(dict_items, vault_id), errors
    return _parse_generic_conversations(dict_items, platform_hint, vault_id), errors
