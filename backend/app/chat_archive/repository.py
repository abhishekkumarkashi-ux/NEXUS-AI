from datetime import UTC, datetime

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.chat_archive.models import ChatArchiveItem


async def get_by_id(
    db: AsyncSession, item_id: str, owner_id: str
) -> ChatArchiveItem | None:
    res = await db.execute(
        select(ChatArchiveItem).where(
            ChatArchiveItem.id == item_id,
            ChatArchiveItem.owner_id == owner_id,
        )
    )
    return res.scalar_one_or_none()


async def get_by_vault_and_archive_id(
    db: AsyncSession, vault_id: str, archive_id: str
) -> ChatArchiveItem | None:
    res = await db.execute(
        select(ChatArchiveItem).where(
            ChatArchiveItem.vault_id == vault_id,
            ChatArchiveItem.archive_id == archive_id,
        )
    )
    return res.scalar_one_or_none()


async def list_pending_for_vault(
    db: AsyncSession, vault_id: str, limit: int = 20
) -> list[ChatArchiveItem]:
    now = datetime.now(UTC)
    res = await db.execute(
        select(ChatArchiveItem)
        .where(
            ChatArchiveItem.vault_id == vault_id,
            ChatArchiveItem.pending_payload_json.is_not(None),
            or_(
                ChatArchiveItem.delivery_status == "pending",
                ChatArchiveItem.delivery_status == "delivered",
                (
                    (ChatArchiveItem.delivery_status == "failed")
                    & (ChatArchiveItem.attempts < ChatArchiveItem.max_attempts)
                    & (
                        ChatArchiveItem.next_retry_at.is_(None)
                        | (ChatArchiveItem.next_retry_at <= now)
                    )
                ),
            ),
        )
        .order_by(ChatArchiveItem.updated_at.asc())
        .limit(limit)
    )
    return list(res.scalars().all())


async def list_items_for_vault(
    db: AsyncSession,
    vault_id: str,
    platform: str | None = None,
    query: str | None = None,
    delivery_status: str | None = None,
    sort_by: str = "updated_at",
    limit: int = 200,
) -> list[ChatArchiveItem]:
    stmt = select(ChatArchiveItem).where(
        ChatArchiveItem.vault_id == vault_id,
        ChatArchiveItem.delivery_status != "deleted",
    )
    if platform:
        stmt = stmt.where(ChatArchiveItem.platform == platform)
    if delivery_status:
        stmt = stmt.where(ChatArchiveItem.delivery_status == delivery_status)
    if query and query.strip():
        needle = f"%{query.strip().lower()}%"
        stmt = stmt.where(ChatArchiveItem.title.ilike(needle))
    order_col = (
        ChatArchiveItem.captured_at.desc()
        if sort_by == "captured_at"
        else ChatArchiveItem.source_updated_at.desc()
    )
    res = await db.execute(stmt.order_by(order_col).limit(limit))
    return list(res.scalars().all())
