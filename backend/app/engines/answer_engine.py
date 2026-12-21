"""Deterministic, model-independent extractive answer engine.

Constructs evidence-backed answers exclusively from verified retrieved chunks
and source note metadata — with zero generative LLM calls, zero external network
access, and zero invented facts, definitions, examples, or code.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from app.engines.retrieval import RetrievalCandidate

# Preserves technical tokens such as C++, C#, .NET, SQL, BFS, DFS, API, HTTP, snake_case.
_TECH_TOKEN_RE = re.compile(r"[a-zA-Z0-9_]+(?:\+\+|#)?|\.[a-zA-Z][a-zA-Z0-9_]*")
_QUOTED_PHRASE_RE = re.compile(r'"([^"]+)"')
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")
_FENCE_RE = re.compile(r"```([a-zA-Z0-9_+-]*)\r?\n([\s\S]*?)```")
_COMPARISON_RE = re.compile(
    r"\b(?:compare|difference between|differences between|versus|vs\.?)\b",
    re.IGNORECASE,
)

_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "between", "by", "can", "compare",
    "contain", "contains", "could", "describe", "did", "difference", "differences",
    "do", "does", "explain", "find", "for", "from", "give", "had", "has", "have",
    "help", "helps", "how", "in", "is", "it", "its", "list", "me", "my", "note",
    "notes", "of", "on", "or", "please", "say", "says", "should", "show", "tell",
    "that", "the", "this", "titled", "to", "use", "used", "using", "versus", "vs",
    "what", "when", "where", "which", "who", "why", "will", "with", "would", "you",
    "about",
}


def extract_technical_tokens(text: str) -> list[str]:
    """Tokenize text while preserving C++, C#, acronyms, and identifiers."""
    out: list[str] = []
    for raw in _TECH_TOKEN_RE.findall(text):
        tok = raw.lower()
        if len(tok) > 1 or tok in {"c"}:
            # Keep single-letter "c" only if not standalone stop-like usage; C++ stays "c++"
            if tok == "c":
                continue
            out.append(tok)
    return out


def _meaningful_tokens(text: str) -> set[str]:
    raw = extract_technical_tokens(text)
    filtered = {t for t in raw if t not in _STOPWORDS}
    return filtered if filtered else set(raw)


