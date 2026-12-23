"""Small, query-focused extractive summaries of saved chat turns."""

import re
from datetime import UTC

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.chat_archive.models import ChatArchiveItem
from app.chat_archive.schemas import PLATFORM_DISPLAY_NAMES
from app.models.workspace import Conversation, Message

_STOP = set(
    "the and how can you what when did was were for that this about with from our have has are into which would could should please tell more chat chats history summarize summary recent previous last using".split()
)


def terms(text: str) -> set[str]:
    return set(re.findall(r"\w{3,}", text.casefold())) - _STOP


def excerpt(text: str, keywords: set[str]) -> str:
    sentences = re.split(r"(?<=[?!.])\s+|\n+", text.strip())
    best = max(sentences, key=lambda s: len(terms(s) & keywords))
    return " ".join(best.split())[:300]


def archive_summary(messages: list[dict]) -> list[str]:
    """Select one relevant sentence from each of the last three distinct answers."""
    question = ""
    answers: list[str] = []
    for message in messages:
        role = message.get("role")
        if role not in {"user", "assistant"}:
            continue
        text = "\n".join(b["text"] for b in message["blocks"] if b["type"] == "text").strip()
        if role == "user":
            question = text
        elif text:
            line = excerpt(text, terms(question))
            if line and line not in answers:
                answers = [*answers[-2:], line]
    return answers


async def summarize(
    db: AsyncSession,
    user_id: str,
    vault_id: str,
    query: str = "",
    source_archive: str | None = None,
) -> str:
    keywords = terms(query)
    recap = not query or bool(re.search(
        r"\b(summary|summari[sz]e|recap|history|continue|resume|pick up|left off|last time|previous chat)\b",
        query, re.I,
    ))
    ranked = []

    def add(source, timestamp, question, reply):
        score = len(keywords & terms(question + " " + reply))
        if not score and not recap:
            return
        parts = []
        if question:
            parts.append("You: " + excerpt(question, keywords))
        if reply:
            parts.append("Assistant: " + excerpt(reply, keywords))
        if parts:
            date = timestamp if timestamp.tzinfo else timestamp.replace(tzinfo=UTC)
            ranked.append((score, date, source, " ".join(parts)))

    archives = await db.stream(
        select(
            ChatArchiveItem.id,
            ChatArchiveItem.platform,
            ChatArchiveItem.source_updated_at,
            ChatArchiveItem.history_json,
        )
        .where(
            ChatArchiveItem.owner_id == user_id,
            ChatArchiveItem.vault_id == vault_id,
            ChatArchiveItem.delivery_status != "deleted",
            ChatArchiveItem.history_json.is_not(None),
        )
        .order_by(ChatArchiveItem.source_updated_at.desc())
        .limit(50)
        .execution_options(yield_per=1)
    )
    async for archive_id, platform, date, messages in archives:
        if source_archive == archive_id:
            # Exclude the current question and provider response from prior history.
            last_user = max((i for i, m in enumerate(messages) if m["role"] == "user"), default=0)
            messages = messages[:last_user]
        source = PLATFORM_DISPLAY_NAMES[platform]
        question = ""
        for message in messages or []:
            role = message["role"]
            if role not in ("user", "assistant"):
                continue
            text = "\n".join(b["text"] for b in message["blocks"] if b["type"] == "text").strip()
            if role == "user":
                if question:
                    add(source, date, question, "")
                question = text
            else:
                add(source, date, question, text)
                question = ""
        if question:
            add(source, date, question, "")

    rows = await db.execute(
        select(Message)
        .join(Conversation, Message.conversation_id == Conversation.id)
        .where(Conversation.user_id == user_id, Conversation.vault_id == vault_id)
        .order_by(Message.created_at.desc())
        .limit(200)
    )
    pending = {}
    for msg in reversed(rows.scalars().all()):
        if msg.role == "user":
            pending[msg.conversation_id] = msg.content
        elif msg.role == "assistant":
            # Never recursively summarize earlier recall sections or no-evidence notices.
            reply = ""
            if msg.metadata_json.get("generated"):
                reply = msg.content.split("\n\nCited note extracts")[0]
            elif msg.metadata_json.get("sufficient_evidence"):
                reply = msg.content.split("\n\nRelated chat history")[0]
            add("NEXUS", msg.created_at, pending.pop(msg.conversation_id, ""), reply)
    lines = []
    seen = set()
    for _, _, source, text in sorted(reversed(ranked), key=lambda r: r[:2], reverse=True):
        if text.casefold() in seen:
            continue
        seen.add(text.casefold())
        lines.append(f"[{source}] {text}")
        if len(lines) == 5:
            break
    return "\n".join(lines)
