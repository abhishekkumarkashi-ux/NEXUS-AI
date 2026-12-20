import re
from datetime import UTC, datetime, timedelta
from hashlib import sha1

from app.core.exceptions import ConflictError, NotFoundError
from app.db.base import utc_now
from app.engines.memory import (
    content_tokens,
    detect_memory_conflict,
    find_overlapping_memory_pairs,
    jaccard_similarity,
)
from app.models.core import AuditLog, User, Vault
from app.models.graph import Entity
from app.models.knowledge import Note, NoteVersion
from app.models.memory import Memory, MemoryReview
from app.models.workspace import Project
from app.schemas.intelligence import (
    ConsolidationProposalItem,
    ContradictionItem,
    ContradictionResolveRequest,
    CrossProjectMatchItem,
    EvolutionEntry,
    KnowledgeGapItem,
    KnowledgeHealthReport,
    RecommendationItem,
    TemporalEvolutionResponse,
)
from app.services.auth_service import record_audit
from app.services.workspace_service import get_user_vault_or_404
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession


def _stable_id(prefix: str, key: str) -> str:
    return f"{prefix}_{sha1(key.encode('utf-8')).hexdigest()[:12]}"


def _to_utc(dt: datetime | None) -> datetime:
    if dt is None:
        return datetime.now(UTC)
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


async def _get_dismissed_rec_ids(db: AsyncSession, vault_id: str) -> set[str]:
    logs = (
        await db.execute(
            select(AuditLog).where(
                AuditLog.vault_id == vault_id,
                AuditLog.action == "intelligence.recommendation_dismissed",
            )
        )
    ).scalars().all()
    return {str(log.resource_id) for log in logs if log.resource_id}


async def detect_knowledge_gaps(
    db: AsyncSession, user: User, vault_id: str
) -> list[KnowledgeGapItem]:
    await get_user_vault_or_404(db, vault_id, user)
    notes = list(
        (
            await db.execute(
                select(Note).where(Note.vault_id == vault_id, Note.status == "active")
            )
        ).scalars().all()
    )
    existing_titles = {n.title.strip().lower() for n in notes}
    existing_stems = {
        n.relative_path.rsplit("/", 1)[-1].removesuffix(".md").strip().lower()
        for n in notes
    }
    known_names = existing_titles | existing_stems

    gaps: list[KnowledgeGapItem] = []

    # 1. Missing targets referenced by Obsidian [[wikilinks]]
    missing_links: dict[str, list[Note]] = {}
    for note in notes:
        fm = note.frontmatter_json or {}
        links = fm.get("_wikilinks", [])
        if isinstance(links, list):
            for raw_link in links:
                link = str(raw_link).strip()
                if link and link.lower() not in known_names:
                    missing_links.setdefault(link, []).append(note)

    for link, citing_notes in sorted(missing_links.items(), key=lambda kv: len(kv[1]), reverse=True):
        gaps.append(
            KnowledgeGapItem(
                gap_id=_stable_id("gap_link", link.lower()),
                gap_type="missing_linked_note",
                topic=link,
                explanation=(
                    f"'{link}' is referenced via [[wikilink]] in {len(citing_notes)} note(s) "
                    "but has no corresponding note in this vault."
                ),
                evidence=[f"Linked from '{n.relative_path}'" for n in citing_notes[:5]],
                source_note_ids=[n.id for n in citing_notes[:5]],
                suggested_action=f"Create a dedicated note titled '{link}.md' explaining this concept.",
            )
        )

    # 2. Frequently mentioned graph entities without a dedicated note
    entities = (
        await db.execute(
            select(Entity).where(Entity.vault_id == vault_id, Entity.mention_count >= 2)
        )
    ).scalars().all()
    for ent in entities:
        if ent.normalized_name not in known_names and ent.name.lower() not in known_names:
            gaps.append(
                KnowledgeGapItem(
                    gap_id=_stable_id("gap_ent", ent.normalized_name),
                    gap_type="underexplained_entity",
                    topic=ent.name,
                    explanation=(
                        f"Entity '{ent.name}' ({ent.entity_type}) appears {ent.mention_count} times "
                        "without a dedicated explanatory note."
                    ),
                    evidence=[f"Mentioned {ent.mention_count} time(s) in the knowledge graph"],
                    suggested_action=f"Add a concept note summarizing '{ent.name}' and its prerequisites.",
                )
            )

    # 3. Stub / unfinished notes
    marker_re = re.compile(r"\b(todo|tbd|fixme)\b|wip:", re.IGNORECASE)
    for note in notes:
        found_markers = sorted({m.group(0).lower().rstrip(":") for m in marker_re.finditer(note.content)})
        if note.word_count < 25 or found_markers:
            reasons = []
            if note.word_count < 25:
                reasons.append(f"only {note.word_count} word(s)")
            if found_markers:
                reasons.append(f"contains unfinished marker(s): {', '.join(found_markers)}")
            gaps.append(
                KnowledgeGapItem(
                    gap_id=_stable_id("gap_stub", note.id),
                    gap_type="unfinished_note",
                    topic=note.title,
                    explanation=f"Note '{note.title}' appears incomplete ({'; '.join(reasons)}).",
                    evidence=[f"Source: {note.relative_path} ({note.word_count} words)"],
                    source_note_ids=[note.id],
                    suggested_action=f"Expand '{note.title}' or resolve its pending TODO/TBD items.",
                )
            )

    return gaps


