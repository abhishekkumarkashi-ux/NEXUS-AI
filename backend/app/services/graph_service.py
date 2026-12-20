from collections import defaultdict

from app.core.exceptions import NotFoundError
from app.engines.graph import (
    build_networkx_graph,
    extract_entities_and_relationships,
    extract_subgraph,
    find_disconnected_entity_ids,
    find_shortest_path,
)
from app.models.core import User, Vault
from app.models.graph import Entity, Relationship
from app.models.knowledge import Note
from app.schemas.graph import (
    EntityResponse,
    GraphExtractionResponse,
    RelatedNoteItem,
    RelationshipResponse,
    ShortestPathResponse,
    SubgraphResponse,
    VaultGraphExtractionResponse,
)
from app.services.auth_service import record_audit
from app.services.workspace_service import get_user_note_or_404, get_user_vault_or_404
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession


async def _load_vault_graph_rows(
    db: AsyncSession, vault_id: str
) -> tuple[list[Entity], list[Relationship]]:
    entities = list(
        (await db.execute(select(Entity).where(Entity.vault_id == vault_id))).scalars().all()
    )
    active_note_ids = set(
        (
            await db.execute(
                select(Note.id).where(Note.vault_id == vault_id, Note.status == "active")
            )
        )
        .scalars()
        .all()
    )
    all_rels = (
        await db.execute(select(Relationship).where(Relationship.vault_id == vault_id))
    ).scalars().all()
    # Exclude edges whose provenance note was soft-deleted
    relationships = [
        r for r in all_rels if r.source_note_id is None or r.source_note_id in active_note_ids
    ]
    return entities, relationships


def _entity_to_dict(e: Entity) -> dict:
    return EntityResponse.model_validate(e).model_dump()


def _rel_to_dict(r: Relationship) -> dict:
    return RelationshipResponse.model_validate(r).model_dump()


async def extract_graph_from_note(
    db: AsyncSession, user: User, note_id: str
) -> GraphExtractionResponse:
    note = await get_user_note_or_404(db, note_id, user)
    extracted = extract_entities_and_relationships(
        note_title=note.title,
        content=note.content,
        tags=list(note.tags_json or []),
    )

    existing_entities = (
        await db.execute(select(Entity).where(Entity.vault_id == note.vault_id))
    ).scalars().all()
    ent_by_key: dict[tuple[str, str], Entity] = {
        (e.normalized_name, e.entity_type): e for e in existing_entities
    }
    ent_by_norm: dict[str, Entity] = {}
    for e in existing_entities:
        ent_by_norm.setdefault(e.normalized_name, e)

    entities_created = 0
    entities_updated = 0
    for cand in extracted.entities:
        key = (cand.normalized_name, cand.entity_type)
        if key in ent_by_key:
            ent = ent_by_key[key]
            ent.mention_count += 1
            if cand.description and not ent.description:
                ent.description = cand.description
            entities_updated += 1
            ent_by_norm.setdefault(ent.normalized_name, ent)
        else:
            ent = Entity(
                vault_id=note.vault_id,
                name=cand.name,
                normalized_name=cand.normalized_name,
                entity_type=cand.entity_type,
                description=cand.description,
                aliases_json=[],
                mention_count=1,
            )
            db.add(ent)
            await db.flush()
            ent_by_key[key] = ent
            ent_by_norm.setdefault(ent.normalized_name, ent)
            entities_created += 1

    existing_rels = (
        await db.execute(select(Relationship).where(Relationship.vault_id == note.vault_id))
    ).scalars().all()
    rel_keys = {
        (r.source_entity_id, r.target_entity_id, r.relation_type, r.source_note_id)
        for r in existing_rels
    }

    rels_created = 0
    rels_skipped = 0
    for r_cand in extracted.relationships:
        src = ent_by_key.get((r_cand.source_norm, r_cand.source_type)) or ent_by_norm.get(
            r_cand.source_norm
        )
        tgt = ent_by_key.get((r_cand.target_norm, r_cand.target_type)) or ent_by_norm.get(
            r_cand.target_norm
        )
        if src is None or tgt is None or src.id == tgt.id:
            rels_skipped += 1
            continue
        rkey = (src.id, tgt.id, r_cand.relation_type, note.id)
        if rkey in rel_keys:
            rels_skipped += 1
            continue
        rel_keys.add(rkey)
        db.add(
            Relationship(
                vault_id=note.vault_id,
                source_entity_id=src.id,
                target_entity_id=tgt.id,
                relation_type=r_cand.relation_type,
                confidence=r_cand.confidence,
                status=r_cand.status,
                evidence_excerpt=r_cand.evidence_excerpt,
                source_note_id=note.id,
            )
        )
        rels_created += 1

    await db.flush()
    await record_audit(
        db,
        action="graph.extract",
        resource_type="note",
        resource_id=note.id,
        user_id=user.id,
        vault_id=note.vault_id,
        details={"entities_created": entities_created, "relationships_created": rels_created},
    )
    return GraphExtractionResponse(
        note_id=note.id,
        entities_created=entities_created,
        entities_updated=entities_updated,
        relationships_created=rels_created,
        relationships_skipped=rels_skipped,
    )


