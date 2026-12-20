import re
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.core import User
from app.models.knowledge import Note
from app.models.memory import Memory
from app.models.workspace import Project, Task
from app.schemas.agents import AgentDescriptor
from app.services import (
    graph_service,
    intelligence_service,
    memory_service,
    rag_service,
)


@dataclass
class ProposedActionSpec:
    action_type: str
    description: str
    target_path: str | None = None
    proposed_payload: dict[str, Any] = field(default_factory=dict)
    requires_approval: bool = True


@dataclass
class AgentExecutionResult:
    output: dict[str, Any]
    proposed_actions: list[ProposedActionSpec] = field(default_factory=list)


AGENT_CATALOG: dict[str, AgentDescriptor] = {
    "research": AgentDescriptor(
        name="research",
        title="Research Agent",
        description="Searches the indexed vault, gathers evidence, and builds cited research summaries.",
        permissions=["notes:read", "search:hybrid"],
        can_propose_actions=False,
    ),
    "memory": AgentDescriptor(
        name="memory",
        title="Memory Agent",
        description="Extracts structured memories, runs non-destructive decay sweeps, and proposes consolidations.",
        permissions=["notes:read", "memories:extract", "memories:sweep", "actions:propose"],
        can_propose_actions=True,
    ),
    "knowledge_graph": AgentDescriptor(
        name="knowledge_graph",
        title="Knowledge Graph Agent",
        description="Extracts entities/relationships incrementally and detects disconnected concepts.",
        permissions=["notes:read", "graph:extract", "graph:read", "actions:propose"],
        can_propose_actions=True,
    ),
    "learning": AgentDescriptor(
        name="learning",
        title="Learning Agent",
        description="Creates revision plans, memory-backed quiz questions, and gap-study checklists.",
        permissions=["memories:read", "intelligence:read"],
        can_propose_actions=False,
    ),
    "project_intelligence": AgentDescriptor(
        name="project_intelligence",
        title="Project Intelligence Agent",
        description="Tracks project decisions, blockers, and cross-project reusable knowledge.",
        permissions=["projects:read", "tasks:read", "intelligence:read"],
        can_propose_actions=False,
    ),
    "maintenance": AgentDescriptor(
        name="maintenance",
        title="Maintenance Agent",
        description="Finds outdated notes, duplicates, and knowledge gaps; proposes safe user-approved actions.",
        permissions=["notes:read", "intelligence:read", "actions:propose"],
        can_propose_actions=True,
    ),
}


async def run_research_agent(
    db: AsyncSession, user: User, vault_id: str, input_json: dict[str, Any]
) -> AgentExecutionResult:
    query = str(input_json.get("query", "")).strip()
    if not query:
        raise ValueError("Research Agent requires 'query' in input_json")
    top_k = min(max(int(input_json.get("top_k", 5)), 1), 15)
    search_res = await rag_service.search_vault(
        db, user=user, vault_id=vault_id, query=query, mode="hybrid", top_k=top_k
    )
    findings = [
        {
            "note_id": h.note_id,
            "relative_path": h.relative_path,
            "title": h.title,
            "heading": h.heading_hierarchy,
            "score": h.rerank_score,
            "excerpt": h.content[:260],
        }
        for h in search_res.hits
    ]
    summary = (
        f"Collected {len(findings)} evidence source(s) for '{query}'."
        if findings
        else f"No supporting vault evidence found for '{query}'."
    )
    return AgentExecutionResult(
        output={
            "query": query,
            "rewritten_query": search_res.rewritten_query,
            "summary": summary,
            "evidence_count": len(findings),
            "findings": findings,
        }
    )