async def detect_contradictions(
    db: AsyncSession, user: User, vault_id: str
) -> list[ContradictionItem]:
    await get_user_vault_or_404(db, vault_id, user)
    memories = list(
        (
            await db.execute(
                select(Memory).where(
                    Memory.vault_id == vault_id,
                    Memory.status.in_(["active", "review_due", "conflicted"]),
                )
            )
        ).scalars().all()
    )
    by_id = {m.id: m for m in memories}

    # Index pending conflict reviews so users can resolve directly by review_id
    pending_reviews = (
        await db.execute(
            select(MemoryReview)
            .join(Memory, MemoryReview.memory_id == Memory.id)
            .where(
                Memory.vault_id == vault_id,
                MemoryReview.review_type == "conflict",
                MemoryReview.status == "pending",
            )
        )
    ).scalars().all()
    review_map: dict[tuple[str, str], str] = {}
    for rev in pending_reviews:
        other_id = str((rev.suggested_action_json or {}).get("conflicting_memory_id", ""))
        if other_id:
            pair = tuple(sorted((rev.memory_id, other_id)))
            review_map[(pair[0], pair[1])] = rev.id

    seen_pairs: set[tuple[str, str]] = set()
    items: list[ContradictionItem] = []

    for i in range(len(memories)):
        for j in range(i + 1, len(memories)):
            a, b = memories[i], memories[j]
            pair_key = tuple(sorted((a.id, b.id)))
            if (pair_key[0], pair_key[1]) in seen_pairs:
                continue
            match = detect_memory_conflict(a.title, a.content, b.title, b.content)
            if match is None:
                continue
            seen_pairs.add((pair_key[0], pair_key[1]))
            dt_a, dt_b = _to_utc(a.updated_at), _to_utc(b.updated_at)
            newer = a if dt_a >= dt_b else b
            items.append(
                ContradictionItem(
                    review_id=review_map.get((pair_key[0], pair_key[1])),
                    memory_a_id=a.id,
                    memory_a_title=a.title,
                    memory_a_date=dt_a,
                    evidence_a=match.evidence_a,
                    memory_b_id=b.id,
                    memory_b_title=b.title,
                    memory_b_date=dt_b,
                    evidence_b=match.evidence_b,
                    reason=match.reason,
                    similarity=match.similarity,
                    newer_memory_id=newer.id,
                    explanation=(
                        f"'{a.title}' and '{b.title}' contain conflicting guidance. "
                        f"'{newer.title}' is more recent ({_to_utc(newer.updated_at).date()}). "
                        "Review both pieces of evidence and choose which to keep."
                    ),
                )
            )

    # Also include any pending review rows whose partner wasn't caught pairwise
    for rev in pending_reviews:
        other_id = str((rev.suggested_action_json or {}).get("conflicting_memory_id", ""))
        pair_key = tuple(sorted((rev.memory_id, other_id)))
        if (pair_key[0], pair_key[1]) in seen_pairs:
            continue
        if rev.memory_id in by_id and other_id in by_id:
            a, b = by_id[rev.memory_id], by_id[other_id]
            dt_a, dt_b = _to_utc(a.updated_at), _to_utc(b.updated_at)
            newer = a if dt_a >= dt_b else b
            items.append(
                ContradictionItem(
                    review_id=rev.id,
                    memory_a_id=a.id,
                    memory_a_title=a.title,
                    memory_a_date=dt_a,
                    evidence_a=a.content[:240],
                    memory_b_id=b.id,
                    memory_b_title=b.title,
                    memory_b_date=dt_b,
                    evidence_b=b.content[:240],
                    reason=rev.reason,
                    similarity=float((rev.suggested_action_json or {}).get("similarity", 0.0)),
                    newer_memory_id=newer.id,
                    explanation="Flagged memory conflict awaiting user resolution.",
                )
            )

    return items


