import re
from dataclasses import dataclass, field
from typing import Any, Literal

import networkx as nx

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

_WIKILINK_RE = re.compile(r"\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|[^\]]*)?\]\]")
_FRONTMATTER_RE = re.compile(r"\A---\r?\n.*?\r?\n---(?:\r?\n|\Z)", re.DOTALL)
_CODE_FENCE_RE = re.compile(r"```.*?```", re.DOTALL)

_ENTITY_ALIASES: dict[str, str] = {
    "postgres": "postgresql",
    "pg": "postgresql",
    "ts": "typescript",
    "js": "javascript",
    "py": "python",
    "fast api": "fastapi",
    "rag system": "rag",
    "hybrid retrieval": "hybrid rag",
    "llms": "llm",
    "knowledge graphs": "knowledge graph",
    "adaptive memories": "adaptive memory",
}

_KNOWN_TECHNOLOGIES: dict[str, str] = {
    "python": "Python",
    "fastapi": "FastAPI",
    "sqlalchemy": "SQLAlchemy",
    "alembic": "Alembic",
    "sqlite": "SQLite",
    "postgresql": "PostgreSQL",
    "qdrant": "Qdrant",
    "networkx": "NetworkX",
    "obsidian": "Obsidian",
    "react": "React",
    "typescript": "TypeScript",
    "javascript": "JavaScript",
    "vite": "Vite",
    "tailwind": "Tailwind CSS",
    "docker": "Docker",
    "ollama": "Ollama",
    "gemini": "Gemini",
    "openai": "OpenAI",
    "bm25": "BM25",
    "pydantic": "Pydantic",
    "pytest": "Pytest",
    "vitest": "Vitest",
    "jwt": "JWT",
    "bcrypt": "bcrypt",
    "sentence transformers": "Sentence Transformers",
}

_KNOWN_CONCEPTS: dict[str, str] = {
    "adaptive memory": "Adaptive Memory",
    "hybrid rag": "Hybrid RAG",
    "rag": "RAG",
    "knowledge graph": "Knowledge Graph",
    "reciprocal rank fusion": "Reciprocal Rank Fusion",
    "rrf": "RRF",
    "semantic memory": "Semantic Memory",
    "episodic memory": "Episodic Memory",
    "procedural memory": "Procedural Memory",
    "project memory": "Project Memory",
    "agentic ai": "Agentic AI",
    "llm": "LLM",
    "local-first": "Local-First",
    "provenance": "Provenance",
}

_RELATION_PATTERNS: list[tuple[re.Pattern[str], RelationType, float]] = [
    (re.compile(r"\bdepends on\b", re.IGNORECASE), "DEPENDS_ON", 0.85),
    (re.compile(r"\bimplements?\b", re.IGNORECASE), "IMPLEMENTS", 0.84),
    (re.compile(r"\buses?\b|\bpowered by\b|\bbuilt with\b", re.IGNORECASE), "USES", 0.82),
    (re.compile(r"\bpart of\b|\bbelongs to\b", re.IGNORECASE), "PART_OF", 0.80),
    (re.compile(r"\bextends?\b|\bbuilds on\b", re.IGNORECASE), "EXTENDS", 0.78),
    (re.compile(r"\bapplied to\b|\bused in\b", re.IGNORECASE), "APPLIED_TO", 0.76),
    (re.compile(r"\blearned from\b|\bderived from\b", re.IGNORECASE), "LEARNED_FROM", 0.76),
    (re.compile(r"\bcontradicts?\b|\bconflicts? with\b", re.IGNORECASE), "CONTRADICTS", 0.80),
]


@dataclass
class ExtractedEntity:
    name: str
    normalized_name: str
    entity_type: EntityType
    description: str | None = None


@dataclass
class ExtractedRelationship:
    source_norm: str
    source_type: EntityType
    target_norm: str
    target_type: EntityType
    relation_type: RelationType
    confidence: float
    status: Literal["verified", "suggested"]
    evidence_excerpt: str


@dataclass
class GraphExtractionResult:
    entities: list[ExtractedEntity] = field(default_factory=list)
    relationships: list[ExtractedRelationship] = field(default_factory=list)


