from datetime import timedelta

from app.core.config import get_settings
from app.core.exceptions import BadRequestError, NotFoundError
from app.db.base import utc_now
from app.engines.memory import (
    compute_composite_score,
    compute_recency_score,
    content_tokens,
    detect_memory_conflict,
    extract_memories_from_text,
)
from app.models.core import User, Vault
from app.models.memory import Memory, MemoryReview, MemorySource
from app.schemas.memory import (
    MemoryDetailResponse,
    MemoryExtractionResponse,
    MemoryResponse,
    MemoryReviewResolveRequest,
    MemoryReviewResponse,
    MemorySourceResponse,
    MemorySweepResponse,
)
from app.services.auth_service import record_audit
from app.services.workspace_service import (
    get_user_note_or_404,
    get_user_project_or_404,
    get_user_vault_or_404,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


async def get_user_memory_or_404(db: AsyncSession, memory_id: str, user: User) -> Memory:
    result = await db.execute(
        select(Memory)
        .join(Vault, Memory.vault_id == Vault.id)
        .where(Memory.id == memory_id, Vault.owner_id == user.id)
    )
    mem = result.scalar_one_or_none()
    if mem is None:
        raise NotFoundError("Memory", memory_id)
    return mem


def _apply_score(mem: Memory, relevance: float = 0.5, is_pinned_override: bool | None = None) -> None:
    pinned = mem.is_pinned if is_pinned_override is None else is_pinned_override
    recency = compute_recency_score(
        mem.last_accessed_at or mem.updated_at or mem.created_at,
        half_life_days=float(get_settings().memory_review_days),
        is_pinned=pinned,
    )
    mem.recency_score = recency
    composite, breakdown = compute_composite_score(
        importance=mem.importance,
        recency=recency,
        access_count=mem.access_count,
        confidence=mem.confidence,
        source_reliability=mem.source_reliability,
        relevance=relevance,
    )
    mem.composite_score = composite
    meta = dict(mem.metadata_json or {})
    meta["score_breakdown"] = breakdown
    mem.metadata_json = meta


async def _flag_conflicts_for_memory(db: AsyncSession, mem: Memory) -> int:
    others = (
        await db.execute(
            select(Memory).where(
                Memory.vault_id == mem.vault_id,
                Memory.id != mem.id,
                Memory.status.in_(["active", "review_due", "conflicted"]),
            )
        )
    ).scalars().all()

    flagged = 0
    for other in others:
        match = detect_memory_conflict(mem.title, mem.content, other.title, other.content)
        if match is None:
            continue
        mem.status = "conflicted"
        if other.status == "active":
            other.status = "conflicted"
        db.add(
            MemoryReview(
                memory_id=mem.id,
                review_type="conflict",
                status="pending",
                reason=match.reason,
                suggested_action_json={
                    "conflicting_memory_id": other.id,
                    "conflicting_memory_title": other.title,
                    "similarity": match.similarity,
                    "evidence_a": match.evidence_a,
                    "evidence_b": match.evidence_b,
                },
            )
        )
        flagged += 1
    await db.flush()
    return flagged


async def create_memory(
    db: AsyncSession,
    user: User,
    vault_id: str,
    category: str,
    title: str,
    content: str,
    summary: str | None = None,
    project_id: str | None = None,
    importance: float = 0.6,
    confidence: float = 0.8,
    source_reliability: float = 0.85,
    is_pinned: bool = False,
    tags_json: list[str] | None = None,
    source_note_id: str | None = None,
    source_excerpt: str = "",
) -> Memory:
    await get_user_vault_or_404(db, vault_id, user)
    if project_id is not None:
        proj = await get_user_project_or_404(db, project_id, user)
        if proj.vault_id != vault_id:
            raise BadRequestError("Memory project_id must belong to the same vault")
    if source_note_id is not None:
        note = await get_user_note_or_404(db, source_note_id, user)
        if note.vault_id != vault_id:
            raise BadRequestError("Memory source_note_id must belong to the same vault")

    now = utc_now()
    review_days = get_settings().memory_review_days
    mem = Memory(
        vault_id=vault_id,
        project_id=project_id,
        category=category,
        title=title,
        content=content,
        summary=summary or content[:200],
        status="active",
        importance=importance,
        confidence=confidence,
        recency_score=1.0,
        access_count=0,
        source_reliability=source_reliability,
        is_pinned=is_pinned,
        version=1,
        last_accessed_at=now,
        review_after=None if is_pinned else now + timedelta(days=review_days),
        tags_json=tags_json or [],
        metadata_json={},
    )
    _apply_score(mem, relevance=0.5, is_pinned_override=is_pinned)
    db.add(mem)
    await db.flush()

    if source_note_id is not None or source_excerpt:
        db.add(
            MemorySource(
                memory_id=mem.id,
                note_id=source_note_id,
                excerpt=source_excerpt or content[:280],
                reliability=source_reliability,
            )
        )
        await db.flush()

    await _flag_conflicts_for_memory(db, mem)
    await record_audit(
        db,
        action="memory.create",
        resource_type="memory",
        resource_id=mem.id,
        user_id=user.id,
        vault_id=vault_id,
        details={"category": category, "status": mem.status},
    )
    return mem


async def extract_memories_from_note(
    db: AsyncSession, user: User, note_id: str, project_id: str | None = None
) -> MemoryExtractionResponse:
    note = await get_user_note_or_404(db, note_id, user)
    if project_id is not None:
        proj = await get_user_project_or_404(db, project_id, user)
        if proj.vault_id != note.vault_id:
            raise BadRequestError("project_id must belong to the same vault as the note")

    candidates = extract_memories_from_text(
        title=note.title,
        content=note.content,
        base_tags=list(note.tags_json or []),
    )

    existing = (
        await db.execute(
            select(Memory).where(
                Memory.vault_id == note.vault_id,
                Memory.status.in_(["active", "review_due", "conflicted"]),
            )
        )
    ).scalars().all()
    existing_keys = {(m.title.strip().lower(), m.content.strip().lower()) for m in existing}

    created: list[Memory] = []
    dups = 0
    conflicts = 0
    now = utc_now()
    review_days = get_settings().memory_review_days

    for cand in candidates:
        key = (cand.title.strip().lower(), cand.content.strip().lower())
        if key in existing_keys:
            dups += 1
            continue
        existing_keys.add(key)

        mem = Memory(
            vault_id=note.vault_id,
            project_id=project_id,
            category=cand.category,
            title=cand.title,
            content=cand.content,
            summary=cand.summary,
            status="active",
            importance=cand.importance,
            confidence=cand.confidence,
            recency_score=1.0,
            access_count=0,
            source_reliability=cand.source_reliability,
            is_pinned=False,
            version=1,
            last_accessed_at=now,
            review_after=now + timedelta(days=review_days),
            tags_json=cand.tags,
            metadata_json={"extracted_from_note_id": note.id},
        )
        _apply_score(mem, relevance=0.5)
        db.add(mem)
        await db.flush()

        db.add(
            MemorySource(
                memory_id=mem.id,
                note_id=note.id,
                excerpt=cand.excerpt,
                reliability=cand.source_reliability,
            )
        )
        await db.flush()

        conflicts += await _flag_conflicts_for_memory(db, mem)
        created.append(mem)

    await record_audit(
        db,
        action="memory.extract",
        resource_type="note",
        resource_id=note.id,
        user_id=user.id,
        vault_id=note.vault_id,
        details={"created": len(created), "duplicates": dups, "conflicts": conflicts},
    )

    return MemoryExtractionResponse(
        note_id=note.id,
        memories_created=len(created),
        duplicates_skipped=dups,
        conflicts_flagged=conflicts,
        memories=created,
    )


async def list_memories(
    db: AsyncSession,
    user: User,
    vault_id: str | None = None,
    category: str | None = None,
    status: str | None = None,
    project_id: str | None = None,
    is_pinned: bool | None = None,
    min_score: float | None = None,
    query: str | None = None,
) -> list[Memory]:
    stmt = select(Memory).join(Vault, Memory.vault_id == Vault.id).where(Vault.owner_id == user.id)
    if vault_id:
        stmt = stmt.where(Memory.vault_id == vault_id)
    if category:
        stmt = stmt.where(Memory.category == category)
    if status:
        stmt = stmt.where(Memory.status == status)
    if project_id:
        stmt = stmt.where(Memory.project_id == project_id)
    if is_pinned is not None:
        stmt = stmt.where(Memory.is_pinned == is_pinned)
    if min_score is not None:
        stmt = stmt.where(Memory.composite_score >= min_score)

    items = list((await db.execute(stmt.order_by(Memory.composite_score.desc()))).scalars().all())
    if not query or not query.strip():
        return items

    q_toks = content_tokens(query)
    q_lower = query.lower().strip()
    scored: list[tuple[float, Memory]] = []
    for mem in items:
        haystack = f"{mem.title} {mem.content} {' '.join(mem.tags_json or [])}".lower()
        m_toks = content_tokens(haystack)
        if q_lower in haystack:
            rel = 1.0
        elif q_toks:
            rel = len(q_toks & m_toks) / len(q_toks)
        else:
            rel = 0.0
        if rel <= 0:
            continue
        combined = 0.55 * rel + 0.45 * mem.composite_score
        scored.append((combined, mem))
    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [mem for _, mem in scored]


async def get_memory_detail(db: AsyncSession, user: User, memory_id: str) -> MemoryDetailResponse:
    mem = await get_user_memory_or_404(db, memory_id, user)
    sources = list(
        (
            await db.execute(select(MemorySource).where(MemorySource.memory_id == mem.id))
        ).scalars().all()
    )
    reviews = list(
        (
            await db.execute(
                select(MemoryReview)
                .where(MemoryReview.memory_id == mem.id)
                .order_by(MemoryReview.created_at.desc())
            )
        ).scalars().all()
    )
    base_data = MemoryResponse.model_validate(mem).model_dump()
    return MemoryDetailResponse(
        **base_data,
        sources=[MemorySourceResponse.model_validate(s) for s in sources],
        reviews=[MemoryReviewResponse.model_validate(r) for r in reviews],
    )


async def reinforce_memory(db: AsyncSession, user: User, memory_id: str) -> Memory:
    mem = await get_user_memory_or_404(db, memory_id, user)
    now = utc_now()
    mem.access_count += 1
    mem.last_accessed_at = now
    mem.confidence = round(min(1.0, mem.confidence + 0.03), 4)
    if not mem.is_pinned:
        mem.review_after = now + timedelta(days=get_settings().memory_review_days)
    if mem.status == "review_due":
        mem.status = "active"
    _apply_score(mem, relevance=0.5)
    await db.flush()
    await record_audit(
        db,
        action="memory.reinforce",
        resource_type="memory",
        resource_id=mem.id,
        user_id=user.id,
        vault_id=mem.vault_id,
        details={"access_count": mem.access_count, "composite_score": mem.composite_score},
    )
    return mem


async def update_memory(db: AsyncSession, user: User, memory_id: str, updates: dict) -> Memory:
    mem = await get_user_memory_or_404(db, memory_id, user)
    create_new_version = updates.pop("create_new_version", True)
    new_content = updates.get("content")

    # Non-destructive versioning when content changes on an existing memory
    if (
        create_new_version
        and new_content is not None
        and new_content.strip() != mem.content.strip()
    ):
        now = utc_now()
        new_mem = Memory(
            vault_id=mem.vault_id,
            project_id=mem.project_id,
            category=updates.get("category", mem.category),
            title=updates.get("title", mem.title),
            content=new_content,
            summary=updates.get("summary") or new_content[:200],
            status="active",
            importance=updates.get("importance", mem.importance),
            confidence=updates.get("confidence", mem.confidence),
            recency_score=1.0,
            access_count=mem.access_count,
            source_reliability=mem.source_reliability,
            is_pinned=updates.get("is_pinned", mem.is_pinned),
            version=mem.version + 1,
            last_accessed_at=now,
            review_after=(
                None
                if updates.get("is_pinned", mem.is_pinned)
                else now + timedelta(days=get_settings().memory_review_days)
            ),
            tags_json=updates.get("tags_json", list(mem.tags_json or [])),
            metadata_json={"previous_version_id": mem.id},
        )
        _apply_score(new_mem, relevance=0.5)
        db.add(new_mem)
        await db.flush()

        # Copy provenance links to the new version
        old_sources = (
            await db.execute(select(MemorySource).where(MemorySource.memory_id == mem.id))
        ).scalars().all()
        for src in old_sources:
            db.add(
                MemorySource(
                    memory_id=new_mem.id,
                    note_id=src.note_id,
                    chunk_id=src.chunk_id,
                    excerpt=src.excerpt,
                    reliability=src.reliability,
                )
            )

        mem.status = "superseded"
        mem.superseded_by_id = new_mem.id
        # Close stale pending expiration reviews on superseded version
        stale_reviews = (
            await db.execute(
                select(MemoryReview).where(
                    MemoryReview.memory_id == mem.id,
                    MemoryReview.review_type == "expiration",
                    MemoryReview.status == "pending",
                )
            )
        ).scalars().all()
        for rev in stale_reviews:
            rev.status = "resolved"
            rev.resolved_at = now
        await db.flush()
        # Re-run conflict detection on the newly created version
        await _flag_conflicts_for_memory(db, new_mem)
        await record_audit(
            db,
            action="memory.version_created",
            resource_type="memory",
            resource_id=new_mem.id,
            user_id=user.id,
            vault_id=mem.vault_id,
            details={"previous_id": mem.id, "version": new_mem.version},
        )
        return new_mem

    for field, value in updates.items():
        if value is not None:
            setattr(mem, field, value)
    if mem.is_pinned:
        mem.review_after = None
    _apply_score(mem, relevance=0.5)
    await db.flush()
    await record_audit(
        db,
        action="memory.update",
        resource_type="memory",
        resource_id=mem.id,
        user_id=user.id,
        vault_id=mem.vault_id,
    )
    return mem


async def get_memory_history(db: AsyncSession, user: User, memory_id: str) -> list[Memory]:
    mem = await get_user_memory_or_404(db, memory_id, user)
    # Walk backwards via metadata previous_version_id or superseded_by_id links in same vault
    vault_mems = (
        await db.execute(select(Memory).where(Memory.vault_id == mem.vault_id))
    ).scalars().all()
    by_id = {m.id: m for m in vault_mems}
    prev_map = {m.superseded_by_id: m.id for m in vault_mems if m.superseded_by_id}

    root_id = mem.id
    seen = {root_id}
    while root_id in prev_map and prev_map[root_id] not in seen:
        root_id = prev_map[root_id]
        seen.add(root_id)

    chain: list[Memory] = []
    cur_id: str | None = root_id
    visited: set[str] = set()
    while cur_id and cur_id in by_id and cur_id not in visited:
        visited.add(cur_id)
        cur = by_id[cur_id]
        chain.append(cur)
        cur_id = cur.superseded_by_id
    return chain


async def run_decay_and_review_sweep(
    db: AsyncSession, user: User, vault_id: str
) -> MemorySweepResponse:
    """
    Recomputes decay & composite scores across active memories.
    NEVER silently deletes information: pinned memories are protected,
    and stale memories are flagged as `review_due` with a pending MemoryReview.
    """
    await get_user_vault_or_404(db, vault_id, user)
    now = utc_now()
    mems = (
        await db.execute(
            select(Memory).where(
                Memory.vault_id == vault_id,
                Memory.status.in_(["active", "review_due", "conflicted"]),
            )
        )
    ).scalars().all()

    flagged = 0
    protected = 0
    for mem in mems:
        _apply_score(mem, relevance=0.5)
        if mem.is_pinned:
            protected += 1
            if mem.status == "review_due":
                mem.status = "active"
            continue

        if mem.status == "conflicted":
            continue

        review_due = False
        reason = ""
        if mem.review_after is not None:
            ra = mem.review_after
            if ra.tzinfo is None:
                from datetime import UTC

                ra = ra.replace(tzinfo=UTC)
            if now >= ra:
                review_due = True
                reason = "Configured memory review period has elapsed."

        if not review_due and mem.composite_score < 0.35:
            review_due = True
            reason = f"Composite score decayed to {mem.composite_score:.2f} (below 0.35 threshold)."

        if review_due and mem.status != "review_due":
            mem.status = "review_due"
            db.add(
                MemoryReview(
                    memory_id=mem.id,
                    review_type="expiration",
                    status="pending",
                    reason=reason,
                    suggested_action_json={"options": ["keep_active", "archive"]},
                )
            )
            flagged += 1

    await db.flush()
    await record_audit(
        db,
        action="memory.sweep",
        resource_type="vault",
        resource_id=vault_id,
        user_id=user.id,
        vault_id=vault_id,
        details={"evaluated": len(mems), "flagged": flagged, "protected": protected},
    )
    return MemorySweepResponse(
        vault_id=vault_id,
        memories_evaluated=len(mems),
        review_due_flagged=flagged,
        protected_pinned=protected,
    )


async def list_pending_reviews(
    db: AsyncSession, user: User, vault_id: str | None = None
) -> list[MemoryReview]:
    stmt = (
        select(MemoryReview)
        .join(Memory, MemoryReview.memory_id == Memory.id)
        .join(Vault, Memory.vault_id == Vault.id)
        .where(Vault.owner_id == user.id, MemoryReview.status == "pending")
    )
    if vault_id:
        stmt = stmt.where(Memory.vault_id == vault_id)
    return list(
        (await db.execute(stmt.order_by(MemoryReview.created_at.desc()))).scalars().all()
    )


async def resolve_review(
    db: AsyncSession,
    user: User,
    review_id: str,
    payload: MemoryReviewResolveRequest,
) -> MemoryReview:
    result = await db.execute(
        select(MemoryReview, Memory)
        .join(Memory, MemoryReview.memory_id == Memory.id)
        .join(Vault, Memory.vault_id == Vault.id)
        .where(MemoryReview.id == review_id, Vault.owner_id == user.id)
    )
    row = result.first()
    if row is None:
        raise NotFoundError("MemoryReview", review_id)
    review, mem = row
    now = utc_now()
    review.status = payload.status
    review.resolved_at = now

    if payload.action == "archive":
        mem.status = "archived"
    elif payload.action == "keep_active":
        mem.status = "active"
        if not mem.is_pinned:
            mem.review_after = now + timedelta(days=get_settings().memory_review_days)
        mem.last_accessed_at = now
        _apply_score(mem, relevance=0.5)

    await db.flush()
    await record_audit(
        db,
        action="memory.review_resolved",
        resource_type="memory_review",
        resource_id=review.id,
        user_id=user.id,
        vault_id=mem.vault_id,
        details={"status": payload.status, "action": payload.action},
    )
    return review