async def run_memory_agent(
    db: AsyncSession, user: User, vault_id: str, input_json: dict[str, Any]
) -> AgentExecutionResult:
    note_id = input_json.get("note_id")
    extracted_count = 0
    conflicts_count = 0

    if note_id:
        note = (
            await db.execute(
                select(Note).where(Note.id == str(note_id), Note.vault_id == vault_id)
            )
        ).scalar_one_or_none()
        if note is None:
            raise ValueError(f"Note not found in target vault: {note_id}")
        ext = await memory_service.extract_memories_from_note(db, user, note.id)
        extracted_count = ext.memories_created
        conflicts_count = ext.conflicts_flagged
    else:
        notes = (
            await db.execute(
                select(Note).where(Note.vault_id == vault_id, Note.status == "active").limit(20)
            )
        ).scalars().all()
        for note in notes:
            ext = await memory_service.extract_memories_from_note(db, user, note.id)
            extracted_count += ext.memories_created
            conflicts_count += ext.conflicts_flagged

    sweep = await memory_service.run_decay_and_review_sweep(db, user, vault_id)
    consolidations = await intelligence_service.find_consolidations(db, user, vault_id)
    mem_consolidations = [c for c in consolidations if c.target_type == "memories"][:5]

    actions = [
        ProposedActionSpec(
            action_type="consolidate_memories",
            description=c.explanation,
            proposed_payload={
                "memory_ids": c.item_ids,
                "titles": c.titles,
                "similarity": c.similarity,
            },
            requires_approval=True,
        )
        for c in mem_consolidations
    ]
    return AgentExecutionResult(
        output={
            "memories_created": extracted_count,
            "conflicts_flagged": conflicts_count,
            "sweep_evaluated": sweep.memories_evaluated,
            "review_due_flagged": sweep.review_due_flagged,
            "protected_pinned": sweep.protected_pinned,
            "consolidation_proposals": len(actions),
        },
        proposed_actions=actions,
    )


async def run_knowledge_graph_agent(
    db: AsyncSession, user: User, vault_id: str, _input_json: dict[str, Any]
) -> AgentExecutionResult:
    extraction = await graph_service.extract_graph_for_vault(db, user, vault_id)
    disconnected = await graph_service.get_disconnected_entities(db, user, vault_id)
    suggested_rels = await graph_service.list_relationships(
        db, user, vault_id=vault_id, status="suggested"
    )

    actions = [
        ProposedActionSpec(
            action_type="verify_relationship",
            description=(
                f"Review suggested {rel.relation_type} relationship "
                f"(confidence={rel.confidence:.2f}): {rel.evidence_excerpt[:140]}"
            ),
            proposed_payload={"relationship_id": rel.id, "target_status": "verified"},
            requires_approval=True,
        )
        for rel in suggested_rels[:5]
    ]
    return AgentExecutionResult(
        output={
            "notes_processed": extraction.notes_processed,
            "entities_created": extraction.entities_created,
            "relationships_created": extraction.relationships_created,
            "disconnected_entities_count": len(disconnected),
            "disconnected_entities": [e.name for e in disconnected[:15]],
            "pending_relationship_reviews": len(suggested_rels),
        },
        proposed_actions=actions,
    )


async def run_learning_agent(
    db: AsyncSession, user: User, vault_id: str, input_json: dict[str, Any]
) -> AgentExecutionResult:
    max_questions = min(max(int(input_json.get("max_questions", 5)), 1), 20)
    memories = list(
        (
            await db.execute(
                select(Memory)
                .where(
                    Memory.vault_id == vault_id,
                    Memory.status.in_(["active", "review_due"]),
                )
                .order_by(Memory.importance.desc(), Memory.composite_score.asc())
                .limit(20)
            )
        ).scalars().all()
    )
    gaps = await intelligence_service.detect_knowledge_gaps(db, user, vault_id)

    quizzes = [
        {
            "question": f"Explain the core idea behind '{m.title}' ({m.category} memory).",
            "reference_answer": m.summary or m.content[:220],
            "memory_id": m.id,
            "priority": "high" if m.status == "review_due" else "normal",
        }
        for m in memories[:max_questions]
    ]
    revision_plan = [
        {
            "step": idx,
            "focus": m.title,
            "category": m.category,
            "reason": "Review due" if m.status == "review_due" else f"High importance ({m.importance:.2f})",
        }
        for idx, m in enumerate(memories[:5], start=1)
    ]
    return AgentExecutionResult(
        output={
            "quiz_questions": quizzes,
            "revision_plan": revision_plan,
            "knowledge_gaps": [
                {"topic": g.topic, "gap_type": g.gap_type, "action": g.suggested_action}
                for g in gaps[:5]
            ],
        }
    )


