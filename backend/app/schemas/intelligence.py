from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class KnowledgeGapItem(BaseModel):
    gap_id: str
    gap_type: Literal["missing_linked_note", "underexplained_entity", "unfinished_note"]
    topic: str
    explanation: str
    evidence: list[str]
    source_note_ids: list[str] = Field(default_factory=list)
    suggested_action: str


class ContradictionItem(BaseModel):
    review_id: str | None = None
    memory_a_id: str
    memory_a_title: str
    memory_a_date: datetime
    evidence_a: str
    memory_b_id: str
    memory_b_title: str
    memory_b_date: datetime
    evidence_b: str
    reason: str
    similarity: float
    newer_memory_id: str
    explanation: str


class ContradictionResolveRequest(BaseModel):
    resolution: Literal["keep_a", "keep_b", "keep_both", "dismiss"]


class ConsolidationProposalItem(BaseModel):
    proposal_id: str
    target_type: Literal["notes", "memories"]
    item_ids: list[str]
    titles: list[str]
    similarity: float
    explanation: str
    evidence: list[str]
    proposed_title: str
    proposed_action: str
    requires_approval: bool = True


class EvolutionEntry(BaseModel):
    item_type: Literal["note", "memory"]
    item_id: str
    title: str
    version_count: int
    last_updated: datetime
    is_outdated: bool
    summary: str


class TemporalEvolutionResponse(BaseModel):
    vault_id: str
    stale_days_threshold: int
    outdated_notes_count: int
    outdated_memories_count: int
    entries: list[EvolutionEntry]


class CrossProjectMatchItem(BaseModel):
    source_project_id: str
    source_project_name: str
    target_project_id: str
    target_project_name: str
    reusable_type: Literal["project_memory", "decision"]
    title: str
    evidence: str
    similarity: float
    explanation: str


class RecommendationItem(BaseModel):
    rec_id: str
    rec_type: Literal[
        "revisit_note", "finish_stub", "index_note", "resolve_conflict", "fill_gap", "reuse_decision"
    ]
    priority: Literal["low", "medium", "high"]
    title: str
    explanation: str
    evidence: list[str]
    related_id: str | None = None
    dismissible: bool = True


class DismissRecommendationRequest(BaseModel):
    rec_id: str = Field(min_length=1, max_length=200)
    reason: str | None = Field(default=None, max_length=500)


class KnowledgeHealthReport(BaseModel):
    vault_id: str
    health_score: int
    active_notes: int
    total_memories: int
    gaps_count: int
    contradictions_count: int
    consolidations_count: int
    outdated_notes_count: int
    cross_project_count: int
    recommendations_count: int
    details: dict[str, Any] = Field(default_factory=dict)