async def resolve_contradiction(
    db: AsyncSession,
    user: User,
    review_id: str,
    payload: ContradictionResolveRequest,
) -> dict:
    row = (
        await db.execute(
            select(MemoryReview, Memory)
            .join(Memory, MemoryReview.memory_id == Memory.id)
            .join(Vault, Memory.vault_id == Vault.id)
            .where(
                MemoryReview.id == review_id,
                MemoryReview.review_type == "conflict",
                Vault.owner_id == user.id,
            )
        )
    ).first()
    if row is None:
        raise NotFoundError("Conflict MemoryReview", review_id)
    rev, mem_a = row
    if rev.status != "pending":
        raise ConflictError(f"Contradiction review is already {rev.status}")
    other_id = str((rev.suggested_action_json or {}).get("conflicting_memory_id", ""))
    mem_b = (
        (
            await db.execute(
                select(Memory).where(Memory.id == other_id, Memory.vault_id == mem_a.vault_id)
            )
        ).scalar_one_or_none()
        if other_id
        else None
    )

    rev.status = "dismissed" if payload.resolution == "dismiss" else "resolved"
    rev.resolved_at = utc_now()

    if payload.resolution == "keep_a":
        mem_a.status = "active"
        if mem_b is not None:
            mem_b.status = "archived"
    elif payload.resolution == "keep_b":
        mem_a.status = "archived"
        if mem_b is not None:
            mem_b.status = "active"
    else:
        # keep_both or dismiss: clear conflicted status only if no OTHER pending conflicts reference them
        mem_a.status = "active"
        if mem_b is not None:
            mem_b.status = "active"

    # Re-check if either still-active memory participates in another pending conflict review
    other_pending = (
        await db.execute(
            select(MemoryReview)
            .join(Memory, MemoryReview.memory_id == Memory.id)
            .where(
                Memory.vault_id == mem_a.vault_id,
                MemoryReview.review_type == "conflict",
                MemoryReview.status == "pending",
                MemoryReview.id != rev.id,
            )
        )
    ).scalars().all()
    for p in other_pending:
        partner_id = str((p.suggested_action_json or {}).get("conflicting_memory_id", ""))
        for candidate in (mem_a, mem_b):
            if candidate and candidate.status == "active" and candidate.id in (p.memory_id, partner_id):
                candidate.status = "conflicted"

    await db.flush()
    await record_audit(
        db,
        action="intelligence.contradiction_resolved",
        resource_type="memory_review",
        resource_id=rev.id,
        user_id=user.id,
        vault_id=mem_a.vault_id,
        details={"resolution": payload.resolution},
    )
    return {
        "review_id": rev.id,
        "status": rev.status,
        "resolution": payload.resolution,
        "memory_a_status": mem_a.status,
        "memory_b_status": mem_b.status if mem_b else None,
    }