async def extract_graph_for_vault(
    db: AsyncSession, user: User, vault_id: str
) -> VaultGraphExtractionResponse:
    await get_user_vault_or_404(db, vault_id, user)
    notes = (
        await db.execute(
            select(Note).where(Note.vault_id == vault_id, Note.status == "active")
        )
    ).scalars().all()

    total_ent = 0
    total_rel = 0
    for note in notes:
        res = await extract_graph_from_note(db, user, note.id)
        total_ent += res.entities_created
        total_rel += res.relationships_created
    return VaultGraphExtractionResponse(
        vault_id=vault_id,
        notes_processed=len(notes),
        entities_created=total_ent,
        relationships_created=total_rel,
    )


async def list_entities(
    db: AsyncSession,
    user: User,
    vault_id: str | None = None,
    entity_type: str | None = None,
    query: str | None = None,
) -> list[Entity]:
    stmt = select(Entity).join(Vault, Entity.vault_id == Vault.id).where(Vault.owner_id == user.id)
    if vault_id:
        stmt = stmt.where(Entity.vault_id == vault_id)
    if entity_type:
        stmt = stmt.where(Entity.entity_type == entity_type)
    if query and query.strip():
        q = f"%{query.strip().lower()}%"
        stmt = stmt.where(Entity.normalized_name.like(q))
    return list(
        (await db.execute(stmt.order_by(Entity.mention_count.desc()))).scalars().all()
    )


async def list_relationships(
    db: AsyncSession,
    user: User,
    vault_id: str | None = None,
    relation_type: str | None = None,
    status: str | None = None,
    entity_id: str | None = None,
) -> list[Relationship]:
    stmt = (
        select(Relationship)
        .join(Vault, Relationship.vault_id == Vault.id)
        .where(Vault.owner_id == user.id)
    )
    if vault_id:
        stmt = stmt.where(Relationship.vault_id == vault_id)
    if relation_type:
        stmt = stmt.where(Relationship.relation_type == relation_type)
    if status:
        stmt = stmt.where(Relationship.status == status)
    if entity_id:
        stmt = stmt.where(
            or_(
                Relationship.source_entity_id == entity_id,
                Relationship.target_entity_id == entity_id,
            )
        )
    rels = list(
        (await db.execute(stmt.order_by(Relationship.confidence.desc()))).scalars().all()
    )
    if not rels:
        return []
    note_ids = {r.source_note_id for r in rels if r.source_note_id}
    if not note_ids:
        return rels
    active_ids = set(
        (
            await db.execute(
                select(Note.id).where(Note.id.in_(note_ids), Note.status == "active")
            )
        )
        .scalars()
        .all()
    )
    return [r for r in rels if r.source_note_id is None or r.source_note_id in active_ids]


async def update_relationship_status(
    db: AsyncSession, user: User, relationship_id: str, new_status: str
) -> Relationship:
    result = await db.execute(
        select(Relationship)
        .join(Vault, Relationship.vault_id == Vault.id)
        .where(Relationship.id == relationship_id, Vault.owner_id == user.id)
    )
    rel = result.scalar_one_or_none()
    if rel is None:
        raise NotFoundError("Relationship", relationship_id)
    rel.status = new_status
    await db.flush()
    await record_audit(
        db,
        action="graph.relationship_status",
        resource_type="relationship",
        resource_id=rel.id,
        user_id=user.id,
        vault_id=rel.vault_id,
        details={"status": new_status},
    )
    return rel


async def get_subgraph(
    db: AsyncSession,
    user: User,
    vault_id: str,
    entity_id: str | None = None,
    depth: int = 2,
    limit: int = 100,
) -> SubgraphResponse:
    await get_user_vault_or_404(db, vault_id, user)
    entities, relationships = await _load_vault_graph_rows(db, vault_id)
    graph = build_networkx_graph(
        [_entity_to_dict(e) for e in entities],
        [_rel_to_dict(r) for r in relationships],
    )
    nodes, edges = extract_subgraph(graph, center_entity_id=entity_id, depth=depth, limit=limit)
    return SubgraphResponse(
        vault_id=vault_id,
        node_count=len(nodes),
        edge_count=len(edges),
        nodes=[EntityResponse(**n) for n in nodes],
        edges=[RelationshipResponse(**e) for e in edges],
    )


