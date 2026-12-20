from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.core import User
from app.models.graph import Entity, Relationship
from app.schemas.graph import (
    EntityResponse,
    EntityType,
    GraphExtractionResponse,
    RelatedNoteItem,
    RelationshipResponse,
    RelationshipStatus,
    RelationshipStatusUpdate,
    RelationType,
    ShortestPathResponse,
    SubgraphResponse,
    VaultGraphExtractionResponse,
)
from app.services import graph_service

router = APIRouter(prefix="/graph", tags=["Knowledge Graph"])


@router.get("/entities", response_model=list[EntityResponse])
async def list_entities(
    vault_id: str | None = None,
    entity_type: EntityType | None = None,
    query: str | None = Query(default=None, max_length=200),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[Entity]:
    return await graph_service.list_entities(
        db, current_user, vault_id=vault_id, entity_type=entity_type, query=query
    )


@router.get("/relationships", response_model=list[RelationshipResponse])
async def list_relationships(
    vault_id: str | None = None,
    relation_type: RelationType | None = None,
    status_filter: RelationshipStatus | None = None,
    entity_id: str | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[Relationship]:
    return await graph_service.list_relationships(
        db,
        current_user,
        vault_id=vault_id,
        relation_type=relation_type,
        status=status_filter,
        entity_id=entity_id,
    )


@router.patch("/relationships/{relationship_id}", response_model=RelationshipResponse)
async def update_relationship_status(
    relationship_id: str,
    payload: RelationshipStatusUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Relationship:
    return await graph_service.update_relationship_status(
        db, current_user, relationship_id, payload.status
    )


@router.post("/extract/{note_id}", response_model=GraphExtractionResponse)
async def extract_from_note(
    note_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> GraphExtractionResponse:
    return await graph_service.extract_graph_from_note(db, current_user, note_id)


@router.post("/extract-vault/{vault_id}", response_model=VaultGraphExtractionResponse)
async def extract_for_vault(
    vault_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> VaultGraphExtractionResponse:
    return await graph_service.extract_graph_for_vault(db, current_user, vault_id)


@router.get("/subgraph", response_model=SubgraphResponse)
async def get_subgraph(
    vault_id: str,
    entity_id: str | None = None,
    depth: int = Query(default=2, ge=1, le=5),
    limit: int = Query(default=100, ge=1, le=500),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> SubgraphResponse:
    return await graph_service.get_subgraph(
        db, current_user, vault_id=vault_id, entity_id=entity_id, depth=depth, limit=limit
    )


@router.get("/path", response_model=ShortestPathResponse)
async def get_shortest_path(
    vault_id: str,
    source_entity_id: str,
    target_entity_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ShortestPathResponse:
    return await graph_service.get_shortest_path_between(
        db, current_user, vault_id, source_entity_id, target_entity_id
    )


@router.get("/related-notes/{note_id}", response_model=list[RelatedNoteItem])
async def get_related_notes(
    note_id: str,
    limit: int = Query(default=10, ge=1, le=50),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[RelatedNoteItem]:
    return await graph_service.get_related_notes(db, current_user, note_id, limit=limit)


@router.get("/disconnected/{vault_id}", response_model=list[EntityResponse])
async def get_disconnected(
    vault_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[Entity]:
    return await graph_service.get_disconnected_entities(db, current_user, vault_id)