def normalize_entity_name(name: str) -> str:
    cleaned = re.sub(r"[_\-]+", " ", name.strip().lower())
    cleaned = re.sub(r"[^a-z0-9\s]", "", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return _ENTITY_ALIASES.get(cleaned, cleaned)


def _split_sentences(text: str) -> list[str]:
    lines = []
    for line in text.splitlines():
        s = line.strip()
        if s and not s.startswith("#"):
            lines.append(s)
    joined = " ".join(lines)
    parts = re.split(r"(?<=[.!?])\s+", joined)
    return [p.strip() for p in parts if p.strip()]


def extract_entities_and_relationships(
    note_title: str,
    content: str,
    tags: list[str] | None = None,
) -> GraphExtractionResult:
    """
    Deterministic, evidence-backed entity and typed relationship extractor.
    Every relationship includes a verbatim supporting excerpt and calibrated confidence.
    Low-confidence edges (< 0.75) are marked `suggested`.
    """
    body = _FRONTMATTER_RE.sub("", content)
    body = _CODE_FENCE_RE.sub("", body)

    entity_map: dict[tuple[str, EntityType], ExtractedEntity] = {}
    rel_map: dict[tuple[str, str, RelationType], ExtractedRelationship] = {}

    def add_entity(name: str, etype: EntityType, description: str | None = None) -> tuple[str, EntityType] | None:
        norm = normalize_entity_name(name)
        if not norm or len(norm) < 2:
            return None
        key = (norm, etype)
        if key not in entity_map:
            entity_map[key] = ExtractedEntity(
                name=name.strip(),
                normalized_name=norm,
                entity_type=etype,
                description=description,
            )
        return key

    def add_relationship(
        src: tuple[str, EntityType],
        tgt: tuple[str, EntityType],
        rel_type: RelationType,
        confidence: float,
        evidence: str,
    ) -> None:
        if src[0] == tgt[0]:
            return
        key = (src[0], tgt[0], rel_type)
        status: Literal["verified", "suggested"] = "verified" if confidence >= 0.75 else "suggested"
        if key not in rel_map or confidence > rel_map[key].confidence:
            rel_map[key] = ExtractedRelationship(
                source_norm=src[0],
                source_type=src[1],
                target_norm=tgt[0],
                target_type=tgt[1],
                relation_type=rel_type,
                confidence=round(min(1.0, max(0.1, confidence)), 2),
                status=status,
                evidence_excerpt=evidence[:300],
            )

    root_key = add_entity(note_title, "concept", description=f"Primary concept from note '{note_title}'")

    # Tags -> topic entities
    for tag in tags or []:
        clean_tag = tag.replace("#", "").strip()
        if clean_tag:
            t_key = add_entity(clean_tag, "topic")
            if root_key and t_key:
                add_relationship(root_key, t_key, "PART_OF", 0.72, f"Tagged with #{clean_tag}")

    # Obsidian [[wikilinks]] -> concept entities with RELATED_TO edge
    for link in _WIKILINK_RE.findall(body):
        link_name = link.strip()
        l_key = add_entity(link_name, "concept")
        if root_key and l_key:
            add_relationship(root_key, l_key, "RELATED_TO", 0.80, f"Wikilink [[{link_name}]]")

    # Sentence-level entity & typed relationship extraction
    for sentence in _split_sentences(body):
        sent_lower = sentence.lower()
        found_in_sent: list[tuple[int, tuple[str, EntityType]]] = []

        for phrase, display in _KNOWN_TECHNOLOGIES.items():
            pos = sent_lower.find(phrase)
            if pos >= 0 and re.search(rf"\b{re.escape(phrase)}\b", sent_lower):
                key = add_entity(display, "technology")
                if key:
                    found_in_sent.append((pos, key))

        for phrase, display in _KNOWN_CONCEPTS.items():
            pos = sent_lower.find(phrase)
            if pos >= 0 and re.search(rf"\b{re.escape(phrase)}\b", sent_lower):
                key = add_entity(display, "concept")
                if key:
                    found_in_sent.append((pos, key))

        # Deduplicate while preserving left-to-right appearance order
        found_in_sent.sort(key=lambda pair: pair[0])
        ordered: list[tuple[str, EntityType]] = []
        seen_norms: set[str] = set()
        for _, key in found_in_sent:
            if key[0] not in seen_norms:
                seen_norms.add(key[0])
                ordered.append(key)

        if root_key:
            for key in ordered:
                if key[0] != root_key[0]:
                    add_relationship(root_key, key, "RELATED_TO", 0.68, sentence)

        # Extract directional typed edges using explicit verb cues
        if len(ordered) >= 2:
            matched_rel: tuple[RelationType, float] | None = None
            for pattern, rel_type, conf in _RELATION_PATTERNS:
                if pattern.search(sentence):
                    matched_rel = (rel_type, conf)
                    break
            if matched_rel is not None:
                rel_type, conf = matched_rel
                src_key = ordered[0]
                for tgt_key in ordered[1:3]:
                    add_relationship(src_key, tgt_key, rel_type, conf, sentence)

    return GraphExtractionResult(
        entities=list(entity_map.values()),
        relationships=list(rel_map.values()),
    )


def build_networkx_graph(
    entities: list[dict[str, Any]],
    relationships: list[dict[str, Any]],
) -> nx.MultiDiGraph:
    graph = nx.MultiDiGraph()
    for ent in entities:
        graph.add_node(ent["id"], **ent)
    for rel in relationships:
        if rel["status"] == "rejected":
            continue
        if rel["source_entity_id"] in graph and rel["target_entity_id"] in graph:
            graph.add_edge(
                rel["source_entity_id"],
                rel["target_entity_id"],
                key=rel["id"],
                **rel,
            )
    return graph


def extract_subgraph(
    graph: nx.MultiDiGraph,
    center_entity_id: str | None = None,
    depth: int = 2,
    limit: int = 100,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    if center_entity_id and center_entity_id in graph:
        undirected = graph.to_undirected(as_view=True)
        lengths = nx.single_source_shortest_path_length(undirected, center_entity_id, cutoff=depth)
        node_ids = list(lengths.keys())[:limit]
    else:
        # Pick highest-degree nodes first for clean summary views
        ranked = sorted(graph.degree(), key=lambda pair: pair[1], reverse=True)
        node_ids = [nid for nid, _ in ranked[:limit]]

    sub = graph.subgraph(node_ids)
    nodes = [dict(data) for _, data in sub.nodes(data=True)]
    edges = [dict(data) for _, _, _, data in sub.edges(keys=True, data=True)]
    return nodes, edges


def find_shortest_path(
    graph: nx.MultiDiGraph,
    source_id: str,
    target_id: str,
) -> list[str]:
    if source_id not in graph or target_id not in graph:
        return []
    undirected = graph.to_undirected(as_view=True)
    try:
        return list(nx.shortest_path(undirected, source=source_id, target=target_id))
    except nx.NetworkXNoPath:
        return []


def find_disconnected_entity_ids(graph: nx.MultiDiGraph) -> list[str]:
    return [nid for nid, deg in graph.degree() if deg == 0]
