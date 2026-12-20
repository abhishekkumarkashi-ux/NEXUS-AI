from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

AgentName = Literal[
    "research",
    "memory",
    "knowledge_graph",
    "learning",
    "project_intelligence",
    "maintenance",
]
ApprovalDecision = Literal["approved", "rejected"]


class AgentDescriptor(BaseModel):
    name: AgentName
    title: str
    description: str
    permissions: list[str]
    can_propose_actions: bool


class AgentRunRequest(BaseModel):
    vault_id: str
    agent_name: AgentName
    task_type: str = Field(default="default", min_length=1, max_length=80)
    input_json: dict[str, Any] = Field(default_factory=dict)
    timeout_seconds: float = Field(default=30.0, ge=1.0, le=300.0)
    max_retries: int = Field(default=1, ge=0, le=3)


class AgentActionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    agent_run_id: str
    action_type: str
    target_path: str | None
    description: str
    proposed_payload_json: dict[str, Any]
    requires_approval: bool
    approval_status: str
    executed_at: datetime | None
    created_at: datetime
    updated_at: datetime


class AgentRunResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    vault_id: str
    user_id: str | None
    agent_name: str
    task_type: str
    status: str
    input_json: dict[str, Any]
    output_json: dict[str, Any]
    error_message: str | None
    started_at: datetime | None
    completed_at: datetime | None
    created_at: datetime
    updated_at: datetime


class AgentRunDetailResponse(AgentRunResponse):
    actions: list[AgentActionResponse] = Field(default_factory=list)


class ApprovalDecisionRequest(BaseModel):
    decision: ApprovalDecision
    comment: str | None = Field(default=None, max_length=500)
