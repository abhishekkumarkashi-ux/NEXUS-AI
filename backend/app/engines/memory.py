import math
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal

MemoryCategory = Literal["semantic", "episodic", "procedural", "project"]

_WORD_RE = re.compile(r"[a-zA-Z0-9_]+")
_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "been", "by", "for", "from", "has",
    "have", "in", "into", "is", "it", "its", "of", "on", "or", "that", "the", "their",
    "this", "to", "use", "using", "was", "were", "will", "with", "we", "our", "you",
}

_PROCEDURAL_CUES = (
    "step ", "steps:", "how to", "workflow", "procedure", "instructions",
    "run ", "execute ", "install ", "configure ", "deploy ", "checklist",
    "first,", "then ", "finally,", "1. ", "2. ",
)
_PROJECT_CUES = (
    "objective", "goal", "milestone", "blocker", "blocked by", "architecture",
    "roadmap", "phase ", "deadline", "sprint", "task:", "todo:", "lesson learned",
    "progress", "status:", "deliverable",
)
_EPISODIC_CUES = (
    "decided", "decision:", "meeting", "learned", "discovered", "observed",
    "yesterday", "today", "incident", "retrospective", "migrated", "switched",
    "experiment", "encountered", "resolved",
)
_NEGATION_TOKENS = {"not", "never", "avoid", "deprecated", "disabled", "disable", "forbidden", "no", "dont", "don't", "cannot"}
_AFFIRMATION_TOKENS = {"always", "recommended", "enabled", "enable", "required", "must", "prefer", "use", "yes"}


@dataclass(frozen=True)
class MemoryScoreWeights:
    importance: float = 0.30
    recency: float = 0.20
    access_frequency: float = 0.15
    relevance: float = 0.10
    confidence: float = 0.15
    source_reliability: float = 0.10

    def normalized(self) -> dict[str, float]:
        total = (
            self.importance
            + self.recency
            + self.access_frequency
            + self.relevance
            + self.confidence
            + self.source_reliability
        )
        if total <= 0:
            total = 1.0
        return {
            "importance": self.importance / total,
            "recency": self.recency / total,
            "access_frequency": self.access_frequency / total,
            "relevance": self.relevance / total,
            "confidence": self.confidence / total,
            "source_reliability": self.source_reliability / total,
        }


@dataclass
class ExtractedMemoryCandidate:
    category: MemoryCategory
    title: str
    content: str
    summary: str
    excerpt: str
    importance: float
    confidence: float
    source_reliability: float
    tags: list[str] = field(default_factory=list)


@dataclass
class ConflictMatch:
    reason: str
    similarity: float
    evidence_a: str
    evidence_b: str


def _ensure_utc(dt: datetime | None) -> datetime:
    if dt is None:
        return datetime.now(UTC)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def content_tokens(text: str) -> set[str]:
    return {
        t.lower()
        for t in _WORD_RE.findall(text)
        if len(t) > 2 and t.lower() not in _STOPWORDS
    }


