import asyncio

from app.agents.registry import AGENT_CATALOG, AGENT_HANDLERS
from app.core.exceptions import ConflictError, NotFoundError
from app.db.base import utc_now
from app.models.agents import AgentAction, AgentRun
from app.models.core import User, Vault
from app.models.knowledge import Note
from app.schemas.agents import (
    AgentActionResponse,
    AgentDescriptor,
    AgentRunDetailResponse,
    AgentRunRequest,
    AgentRunResponse,
    ApprovalDecisionRequest,
)
from app.services import graph_service, workspace_service
from app.services.auth_service import record_audit
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


def list_agents() -> list[AgentDescriptor]:
    return list(AGENT_CATALOG.values())


async def get_user_run_or_404(db: AsyncSession, run_id: str, user: User) -> AgentRun:
    result = await db.execute(
        select(AgentRun)
        .join(Vault, AgentRun.vault_id == Vault.id)
        .where(AgentRun.id == run_id, Vault.owner_id == user.id)
    )
    run = result.scalar_one_or_none()
    if run is None:
        raise NotFoundError("AgentRun", run_id)
    return run


async def run_agent(
    db: AsyncSession, user: User, payload: AgentRunRequest
) -> AgentRunDetailResponse:
    await workspace_service.get_user_vault_or_404(db, payload.vault_id, user)
    handler = AGENT_HANDLERS.get(payload.agent_name)
    if handler is None:
        raise NotFoundError("Agent", payload.agent_name)

    run = AgentRun(
        vault_id=payload.vault_id,
        user_id=user.id,
        agent_name=payload.agent_name,
        task_type=payload.task_type,
        status="running",
        input_json=payload.input_json,
        output_json={},
        started_at=utc_now(),
    )
    db.add(run)
    await db.flush()

    last_error: str | None = None
    exec_result = None
    attempts = payload.max_retries + 1

    for attempt in range(attempts):
        try:
            async with db.begin_nested():
                exec_result = await asyncio.wait_for(
                    handler(db, user, payload.vault_id, payload.input_json),
                    timeout=payload.timeout_seconds,
                )
            last_error = None
            break
        except TimeoutError:
            last_error = f"Agent timed out after {payload.timeout_seconds:.1f}s"
        except Exception as exc:
            last_error = str(exc)
        if attempt < attempts - 1:
            await asyncio.sleep(0.05 * (2**attempt))

    if last_error is not None or exec_result is None:
        run.status = "failed"
        run.error_message = last_error or "Unknown agent failure"
        run.completed_at = utc_now()
        await db.flush()
        await record_audit(
            db,
            action="agent.run_failed",
            resource_type="agent_run",
            resource_id=run.id,
            user_id=user.id,
            vault_id=run.vault_id,
            details={"agent_name": run.agent_name, "error": run.error_message},
        )
        return _build_run_detail(run, [])

    created_actions: list[AgentAction] = []
    for spec in exec_result.proposed_actions:
        action = AgentAction(
            agent_run_id=run.id,
            action_type=spec.action_type,
            target_path=spec.target_path,
            description=spec.description,
            proposed_payload_json=spec.proposed_payload,
            requires_approval=spec.requires_approval,
            approval_status="pending" if spec.requires_approval else "auto",
        )
        db.add(action)
        created_actions.append(action)

    run.output_json = exec_result.output
    run.status = "awaiting_approval" if any(a.requires_approval for a in created_actions) else "completed"
    run.completed_at = utc_now() if run.status == "completed" else None
    await db.flush()

    await record_audit(
        db,
        action="agent.run_completed",
        resource_type="agent_run",
        resource_id=run.id,
        user_id=user.id,
        vault_id=run.vault_id,
        details={
            "agent_name": run.agent_name,
            "status": run.status,
            "actions_proposed": len(created_actions),
        },
    )
    return _build_run_detail(run, created_actions)


def _build_run_detail(run: AgentRun, actions: list[AgentAction]) -> AgentRunDetailResponse:
    base = AgentRunResponse.model_validate(run).model_dump()
    return AgentRunDetailResponse(
        **base,
        actions=[AgentActionResponse.model_validate(a) for a in actions],
    )


async def list_runs(
    db: AsyncSession,
    user: User,
    vault_id: str | None = None,
    agent_name: str | None = None,
    status_filter: str | None = None,
) -> list[AgentRun]:
    stmt = (
        select(AgentRun)
        .join(Vault, AgentRun.vault_id == Vault.id)
        .where(Vault.owner_id == user.id)
    )
    if vault_id:
        stmt = stmt.where(AgentRun.vault_id == vault_id)
    if agent_name:
        stmt = stmt.where(AgentRun.agent_name == agent_name)
    if status_filter:
        stmt = stmt.where(AgentRun.status == status_filter)
    return list((await db.execute(stmt.order_by(AgentRun.created_at.desc()))).scalars().all())


async def get_run_detail(db: AsyncSession, user: User, run_id: str) -> AgentRunDetailResponse:
    run = await get_user_run_or_404(db, run_id, user)
    actions = list(
        (
            await db.execute(
                select(AgentAction)
                .where(AgentAction.agent_run_id == run.id)
                .order_by(AgentAction.created_at.asc())
            )
        ).scalars().all()
    )
    return _build_run_detail(run, actions)


