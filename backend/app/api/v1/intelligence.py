from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.core import User
from app.schemas.intelligence import (
    ConsolidationProposalItem,
    ContradictionItem,
    ContradictionResolveRequest,
    CrossProjectMatchItem,
    DismissRecommendationRequest,
    KnowledgeGapItem,
    KnowledgeHealthReport,
    RecommendationItem,
    TemporalEvolutionResponse,
)
from app.services import intelligence_service

router = APIRouter(prefix="/intelligence", tags=["Knowledge Intelligence"])


@router.get("/health-report", response_model=KnowledgeHealthReport)
async def health_report(
    vault_id: str,
    stale_days: int = Query(default=90, ge=1, le=3650),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> KnowledgeHealthReport:
    return await intelligence_service.get_health_report(
        db, current_user, vault_id, stale_days=stale_days
    )


@router.get("/gaps", response_model=list[KnowledgeGapItem])
async def knowledge_gaps(
    vault_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[KnowledgeGapItem]:
    return await intelligence_service.detect_knowledge_gaps(db, current_user, vault_id)


@router.get("/contradictions", response_model=list[ContradictionItem])
async def contradictions(
    vault_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[ContradictionItem]:
    return await intelligence_service.detect_contradictions(db, current_user, vault_id)


@router.post("/contradictions/{review_id}/resolve")
async def resolve_contradiction(
    review_id: str,
    payload: ContradictionResolveRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await intelligence_service.resolve_contradiction(
        db, current_user, review_id, payload
    )


@router.get("/consolidations", response_model=list[ConsolidationProposalItem])
async def consolidations(
    vault_id: str,
    min_similarity: float = Query(default=0.45, ge=0.1, le=1.0),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[ConsolidationProposalItem]:
    return await intelligence_service.find_consolidations(
        db, current_user, vault_id, min_similarity=min_similarity
    )


@router.get("/evolution", response_model=TemporalEvolutionResponse)
async def temporal_evolution(
    vault_id: str,
    stale_days: int = Query(default=90, ge=1, le=3650),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> TemporalEvolutionResponse:
    return await intelligence_service.get_temporal_evolution(
        db, current_user, vault_id, stale_days=stale_days
    )


@router.get("/cross-project", response_model=list[CrossProjectMatchItem])
async def cross_project(
    vault_id: str,
    min_similarity: float = Query(default=0.20, ge=0.05, le=1.0),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[CrossProjectMatchItem]:
    return await intelligence_service.find_cross_project_reuse(
        db, current_user, vault_id, min_similarity=min_similarity
    )


@router.get("/recommendations", response_model=list[RecommendationItem])
async def recommendations(
    vault_id: str,
    include_dismissed: bool = False,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[RecommendationItem]:
    return await intelligence_service.get_recommendations(
        db, current_user, vault_id, include_dismissed=include_dismissed
    )


@router.post("/recommendations/dismiss")
async def dismiss_recommendation(
    vault_id: str,
    payload: DismissRecommendationRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await intelligence_service.dismiss_recommendation(
        db, current_user, vault_id, payload.rec_id, reason=payload.reason
    )