def jaccard_similarity(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    union = a | b
    return len(a & b) / len(union) if union else 0.0


def compute_recency_score(
    last_active_at: datetime | None,
    now: datetime | None = None,
    half_life_days: float = 90.0,
    is_pinned: bool = False,
) -> float:
    if is_pinned:
        return 1.0
    ref_now = _ensure_utc(now)
    ref_then = _ensure_utc(last_active_at)
    age_days = max(0.0, (ref_now - ref_then).total_seconds() / 86400.0)
    if half_life_days <= 0:
        return 1.0
    decay = math.exp(-math.log(2.0) * (age_days / half_life_days))
    return round(max(0.05, min(1.0, decay)), 4)


def compute_access_frequency_score(access_count: int, saturation_count: int = 20) -> float:
    if access_count <= 0:
        return 0.0
    return round(min(1.0, math.log1p(access_count) / math.log1p(saturation_count)), 4)


def compute_composite_score(
    *,
    importance: float,
    recency: float,
    access_count: int,
    confidence: float,
    source_reliability: float,
    relevance: float = 0.5,
    weights: MemoryScoreWeights | None = None,
) -> tuple[float, dict[str, Any]]:
    w = (weights or MemoryScoreWeights()).normalized()
    factors = {
        "importance": round(max(0.0, min(1.0, importance)), 4),
        "recency": round(max(0.0, min(1.0, recency)), 4),
        "access_frequency": compute_access_frequency_score(access_count),
        "relevance": round(max(0.0, min(1.0, relevance)), 4),
        "confidence": round(max(0.0, min(1.0, confidence)), 4),
        "source_reliability": round(max(0.0, min(1.0, source_reliability)), 4),
    }
    score = sum(factors[k] * w[k] for k in w)
    composite = round(max(0.0, min(1.0, score)), 4)
    return composite, {
        "factors": factors,
        "weights": {k: round(v, 4) for k, v in w.items()},
        "composite_score": composite,
    }


def classify_memory_category(text: str, heading: str = "") -> MemoryCategory:
    combined = f"{heading}\n{text}".lower()
    scores: dict[MemoryCategory, int] = {
        "procedural": sum(1 for cue in _PROCEDURAL_CUES if cue in combined),
        "project": sum(1 for cue in _PROJECT_CUES if cue in combined),
        "episodic": sum(1 for cue in _EPISODIC_CUES if cue in combined),
        "semantic": 1,  # Default prior for definitions/facts/concepts
    }
    # Prefer specific category when cues match strongly
    best_cat: MemoryCategory = "semantic"
    best_score = scores["semantic"]
    for cat in ("project", "procedural", "episodic"):
        if scores[cat] > best_score:
            best_score = scores[cat]
            best_cat = cat
    return best_cat


def extract_memories_from_text(
    title: str,
    content: str,
    base_tags: list[str] | None = None,
    source_reliability: float = 0.85,
) -> list[ExtractedMemoryCandidate]:
    """
    Deterministic structured memory extractor producing typed, provenance-backed
    candidates across Semantic, Episodic, Procedural, and Project categories.
    """
    cleaned = re.sub(r"\A---\r?\n.*?\r?\n---(?:\r?\n|\Z)", "", content, flags=re.DOTALL).strip()
    if not cleaned:
        return []

    candidates: list[ExtractedMemoryCandidate] = []
    heading = title
    buffer: list[str] = []

    def flush_block() -> None:
        text = "\n".join(buffer).strip()
        buffer.clear()
        if len(text) < 20:
            return
        category = classify_memory_category(text, heading=heading)
        first_line = next((ln.strip().lstrip("-* ").strip() for ln in text.splitlines() if ln.strip()), heading)
        mem_title = heading.strip() if heading and heading != title else first_line[:120]
        if len(mem_title) < 4:
            mem_title = title[:120]
        summary = text[:200].replace("\n", " ").strip()
        importance = 0.72 if category in ("project", "procedural") else (0.65 if category == "episodic" else 0.60)
        if any(k in text.lower() for k in ("critical", "important", "architecture", "decision", "must")):
            importance = min(0.95, importance + 0.12)
        confidence = 0.80 if len(text) >= 60 else 0.70
        candidates.append(
            ExtractedMemoryCandidate(
                category=category,
                title=mem_title[:280],
                content=text,
                summary=summary,
                excerpt=text[:300],
                importance=round(importance, 2),
                confidence=round(confidence, 2),
                source_reliability=round(source_reliability, 2),
                tags=sorted(set(base_tags or []) | {f"memory/{category}"}),
            )
        )

    for raw_line in cleaned.splitlines():
        line = raw_line.strip()
        heading_match = re.match(r"^#{1,6}\s+(.*)$", line)
        if heading_match:
            flush_block()
            heading = heading_match.group(1).strip()
            continue
        if not line:
            flush_block()
            continue
        buffer.append(raw_line)
    flush_block()

    # Cap excessive fragmentation per note
    return candidates[:25]


def _polarity(tokens: set[str]) -> str:
    neg = len(tokens & _NEGATION_TOKENS)
    pos = len(tokens & _AFFIRMATION_TOKENS)
    if neg > 0 and pos == 0:
        return "negative"
    if neg > 0 and pos > 0:
        # e.g., "do not use", "must never"
        return "negative"
    if pos > 0:
        return "positive"
    return "neutral"


def _raw_words(text: str) -> set[str]:
    return {w.lower() for w in _WORD_RE.findall(text)}


def detect_memory_conflict(
    title_a: str,
    content_a: str,
    title_b: str,
    content_b: str,
) -> ConflictMatch | None:
    """
    Detect likely contradictions between two memories sharing a common topic:
    1. Opposite polarity (affirmative vs negative/deprecated/never/avoid).
    2. Conflicting numeric/version assignments on a shared subject.
    """
    toks_a = content_tokens(f"{title_a} {content_a}")
    toks_b = content_tokens(f"{title_b} {content_b}")
    # Ignore pure negation/affirmation words for topic overlap
    topic_a = toks_a - _NEGATION_TOKENS - _AFFIRMATION_TOKENS
    topic_b = toks_b - _NEGATION_TOKENS - _AFFIRMATION_TOKENS
    sim = jaccard_similarity(topic_a, topic_b)
    if sim < 0.30:
        return None

    pol_a = _polarity(_raw_words(content_a))
    pol_b = _polarity(_raw_words(content_b))
    if {pol_a, pol_b} == {"positive", "negative"}:
        return ConflictMatch(
            reason=f"Conflicting polarity detected on overlapping topic (similarity={sim:.2f}).",
            similarity=round(sim, 4),
            evidence_a=content_a[:240],
            evidence_b=content_b[:240],
        )

    # Check conflicting explicit numeric/version claims on high-overlap statements
    if sim >= 0.45:
        nums_a = set(re.findall(r"\b\d+(?:\.\d+)?\b", content_a))
        nums_b = set(re.findall(r"\b\d+(?:\.\d+)?\b", content_b))
        if nums_a and nums_b and nums_a.isdisjoint(nums_b):
            return ConflictMatch(
                reason=(
                    f"Conflicting numeric/version values ({', '.join(sorted(nums_a))} vs "
                    f"{', '.join(sorted(nums_b))}) on overlapping topic (similarity={sim:.2f})."
                ),
                similarity=round(sim, 4),
                evidence_a=content_a[:240],
                evidence_b=content_b[:240],
            )

    return None


def find_overlapping_memory_pairs(
    items: list[tuple[str, str, str, str]], min_similarity: float = 0.55
) -> list[tuple[str, str, float]]:
    """
    Given list of (memory_id, category, title, content), return overlapping pairs
    within the same category suitable for consolidation review suggestions.
    """
    pairs: list[tuple[str, str, float]] = []
    tokenized = [
        (mid, cat, content_tokens(f"{title} {content}")) for mid, cat, title, content in items
    ]
    for i in range(len(tokenized)):
        id_a, cat_a, tok_a = tokenized[i]
        for j in range(i + 1, len(tokenized)):
            id_b, cat_b, tok_b = tokenized[j]
            if cat_a != cat_b:
                continue
            sim = jaccard_similarity(tok_a, tok_b)
            if sim >= min_similarity:
                pairs.append((id_a, id_b, round(sim, 4)))
    pairs.sort(key=lambda p: p[2], reverse=True)
    return pairs