def _normalize_for_dedup(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9_+#]+", " ", text.lower())).strip()


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


@dataclass(frozen=True)
class AnswerScoringWeights:
    """Normalized, interpretable scoring weights for extractive sentence ranking."""

    query_overlap: float = 0.30
    phrase_match: float = 0.12
    retrieval_score: float = 0.18
    keyword_score: float = 0.12
    vector_score: float = 0.08
    heading_match: float = 0.10
    source_confidence: float = 0.05
    completeness: float = 0.05
    duplicate_penalty: float = 0.25

    def normalized_positive_sum(self) -> float:
        return (
            self.query_overlap
            + self.phrase_match
            + self.retrieval_score
            + self.keyword_score
            + self.vector_score
            + self.heading_match
            + self.source_confidence
            + self.completeness
        ) or 1.0


@dataclass
class EvidenceUnit:
    """Atomic extracted sentence, list item, or fenced code block."""

    text: str
    kind: str  # "prose" | "list" | "code"
    language: str
    label: str
    note_id: str
    chunk_id: str
    relative_path: str
    title: str
    heading_hierarchy: str
    chunk_order: int
    unit_order: int
    retrieval_score: float
    keyword_score: float
    vector_score: float
    source_confidence: float
    score: float = 0.0
    score_breakdown: dict[str, float] = field(default_factory=dict)


@dataclass
class SubquestionCoverage:
    subquestion: str
    covered: bool
    citation_labels: list[str]
    best_overlap: float


@dataclass
class ExtractiveAnswerResult:
    answer: str
    answer_mode: str
    answer_engine: str
    sufficient_evidence: bool
    evidence: list[EvidenceUnit]
    subquestion_coverage: list[SubquestionCoverage]
    explanation: str


def _parse_chunk_units(
    cand: RetrievalCandidate,
    label: str,
    chunk_order: int,
    source_confidence: float,
) -> list[EvidenceUnit]:
    """Split a retrieved chunk into atomic prose sentences, list items, and code blocks."""
    units: list[EvidenceUnit] = []
    content = cand.content or ""
    cursor = 0
    order = 0

    def add_prose_segment(segment: str) -> None:
        nonlocal order
        for raw_line in segment.splitlines():
            line = raw_line.strip()
            if not line:
                continue
            # Skip bare Markdown heading markers (heading text is kept in heading_hierarchy)
            if re.match(r"^#{1,6}\s+", line):
                continue
            # List items remain intact so bullet meaning is preserved
            if re.match(r"^(?:[-*+]|\d+\.)\s+", line):
                cleaned = re.sub(r"^(?:[-*+]|\d+\.)\s+", "", line).strip()
                if cleaned:
                    units.append(
                        EvidenceUnit(
                            text=cleaned,
                            kind="list",
                            language="",
                            label=label,
                            note_id=cand.note_id,
                            chunk_id=cand.chunk_id,
                            relative_path=cand.relative_path,
                            title=cand.title,
                            heading_hierarchy=cand.heading_hierarchy,
                            chunk_order=chunk_order,
                            unit_order=order,
                            retrieval_score=cand.rerank_score,
                            keyword_score=cand.keyword_score,
                            vector_score=cand.vector_score,
                            source_confidence=source_confidence,
                        )
                    )
                    order += 1
                continue
            # Split normal prose into sentences
            for sent in _SENTENCE_SPLIT_RE.split(line):
                cleaned = sent.strip()
                if cleaned:
                    units.append(
                        EvidenceUnit(
                            text=cleaned,
                            kind="prose",
                            language="",
                            label=label,
                            note_id=cand.note_id,
                            chunk_id=cand.chunk_id,
                            relative_path=cand.relative_path,
                            title=cand.title,
                            heading_hierarchy=cand.heading_hierarchy,
                            chunk_order=chunk_order,
                            unit_order=order,
                            retrieval_score=cand.rerank_score,
                            keyword_score=cand.keyword_score,
                            vector_score=cand.vector_score,
                            source_confidence=source_confidence,
                        )
                    )
                    order += 1

    for match in _FENCE_RE.finditer(content):
        add_prose_segment(content[cursor : match.start()])
        lang = (match.group(1) or "").strip()
        code_body = match.group(2).strip("\r\n")
        if code_body.strip():
            units.append(
                EvidenceUnit(
                    text=code_body,
                    kind="code",
                    language=lang,
                    label=label,
                    note_id=cand.note_id,
                    chunk_id=cand.chunk_id,
                    relative_path=cand.relative_path,
                    title=cand.title,
                    heading_hierarchy=cand.heading_hierarchy,
                    chunk_order=chunk_order,
                    unit_order=order,
                    retrieval_score=cand.rerank_score,
                    keyword_score=cand.keyword_score,
                    vector_score=cand.vector_score,
                    source_confidence=source_confidence,
                )
            )
            order += 1
        cursor = match.end()

    add_prose_segment(content[cursor:])
    return units


def _split_subquestions(question: str) -> list[str]:
    """Deterministically split explicit multi-part questions."""
    parts = [p.strip() for p in re.split(r"\?+", question) if p.strip()]
    if len(parts) > 1:
        return [p + "?" for p in parts]
    return [question.strip()]


def _extract_comparison_terms(question: str) -> list[str]:
    """Extract candidate sides for explicit comparison questions."""
    if not _COMPARISON_RE.search(question):
        return []
    m = re.search(
        r"(?:compare|difference(?:s)? between)\s+(.+?)\s+(?:and|vs\.?|versus)\s+(.+?)(?:\?|$)",
        question,
        re.IGNORECASE,
    )
    if m:
        return [m.group(1).strip(), m.group(2).strip()]
    m2 = re.search(r"(.+?)\s+(?:vs\.?|versus)\s+(.+?)(?:\?|$)", question, re.IGNORECASE)
    if m2:
        return [m2.group(1).strip(), m2.group(2).strip()]
    return []


def _completeness_score(unit: EvidenceUnit) -> float:
    if unit.kind == "code":
        lines = [ln for ln in unit.text.splitlines() if ln.strip()]
        return 0.85 if 1 <= len(lines) <= 40 else 0.55
    words = unit.text.split()
    n = len(words)
    if n < 3:
        return 0.2
    if 5 <= n <= 45:
        return 1.0
    if n < 5:
        return 0.6
    return 0.75


def _score_unit(
    unit: EvidenceUnit,
    query_tokens: set[str],
    phrases: list[str],
    weights: AnswerScoringWeights,
) -> None:
    unit_tokens = _meaningful_tokens(unit.text)
    overlap = len(query_tokens & unit_tokens) / max(1, len(query_tokens)) if query_tokens else 0.0

    text_lower = unit.text.lower()
    if phrases:
        phrase_hits = sum(1 for p in phrases if p in text_lower)
        phrase_score = min(1.0, phrase_hits / len(phrases))
    else:
        phrase_score = 0.0

    heading_tokens = _meaningful_tokens(f"{unit.title} {unit.heading_hierarchy}")
    heading_overlap = (
        len(query_tokens & heading_tokens) / max(1, len(query_tokens)) if query_tokens else 0.0
    )

    completeness = _completeness_score(unit)
    norm_denom = weights.normalized_positive_sum()

    raw_score = (
        weights.query_overlap * overlap
        + weights.phrase_match * phrase_score
        + weights.retrieval_score * max(0.0, min(1.0, unit.retrieval_score))
        + weights.keyword_score * max(0.0, min(1.0, unit.keyword_score))
        + weights.vector_score * max(0.0, min(1.0, unit.vector_score))
        + weights.heading_match * heading_overlap
        + weights.source_confidence * max(0.0, min(1.0, unit.source_confidence))
        + weights.completeness * completeness
    ) / norm_denom

    unit.score = round(max(0.0, min(1.0, raw_score)), 4)
    unit.score_breakdown = {
        "query_overlap": round(overlap, 4),
        "phrase_match": round(phrase_score, 4),
        "retrieval_score": round(unit.retrieval_score, 4),
        "keyword_score": round(unit.keyword_score, 4),
        "vector_score": round(unit.vector_score, 4),
        "heading_match": round(heading_overlap, 4),
        "source_confidence": round(unit.source_confidence, 4),
        "completeness": round(completeness, 4),
    }


def _deduplicate_and_select(
    units: list[EvidenceUnit],
    max_prose: int,
    max_code: int,
    duplicate_penalty: float,
) -> list[EvidenceUnit]:
    """Select top unique evidence units with exact dedup and Jaccard overlap penalty."""
    remaining = sorted(
        units,
        key=lambda u: (u.score, -u.chunk_order, -u.unit_order),
        reverse=True,
    )
    selected: list[EvidenceUnit] = []
    seen_exact: set[str] = set()
    selected_token_sets: list[set[str]] = []
    prose_count = 0
    code_count = 0

    for unit in remaining:
        norm = _normalize_for_dedup(unit.text)
        if not norm or norm in seen_exact:
            continue
        if unit.kind == "code" and code_count >= max_code:
            continue
        if unit.kind != "code" and prose_count >= max_prose:
            continue

        toks = _meaningful_tokens(unit.text)
        max_sim = max((_jaccard(toks, prev) for prev in selected_token_sets), default=0.0)
        if unit.kind != "code" and max_sim >= 0.82:
            continue
        if max_sim > 0.45:
            unit.score = round(max(0.0, unit.score - duplicate_penalty * max_sim), 4)

        seen_exact.add(norm)
        selected_token_sets.append(toks)
        selected.append(unit)
        if unit.kind == "code":
            code_count += 1
        else:
            prose_count += 1

        if prose_count >= max_prose and code_count >= max_code:
            break

    # Preserve source note / chunk reading order among selected items for clarity
    selected.sort(key=lambda u: (u.chunk_order, u.unit_order))
    return selected


def _is_programming_question(question: str) -> bool:
    return bool(
        re.search(
            r"\b(code|example|examples|implement|implementation|snippet|syntax|function|class|array|algorithm|c\+\+|c#|python|sql|javascript|typescript)\b",
            question,
            re.IGNORECASE,
        )
    )


class ExtractiveAnswerEngine:
    """Standalone deterministic extractive answer constructor.

    Never makes network requests and never acts as a generative LLM provider.
    """

    engine_name = "extractive_engine"
    answer_mode = "extractive"

    def __init__(
        self,
        weights: AnswerScoringWeights | None = None,
        max_prose_units: int = 5,
        max_code_blocks: int = 2,
    ) -> None:
        self.weights = weights or AnswerScoringWeights()
        self.max_prose_units = max_prose_units
        self.max_code_blocks = max_code_blocks

    def build_answer(
        self,
        *,
        question: str,
        rewritten_query: str,
        candidates: list[RetrievalCandidate],
        citation_labels_by_chunk: dict[str, str],
        source_confidence_by_note: dict[str, float] | None = None,
    ) -> ExtractiveAnswerResult:
        if not candidates or not citation_labels_by_chunk:
            return ExtractiveAnswerResult(
                answer=(
                    "Insufficient evidence in your vault to answer this question reliably. "
                    "Try indexing more relevant notes or broadening your query."
                ),
                answer_mode=self.answer_mode,
                answer_engine=self.engine_name,
                sufficient_evidence=False,
                evidence=[],
                subquestion_coverage=[],
                explanation="No retrieved vault chunks met the citation and relevance threshold.",
            )

        q_tokens = _meaningful_tokens(question)
        rw_tokens = _meaningful_tokens(rewritten_query)
        combined_tokens = q_tokens | rw_tokens
        phrases = [p.strip().lower() for p in _QUOTED_PHRASE_RE.findall(question) if p.strip()]
        conf_map = source_confidence_by_note or {}

        all_units: list[EvidenceUnit] = []
        for idx, cand in enumerate(candidates):
            label = citation_labels_by_chunk.get(cand.chunk_id)
            if not label:
                continue
            conf = float(conf_map.get(cand.note_id, 1.0))
            parsed = _parse_chunk_units(cand, label=label, chunk_order=idx, source_confidence=conf)
            for unit in parsed:
                _score_unit(unit, combined_tokens, phrases, self.weights)
                all_units.append(unit)

        if not all_units:
            return ExtractiveAnswerResult(
                answer=(
                    "Insufficient evidence in your vault to answer this question reliably. "
                    "Matched notes contained no extractable prose or code blocks."
                ),
                answer_mode=self.answer_mode,
                answer_engine=self.engine_name,
                sufficient_evidence=False,
                evidence=[],
                subquestion_coverage=[],
                explanation="Retrieved chunks contained no extractable text units.",
            )

        # Evaluate multi-part question coverage
        subqs = _split_subquestions(question)
        coverage: list[SubquestionCoverage] = []
        if len(subqs) > 1:
            for sq in subqs:
                sq_toks = _meaningful_tokens(sq)
                best_ov = 0.0
                hit_labels: list[str] = []
                for unit in all_units:
                    ov = (
                        len(sq_toks & _meaningful_tokens(unit.text)) / max(1, len(sq_toks))
                        if sq_toks
                        else 0.0
                    )
                    if ov > best_ov:
                        best_ov = ov
                    if ov >= 0.34 and unit.label not in hit_labels:
                        hit_labels.append(unit.label)
                coverage.append(
                    SubquestionCoverage(
                        subquestion=sq,
                        covered=bool(hit_labels),
                        citation_labels=hit_labels[:3],
                        best_overlap=round(best_ov, 4),
                    )
                )

        is_prog = _is_programming_question(question)
        max_code = self.max_code_blocks if is_prog else 1
        # Prioritize units matching query terms; for programming questions keep code blocks
        # from matching headings/chunks even when identifiers are abbreviated (e.g. `freq`).
        matching_units = [
            u
            for u in all_units
            if u.score_breakdown.get("query_overlap", 0.0) > 0
            or (is_prog and u.kind == "code" and u.score_breakdown.get("heading_match", 0.0) > 0)
        ]
        pool = matching_units if matching_units else all_units

        # Comparison question support: pull at least one unit from each side when available
        comp_sides = _extract_comparison_terms(question)
        if comp_sides:
            side_blocks: list[str] = []
            selected: list[EvidenceUnit] = []
            for side in comp_sides:
                side_toks = _meaningful_tokens(side)
                side_units = [
                    u for u in all_units if side_toks & _meaningful_tokens(f"{u.title} {u.text}")
                ]
                side_selected = _deduplicate_and_select(
                    side_units,
                    max_prose=max(2, self.max_prose_units // len(comp_sides)),
                    max_code=1,
                    duplicate_penalty=self.weights.duplicate_penalty,
                )
                if side_selected:
                    side_blocks.append(f"**{side}**:")
                    for u in side_selected:
                        if u.kind == "code":
                            side_blocks.append(f"```{u.language}\n{u.text}\n``` [{u.label}]")
                        else:
                            side_blocks.append(f"- {u.text} [{u.label}]")
                    selected.extend(side_selected)
                else:
                    side_blocks.append(f"**{side}**: No direct evidence found in indexed notes.")
            if selected:
                return ExtractiveAnswerResult(
                    answer="Based on your indexed notes (extractive comparison):\n" + "\n".join(side_blocks),
                    answer_mode=self.answer_mode,
                    answer_engine=self.engine_name,
                    sufficient_evidence=True,
                    evidence=selected,
                    subquestion_coverage=coverage,
                    explanation="Assembled verbatim evidence for each compared concept from retrieved notes.",
                )

        selected = _deduplicate_and_select(
            pool,
            max_prose=self.max_prose_units,
            max_code=max_code,
            duplicate_penalty=self.weights.duplicate_penalty,
        )
        if not selected:
            return ExtractiveAnswerResult(
                answer=(
                    "Insufficient evidence in your vault to answer this question reliably. "
                    "Try indexing more relevant notes or broadening your query."
                ),
                answer_mode=self.answer_mode,
                answer_engine=self.engine_name,
                sufficient_evidence=False,
                evidence=[],
                subquestion_coverage=coverage,
                explanation="No unique evidence units remained after deduplication.",
            )

        lines: list[str] = ["Based on your indexed notes:"]
        for unit in selected:
            if unit.kind == "code":
                lines.append(f"```{unit.language}\n{unit.text}\n``` [{unit.label}]")
            else:
                lines.append(f"- {unit.text} [{unit.label}]")

        if coverage:
            missing = [c.subquestion for c in coverage if not c.covered]
            if missing:
                lines.append("\nMissing vault evidence for: " + "; ".join(missing))

        return ExtractiveAnswerResult(
            answer="\n".join(lines),
            answer_mode=self.answer_mode,
            answer_engine=self.engine_name,
            sufficient_evidence=True,
            evidence=selected,
            subquestion_coverage=coverage,
            explanation=(
                "Answer assembled deterministically from highest-scoring verbatim sentences "
                "and code blocks retrieved via hybrid search."
            ),
        )


def serialize_evidence_units(units: list[EvidenceUnit]) -> list[dict[str, Any]]:
    return [
        {
            "text": u.text,
            "kind": u.kind,
            "language": u.language,
            "label": u.label,
            "note_id": u.note_id,
            "chunk_id": u.chunk_id,
            "relative_path": u.relative_path,
            "title": u.title,
            "heading_hierarchy": u.heading_hierarchy,
            "score": u.score,
            "score_breakdown": u.score_breakdown,
        }
        for u in units
    ]