async def find_consolidations(
    db: AsyncSession, user: User, vault_id: str, min_similarity: float = 0.45
) -> list[ConsolidationProposalItem]:
    await get_user_vault_or_404(db, vault_id, user)
    proposals: list[ConsolidationProposalItem] = []

    # 1. Overlapping notes
    notes = list(
        (
            await db.execute(
                select(Note).where(Note.vault_id == vault_id, Note.status == "active")
            )
        ).scalars().all()
    )
    note_tokens = [(n, content_tokens(f"{n.title} {n.content}")) for n in notes]
    for i in range(len(note_tokens)):
        n_a, t_a = note_tokens[i]
        for j in range(i + 1, len(note_tokens)):
            n_b, t_b = note_tokens[j]
            sim = jaccard_similarity(t_a, t_b)
            if sim >= min_similarity:
                proposals.append(
                    ConsolidationProposalItem(
                        proposal_id=_stable_id("cons_n", f"{n_a.id}:{n_b.id}"),
                        target_type="notes",
                        item_ids=[n_a.id, n_b.id],
                        titles=[n_a.title, n_b.title],
                        similarity=round(sim, 4),
                        explanation=(
                            f"Notes '{n_a.title}' and '{n_b.title}' share {sim:.0%} token overlap "
                            "and may benefit from consolidation into a single canonical note."
                        ),
                        evidence=[
                            f"{n_a.relative_path} ({n_a.word_count} words)",
                            f"{n_b.relative_path} ({n_b.word_count} words)",
                        ],
                        proposed_title=f"{n_a.title} (Consolidated)",
                        proposed_action=(
                            "Create a merged concept note referencing both original sources "
                            "without deleting originals."
                        ),
                        requires_approval=True,
                    )
                )

    # 2. Overlapping memories
    memories = list(
        (
            await db.execute(
                select(Memory).where(
                    Memory.vault_id == vault_id,
                    Memory.status.in_(["active", "review_due"]),
                )
            )
        ).scalars().all()
    )
    mem_by_id = {m.id: m for m in memories}
    mem_pairs = find_overlapping_memory_pairs(
        [(m.id, m.category, m.title, m.content) for m in memories],
        min_similarity=max(0.50, min_similarity),
    )
    for id_a, id_b, sim in mem_pairs:
        m_a, m_b = mem_by_id[id_a], mem_by_id[id_b]
        proposals.append(
            ConsolidationProposalItem(
                proposal_id=_stable_id("cons_m", f"{id_a}:{id_b}"),
                target_type="memories",
                item_ids=[id_a, id_b],
                titles=[m_a.title, m_b.title],
                similarity=sim,
                explanation=(
                    f"Memories '{m_a.title}' and '{m_b.title}' ({m_a.category}) "
                    f"overlap strongly ({sim:.0%})."
                ),
                evidence=[m_a.content[:180], m_b.content[:180]],
                proposed_title=m_a.title,
                proposed_action="Consolidate into a new version preserving provenance from both memories.",
                requires_approval=True,
            )
        )

    proposals.sort(key=lambda p: p.similarity, reverse=True)
    return proposals


async def get_temporal_evolution(
    db: AsyncSession, user: User, vault_id: str, stale_days: int = 90
) -> TemporalEvolutionResponse:
    await get_user_vault_or_404(db, vault_id, user)
    cutoff = utc_now() - timedelta(days=stale_days)

    notes = list(
        (
            await db.execute(
                select(Note).where(Note.vault_id == vault_id, Note.status == "active")
            )
        ).scalars().all()
    )
    ver_counts_rows = (
        await db.execute(
            select(NoteVersion.note_id, func.count(NoteVersion.id))
            .join(Note, NoteVersion.note_id == Note.id)
            .where(Note.vault_id == vault_id)
            .group_by(NoteVersion.note_id)
        )
    ).all()
    ver_counts = dict(ver_counts_rows)

    entries: list[EvolutionEntry] = []
    outdated_notes = 0
    for n in notes:
        upd = _to_utc(n.updated_at)
        is_stale = upd < cutoff
        if is_stale:
            outdated_notes += 1
        vc = int(ver_counts.get(n.id, 1))
        entries.append(
            EvolutionEntry(
                item_type="note",
                item_id=n.id,
                title=n.title,
                version_count=vc,
                last_updated=upd,
                is_outdated=is_stale,
                summary=f"{vc} recorded version(s); last updated {upd.date()}.",
            )
        )

    memories = list(
        (
            await db.execute(
                select(Memory).where(
                    Memory.vault_id == vault_id,
                    Memory.status.notin_(["archived", "superseded"]),
                )
            )
        ).scalars().all()
    )
    outdated_mems = 0
    for m in memories:
        upd = _to_utc(m.updated_at)
        is_stale = (m.status == "review_due") or (not m.is_pinned and upd < cutoff)
        if is_stale:
            outdated_mems += 1
        entries.append(
            EvolutionEntry(
                item_type="memory",
                item_id=m.id,
                title=m.title,
                version_count=m.version,
                last_updated=upd,
                is_outdated=is_stale,
                summary=f"Memory v{m.version} ({m.category}, status={m.status}).",
            )
        )

    entries.sort(key=lambda e: e.last_updated, reverse=True)
    return TemporalEvolutionResponse(
        vault_id=vault_id,
        stale_days_threshold=stale_days,
        outdated_notes_count=outdated_notes,
        outdated_memories_count=outdated_mems,
        entries=entries,
    )