async def cancel_run(db: AsyncSession, user: User, run_id: str) -> AgentRun:
    run = await get_user_run_or_404(db, run_id, user)
    if run.status in ("completed", "failed", "cancelled"):
        raise ConflictError(f"Agent run cannot be cancelled from status '{run.status}'")
    run.status = "cancelled"
    run.completed_at = utc_now()
    # Mark any still-pending actions on cancelled run as rejected
    pending = (
        await db.execute(
            select(AgentAction).where(
                AgentAction.agent_run_id == run.id,
                AgentAction.approval_status == "pending",
            )
        )
    ).scalars().all()
    for action in pending:
        action.approval_status = "rejected"
    await db.flush()
    await record_audit(
        db,
        action="agent.run_cancelled",
        resource_type="agent_run",
        resource_id=run.id,
        user_id=user.id,
        vault_id=run.vault_id,
    )
    return run


async def list_pending_approvals(
    db: AsyncSession, user: User, vault_id: str | None = None
) -> list[AgentAction]:
    stmt = (
        select(AgentAction)
        .join(AgentRun, AgentAction.agent_run_id == AgentRun.id)
        .join(Vault, AgentRun.vault_id == Vault.id)
        .where(Vault.owner_id == user.id, AgentAction.approval_status == "pending")
    )
    if vault_id:
        stmt = stmt.where(AgentRun.vault_id == vault_id)
    return list((await db.execute(stmt.order_by(AgentAction.created_at.desc()))).scalars().all())


async def _execute_approved_action(
    db: AsyncSession, user: User, run: AgentRun, action: AgentAction
) -> None:
    payload = action.proposed_payload_json or {}

    if action.action_type == "create_note_stub":
        rel_path = workspace_service.validate_relative_path(str(payload.get("relative_path", "")))
        title = str(payload.get("title", rel_path))
        content = str(payload.get("content", f"# {title}\n"))
        existing = (
            await db.execute(
                select(Note).where(Note.vault_id == run.vault_id, Note.relative_path == rel_path)
            )
        ).scalar_one_or_none()
        if existing is None:
            await workspace_service.create_note(
                db,
                user=user,
                vault_id=run.vault_id,
                relative_path=rel_path,
                title=title,
                content=content,
            )

    elif action.action_type == "consolidate_notes":
        rel_path = workspace_service.validate_relative_path(str(payload.get("relative_path", "")))
        title = str(payload.get("title", "Consolidated Note"))
        note_ids = [str(nid) for nid in payload.get("note_ids", [])]
        source_notes = (
            (
                await db.execute(
                    select(Note).where(
                        Note.vault_id == run.vault_id,
                        Note.id.in_(note_ids),
                        Note.status == "active",
                    )
                )
            )
            .scalars()
            .all()
        )
        sections = [f"# {title}\n\nConsolidated draft preserving original source notes:"]
        for sn in source_notes:
            sections.append(f"\n## Source: [[{sn.title}]] ({sn.relative_path})\n\n{sn.content}")
        existing = (
            await db.execute(
                select(Note).where(Note.vault_id == run.vault_id, Note.relative_path == rel_path)
            )
        ).scalar_one_or_none()
        if existing is None:
            await workspace_service.create_note(
                db,
                user=user,
                vault_id=run.vault_id,
                relative_path=rel_path,
                title=title,
                content="\n".join(sections),
            )

    elif action.action_type == "verify_relationship":
        rel_id = str(payload.get("relationship_id", ""))
        target_status = str(payload.get("target_status", "verified"))
        if rel_id and target_status in ("verified", "rejected"):
            await graph_service.update_relationship_status(db, user, rel_id, target_status)


async def decide_approval(
    db: AsyncSession, user: User, action_id: str, payload: ApprovalDecisionRequest
) -> AgentAction:
    row = (
        await db.execute(
            select(AgentAction, AgentRun)
            .join(AgentRun, AgentAction.agent_run_id == AgentRun.id)
            .join(Vault, AgentRun.vault_id == Vault.id)
            .where(AgentAction.id == action_id, Vault.owner_id == user.id)
        )
    ).first()
    if row is None:
        raise NotFoundError("AgentAction", action_id)
    action, run = row
    if action.approval_status != "pending":
        raise ConflictError(f"Action approval is already '{action.approval_status}'")

    if payload.decision == "approved":
        async with db.begin_nested():
            await _execute_approved_action(db, user, run, action)
        action.executed_at = utc_now()
    action.approval_status = payload.decision

    await db.flush()

    # Auto-complete parent run once no pending actions remain
    remaining = (
        await db.execute(
            select(AgentAction).where(
                AgentAction.agent_run_id == run.id,
                AgentAction.approval_status == "pending",
            )
        )
    ).scalars().all()
    if not remaining and run.status == "awaiting_approval":
        run.status = "completed"
        run.completed_at = utc_now()
        await db.flush()

    await record_audit(
        db,
        action=f"agent.action_{payload.decision}",
        resource_type="agent_action",
        resource_id=action.id,
        user_id=user.id,
        vault_id=run.vault_id,
        details={"action_type": action.action_type, "comment": payload.comment},
    )
    return action
