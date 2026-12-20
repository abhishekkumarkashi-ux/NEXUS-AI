from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.agents import AgentAction, AgentRun
from app.models.core import User
from app.schemas.agents import (
    AgentActionResponse,
    AgentDescriptor,
    AgentName,
    AgentRunDetailResponse,
    AgentRunRequest,
    AgentRunResponse,
    ApprovalDecisionRequest,
)
from app.services import agent_service

router = APIRouter(prefix="/agents", tags=["Agents"])


@router.get("", response_model=list[AgentDescriptor])
async def list_agents(_: User = Depends(get_current_user)) -> list[AgentDescriptor]:
    return agent_service.list_agents()


@router.post("/run", response_model=AgentRunDetailResponse)
async def run_agent(
    payload: AgentRunRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AgentRunDetailResponse:
    return await agent_service.run_agent(db, current_user, payload)


@router.get("/runs", response_model=list[AgentRunResponse])
async def list_runs(
    vault_id: str | None = None,
    agent_name: AgentName | None = None,
    status_filter: str | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[AgentRun]:
    return await agent_service.list_runs(
        db,
        current_user,
        vault_id=vault_id,
        agent_name=agent_name,
        status_filter=status_filter,
    )


@router.get("/runs/{run_id}", response_model=AgentRunDetailResponse)
async def get_run(
    run_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AgentRunDetailResponse:
    return await agent_service.get_run_detail(db, current_user, run_id)


@router.post("/runs/{run_id}/cancel", response_model=AgentRunResponse)
async def cancel_run(
    run_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AgentRun:
    return await agent_service.cancel_run(db, current_user, run_id)


@router.get("/approvals/pending", response_model=list[AgentActionResponse])
async def pending_approvals(
    vault_id: str | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[AgentAction]:
    return await agent_service.list_pending_approvals(db, current_user, vault_id=vault_id)


@router.post("/approvals/{action_id}", response_model=AgentActionResponse)
async def decide_approval(
    action_id: str,
    payload: ApprovalDecisionRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AgentAction:
    return await agent_service.decide_approval(db, current_user, action_id, payload)