async def find_cross_project_reuse(
    db: AsyncSession, user: User, vault_id: str, min_similarity: float = 0.20
) -> list[CrossProjectMatchItem]:
    await get_user_vault_or_404(db, vault_id, user)
    projects = list(
        (await db.execute(select(Project).where(Project.vault_id == vault_id))).scalars().all()
    )
    if len(projects) < 2:
        return []

    project_mems = list(
        (
            await db.execute(
                select(Memory).where(
                    Memory.vault_id == vault_id,
                    Memory.project_id.is_not(None),
                    Memory.status.in_(["active", "review_due"]),
                )
            )
        ).scalars().all()
    )
    proj_by_id = {p.id: p for p in projects}
    proj_tokens = {
        p.id: content_tokens(
            f"{p.name} {p.description or ''} {' '.join(p.objectives_json or [])} "
            f"{' '.join(p.blockers_json or [])}"
        )
        for p in projects
    }

    matches: list[CrossProjectMatchItem] = []

    for mem in project_mems:
        src = proj_by_id.get(mem.project_id or "")
        if src is None:
            continue
        m_toks = content_tokens(f"{mem.title} {mem.content}")
        for tgt in projects:
            if tgt.id == src.id:
                continue
            sim = jaccard_similarity(m_toks, proj_tokens[tgt.id])
            if sim >= min_similarity:
                matches.append(
                    CrossProjectMatchItem(
                        source_project_id=src.id,
                        source_project_name=src.name,
                        target_project_id=tgt.id,
                        target_project_name=tgt.name,
                        reusable_type="project_memory",
                        title=mem.title,
                        evidence=mem.content[:220],
                        similarity=round(sim, 4),
                        explanation=(
                            f"Memory '{mem.title}' from project '{src.name}' matches objectives/context "
                            f"of '{tgt.name}' (overlap={sim:.0%})."
                        ),
                    )
                )

    for src in projects:
        for dec in src.decisions_json or []:
            dec_text = str(dec)
            d_toks = content_tokens(dec_text)
            for tgt in projects:
                if tgt.id == src.id:
                    continue
                sim = jaccard_similarity(d_toks, proj_tokens[tgt.id])
                if sim >= min_similarity:
                    matches.append(
                        CrossProjectMatchItem(
                            source_project_id=src.id,
                            source_project_name=src.name,
                            target_project_id=tgt.id,
                            target_project_name=tgt.name,
                            reusable_type="decision",
                            title=str(dec.get("title", "Prior Decision")) if isinstance(dec, dict) else "Prior Decision",
                            evidence=dec_text[:220],
                            similarity=round(sim, 4),
                            explanation=(
                                f"Technical decision from '{src.name}' may be reusable in '{tgt.name}'."
                            ),
                        )
                    )

    matches.sort(key=lambda m: m.similarity, reverse=True)
    return matches


