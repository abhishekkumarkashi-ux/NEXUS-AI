from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class SearchFilters(BaseModel):
    note_id: str | None = None
    source_type: str | None = None
    tags: list[str] | None = None


class SearchRequest(BaseModel):
    vault_id: str
    query: str = Field(min_length=1, max_length=2000)
    mode: Literal["hybrid", "vector", "keyword"] = "hybrid"
    top_k: int = Field(default=8, ge=1, le=50)
    filters: SearchFilters | None = None
    expand_context: bool = True


class SearchHitResponse(BaseModel):
    chunk_id: str
    note_id: str
    relative_path: str
    title: str
    heading_hierarchy: str
    content: str
    source_type: str
    tags: list[str]
    vector_score: float
    keyword_score: float
    rrf_score: float
    rerank_score: float
    matched_by: list[str]


class SearchResponse(BaseModel):
    original_query: str
    rewritten_query: str
    mode: str
    total_hits: int
    hits: list[SearchHitResponse]


class ConversationCreate(BaseModel):
    vault_id: str
    title: str = Field(default="New Conversation", min_length=1, max_length=300)
    context_note_id: str | None = None


class ConversationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    vault_id: str
    user_id: str
    title: str
    context_note_id: str | None
    created_at: datetime
    updated_at: datetime


class CitationItem(BaseModel):
    label: str
    note_id: str
    chunk_id: str
    relative_path: str
    title: str
    heading_hierarchy: str
    excerpt: str
    score: float


class AskRequest(BaseModel):
    use_history: bool = False
    question: str = Field(min_length=1, max_length=4000)
    mode: Literal["hybrid", "vector", "keyword"] = "hybrid"
    top_k: int = Field(default=5, ge=1, le=20)
    filters: SearchFilters | None = None
    min_evidence_score: float = Field(default=0.18, ge=0.0, le=1.0)


class MessageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    conversation_id: str
    role: str
    content: str
    citations_json: list[dict[str, Any]]
    metadata_json: dict[str, Any]
    created_at: datetime


class EvidenceSentenceItem(BaseModel):
    text: str
    kind: Literal["prose", "list", "code"] = "prose"
    language: str = ""
    label: str
    note_id: str
    chunk_id: str
    relative_path: str
    title: str
    heading_hierarchy: str = ""
    score: float
    score_breakdown: dict[str, float] = Field(default_factory=dict)


class SubquestionCoverageItem(BaseModel):
    subquestion: str
    covered: bool
    citation_labels: list[str] = Field(default_factory=list)
    best_overlap: float = 0.0


class RetrievalMeta(BaseModel):
    vector_search: bool
    keyword_search: bool
    fusion: str = "rrf"
    mode: Literal["hybrid", "vector", "keyword"] = "hybrid"


class AskResponse(BaseModel):
    generated: bool = False
    history_summary: str = ""
    conversation_id: str
    message_id: str
    answer: str
    answer_mode: Literal["extractive", "local_ai"] = "extractive"
    answer_engine: str = "extractive_engine"
    sufficient_evidence: bool
    citations: list[CitationItem]
    evidence: list[EvidenceSentenceItem] = Field(default_factory=list)
    subquestion_coverage: list[SubquestionCoverageItem] = Field(default_factory=list)
    retrieval: RetrievalMeta
    retrieved_facts_note: str
    suggestions: list[str]
    rewritten_query: str
