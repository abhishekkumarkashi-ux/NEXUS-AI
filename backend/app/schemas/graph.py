from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

EntityType = Literal[
    "concept", "person", "technology", "project", "organization", "event", "topic"
]
RelationType = Literal[
    "RELATED_TO",
    "PART_OF",
    "USES",
    "DEPENDS_ON",
    "IMPLEMENTS",
    "LEARNED_FROM",
    "CONTRADICTS",
    "EXTENDS",
    "APPLIED_TO",
]
RelationshipStatus = Literal["verified", "suggested", "rejected"]


class EntityResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    vault_id: str
    name: str
    normalized_name: str
    entity_type: str
    description: str | None
    aliases_json: list[str]
    mention_count: int
    created_at: datetime
    updated_at: datetime


class RelationshipResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    vault_id: str
    source_entity_id: str
    target_entity_id: str
    relation_type: str
    confidence: float
    status: str
    evidence_excerpt: str
    source_note_id: str | None
    created_at: datetime
    updated_at: datetime


class RelationshipStatusUpdate(BaseModel):
    status: RelationshipStatus


class GraphExtractionResponse(BaseModel):
    note_id: str
    entities_created: int
    entities_updated: int
    relationships_created: int
    relationships_skipped: int


class VaultGraphExtractionResponse(BaseModel):
    vault_id: str
    notes_processed: int
    entities_created: int
    relationships_created: int


class SubgraphResponse(BaseModel):
    vault_id: str
    node_count: int
    edge_count: int
    nodes: list[EntityResponse]
    edges: list[RelationshipResponse]


class RelatedNoteItem(BaseModel):
    note_id: str
    relative_path: str
    title: str
    score: float
    shared_entities: list[str]
    evidence: list[str]


class ShortestPathResponse(BaseModel):
    source_entity_id: str
    target_entity_id: str
    found: bool
    path: list[EntityResponse]
    edges: list[RelationshipResponse]