async def get_recommendations(
    db: AsyncSession, user: User, vault_id: str, include_dismissed: bool = False
) -> list[RecommendationItem]:
    await get_user_vault_or_404(db, vault_id, user)
    dismissed = set() if include_dismissed else await _get_dismissed_rec_ids(db, vault_id)
    recs: list[RecommendationItem] = []

    notes = list(
        (
            await db.execute(
                select(Note).where(Note.vault_id == vault_id, Note.status == "active")
            )
        ).scalars().all()
    )

    for n in notes:
        if n.last_indexed_at is None:
            rid = _stable_id("rec_idx", n.id)
            if rid not in dismissed:
                recs.append(
                    RecommendationItem(
                        rec_id=rid,
                        rec_type="index_note",
                        priority="medium",
                        title=f"Index '{n.title}'",
                        explanation="This note has not been chunked and embedded for hybrid search yet.",
                        evidence=[f"Path: {n.relative_path}"],
                        related_id=n.id,
                    )
                )

    gaps = await detect_knowledge_gaps(db, user, vault_id)
    for gap in gaps[:5]:
        rid = _stable_id("rec_gap", gap.gap_id)
        if rid not in dismissed:
            recs.append(
                RecommendationItem(
                    rec_id=rid,
                    rec_type="finish_stub" if gap.gap_type == "unfinished_note" else "fill_gap",
                    priority="medium" if gap.gap_type == "missing_linked_note" else "low",
                    title=f"Address gap: {gap.topic}",
                    explanation=gap.explanation,
                    evidence=gap.evidence,
                    related_id=gap.source_note_ids[0] if gap.source_note_ids else None,
                )
            )

    contradictions = await detect_contradictions(db, user, vault_id)
    for c in contradictions[:5]:
        rid = _stable_id("rec_conf", f"{c.memory_a_id}:{c.memory_b_id}")
        if rid not in dismissed:
            recs.append(
                RecommendationItem(
                    rec_id=rid,
                    rec_type="resolve_conflict",
                    priority="high",
                    title=f"Resolve conflict: {c.memory_a_title}",
                    explanation=c.explanation,
                    evidence=[c.evidence_a, c.evidence_b],
                    related_id=c.review_id,
                )
            )

    reuse = await find_cross_project_reuse(db, user, vault_id)
    for item in reuse[:3]:
        rid = _stable_id("rec_reuse", f"{item.source_project_id}:{item.target_project_id}:{item.title}")
        if rid not in dismissed:
            recs.append(
                RecommendationItem(
                    rec_id=rid,
                    rec_type="reuse_decision",
                    priority="medium",
                    title=f"Reuse '{item.title}' in {item.target_project_name}",
                    explanation=item.explanation,
                    evidence=[item.evidence],
                    related_id=item.target_project_id,
                )
            )

    priority_order = {"high": 0, "medium": 1, "low": 2}
    recs.sort(key=lambda r: priority_order.get(r.priority, 3))
    return recs


async def dismiss_recommendation(
    db: AsyncSession, user: User, vault_id: str, rec_id: str, reason: str | None = None
) -> dict:
    await get_user_vault_or_404(db, vault_id, user)
    await record_audit(
        db,
        action="intelligence.recommendation_dismissed",
        resource_type="recommendation",
        resource_id=rec_id,
        user_id=user.id,
        vault_id=vault_id,
        details={"reason": reason or "Dismissed by user"},
    )
    return {"rec_id": rec_id, "status": "dismissed"}


async def get_health_report(
    db: AsyncSession, user: User, vault_id: str, stale_days: int = 90
) -> KnowledgeHealthReport:
    await get_user_vault_or_404(db, vault_id, user)
    active_notes = (
        await db.execute(
            select(func.count(Note.id)).where(Note.vault_id == vault_id, Note.status == "active")
        )
    ).scalar_one()
    total_memories = (
        await db.execute(
            select(func.count(Memory.id)).where(
                Memory.vault_id == vault_id, Memory.status != "archived"
            )
        )
    ).scalar_one()

    gaps = await detect_knowledge_gaps(db, user, vault_id)
    contradictions = await detect_contradictions(db, user, vault_id)
    consolidations = await find_consolidations(db, user, vault_id)
    evolution = await get_temporal_evolution(db, user, vault_id, stale_days=stale_days)
    cross_project = await find_cross_project_reuse(db, user, vault_id)
    recommendations = await get_recommendations(db, user, vault_id)

    penalty = (
        len(contradictions) * 10
        + len(gaps) * 4
        + len(consolidations) * 5
        + evolution.outdated_notes_count * 3
    )
    score = max(0, min(100, 100 - penalty))

    return KnowledgeHealthReport(
        vault_id=vault_id,
        health_score=score,
        active_notes=int(active_notes or 0),
        total_memories=int(total_memories or 0),
        gaps_count=len(gaps),
        contradictions_count=len(contradictions),
        consolidations_count=len(consolidations),
        outdated_notes_count=evolution.outdated_notes_count,
        cross_project_count=len(cross_project),
        recommendations_count=len(recommendations),
        details={
            "outdated_memories_count": evolution.outdated_memories_count,
            "stale_days_threshold": stale_days,
        },
    )