async def get_shortest_path_between(
    db: AsyncSession,
    user: User,
    vault_id: str,
    source_entity_id: str,
    target_entity_id: str,
) -> ShortestPathResponse:
    await get_user_vault_or_404(db, vault_id, user)
    entities, relationships = await _load_vault_graph_rows(db, vault_id)
    ent_map = {e.id: EntityResponse.model_validate(e) for e in entities}
    graph = build_networkx_graph(
        [e.model_dump() for e in ent_map.values()],
        [_rel_to_dict(r) for r in relationships],
    )
    path_ids = find_shortest_path(graph, source_entity_id, target_entity_id)
    if not path_ids:
        return ShortestPathResponse(
            source_entity_id=source_entity_id,
            target_entity_id=target_entity_id,
            found=False,
            path=[],
            edges=[],
        )

    path_edges: list[RelationshipResponse] = []
    undir_edges = [
        r for r in relationships if r.status != "rejected"
    ]
    for i in range(len(path_ids) - 1):
        u, v = path_ids[i], path_ids[i + 1]
        for rel in undir_edges:
            if (rel.source_entity_id == u and rel.target_entity_id == v) or (
                rel.source_entity_id == v and rel.target_entity_id == u
            ):
                path_edges.append(RelationshipResponse.model_validate(rel))
                break

    return ShortestPathResponse(
        source_entity_id=source_entity_id,
        target_entity_id=target_entity_id,
        found=True,
        path=[ent_map[nid] for nid in path_ids if nid in ent_map],
        edges=path_edges,
    )


async def get_related_notes(
    db: AsyncSession, user: User, note_id: str, limit: int = 10
) -> list[RelatedNoteItem]:
    note = await get_user_note_or_404(db, note_id, user)
    entities, relationships = await _load_vault_graph_rows(db, note.vault_id)
    ent_by_id = {e.id: e for e in entities}

    active_rels = [r for r in relationships if r.status != "rejected"]
    seed_entities: set[str] = set()
    for rel in active_rels:
        if rel.source_note_id == note.id:
            seed_entities.add(rel.source_entity_id)
            seed_entities.add(rel.target_entity_id)

    if not seed_entities:
        return []

    note_scores: dict[str, float] = defaultdict(float)
    note_entities: dict[str, set[str]] = defaultdict(set)
    note_evidence: dict[str, list[str]] = defaultdict(list)

    for rel in active_rels:
        if not rel.source_note_id or rel.source_note_id == note.id:
            continue
        shared = seed_entities & {rel.source_entity_id, rel.target_entity_id}
        if not shared:
            continue
        note_scores[rel.source_note_id] += rel.confidence
        for eid in shared:
            if eid in ent_by_id:
                note_entities[rel.source_note_id].add(ent_by_id[eid].name)
        if rel.evidence_excerpt and len(note_evidence[rel.source_note_id]) < 3:
            note_evidence[rel.source_note_id].append(rel.evidence_excerpt)

    if not note_scores:
        return []

    other_notes = (
        await db.execute(
            select(Note).where(
                Note.vault_id == note.vault_id,
                Note.id.in_(list(note_scores.keys())),
                Note.status == "active",
            )
        )
    ).scalars().all()
    notes_by_id = {n.id: n for n in other_notes}

    ranked = sorted(
        [(nid, sc) for nid, sc in note_scores.items() if nid in notes_by_id],
        key=lambda pair: pair[1],
        reverse=True,
    )[:limit]

    return [
        RelatedNoteItem(
            note_id=nid,
            relative_path=notes_by_id[nid].relative_path,
            title=notes_by_id[nid].title,
            score=round(sc, 3),
            shared_entities=sorted(note_entities[nid]),
            evidence=note_evidence[nid],
        )
        for nid, sc in ranked
    ]


async def get_disconnected_entities(
    db: AsyncSession, user: User, vault_id: str
) -> list[Entity]:
    await get_user_vault_or_404(db, vault_id, user)
    entities, relationships = await _load_vault_graph_rows(db, vault_id)
    ent_map = {e.id: e for e in entities}
    graph = build_networkx_graph(
        [_entity_to_dict(e) for e in entities],
        [_rel_to_dict(r) for r in relationships],
    )
    return [ent_map[eid] for eid in find_disconnected_entity_ids(graph) if eid in ent_map]