async def run_project_intelligence_agent(
    db: AsyncSession, user: User, vault_id: str, _input_json: dict[str, Any]
) -> AgentExecutionResult:
    projects = list(
        (await db.execute(select(Project).where(Project.vault_id == vault_id))).scalars().all()
    )
    tasks = list(
        (await db.execute(select(Task).where(Task.vault_id == vault_id))).scalars().all()
    )
    reuse = await intelligence_service.find_cross_project_reuse(db, user, vault_id)

    blocked_tasks = [t for t in tasks if t.status == "blocked"]
    project_summaries = [
        {
            "project_id": p.id,
            "name": p.name,
            "status": p.status,
            "decision_count": len(p.decisions_json or []),
            "blocker_count": len(p.blockers_json or []),
            "blockers": p.blockers_json or [],
        }
        for p in projects
    ]
    return AgentExecutionResult(
        output={
            "projects_analyzed": len(projects),
            "projects": project_summaries,
            "blocked_tasks": [
                {"task_id": t.id, "title": t.title, "project_id": t.project_id, "priority": t.priority}
                for t in blocked_tasks
            ],
            "cross_project_recommendations": [r.model_dump() for r in reuse[:10]],
        }
    )


def _safe_filename(raw: str, fallback: str = "Untitled") -> str:
    cleaned = re.sub(r'[\\/:*?"<>|]+', "-", raw).replace("..", "").strip(" .")
    return cleaned[:120] or fallback


async def run_maintenance_agent(
    db: AsyncSession, user: User, vault_id: str, _input_json: dict[str, Any]
) -> AgentExecutionResult:
    gaps = await intelligence_service.detect_knowledge_gaps(db, user, vault_id)
    consolidations = await intelligence_service.find_consolidations(db, user, vault_id)
    evolution = await intelligence_service.get_temporal_evolution(db, user, vault_id)

    actions: list[ProposedActionSpec] = []
    for gap in [g for g in gaps if g.gap_type == "missing_linked_note"][:3]:
        slug = _safe_filename(gap.topic, fallback="Concept")
        actions.append(
            ProposedActionSpec(
                action_type="create_note_stub",
                target_path=f"Concepts/{slug}.md",
                description=gap.explanation,
                proposed_payload={
                    "relative_path": f"Concepts/{slug}.md",
                    "title": gap.topic.strip()[:200],
                    "content": f"# {gap.topic.strip()[:200]}\n\nCreated from NEXUS knowledge gap analysis.\n",
                },
                requires_approval=True,
            )
        )

    for cons in [c for c in consolidations if c.target_type == "notes"][:3]:
        slug = _safe_filename(cons.proposed_title, fallback="Consolidated")
        actions.append(
            ProposedActionSpec(
                action_type="consolidate_notes",
                target_path=f"Consolidated/{slug}.md",
                description=cons.explanation,
                proposed_payload={
                    "note_ids": cons.item_ids,
                    "titles": cons.titles,
                    "relative_path": f"Consolidated/{slug}.md",
                    "title": cons.proposed_title,
                },
                requires_approval=True,
            )
        )

    return AgentExecutionResult(
        output={
            "gaps_found": len(gaps),
            "consolidations_found": len(consolidations),
            "outdated_notes_count": evolution.outdated_notes_count,
            "outdated_memories_count": evolution.outdated_memories_count,
            "proposed_actions_count": len(actions),
        },
        proposed_actions=actions,
    )


AGENT_HANDLERS = {
    "research": run_research_agent,
    "memory": run_memory_agent,
    "knowledge_graph": run_knowledge_graph_agent,
    "learning": run_learning_agent,
    "project_intelligence": run_project_intelligence_agent,
    "maintenance": run_maintenance_agent,
}
