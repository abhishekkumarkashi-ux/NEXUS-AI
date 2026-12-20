import re
from dataclasses import dataclass

from app.services.workspace_service import compute_content_hash

_HEADING_RE = re.compile(r"^(#{1,6})\s+(.*)$")
_FRONTMATTER_RE = re.compile(r"\A---\r?\n.*?\r?\n---(?:\r?\n|\Z)", re.DOTALL)
_TOKEN_RE = re.compile(r"\S+")


@dataclass
class TextChunk:
    chunk_index: int
    heading_hierarchy: str
    content: str
    content_hash: str
    token_count: int


def estimate_token_count(text: str) -> int:
    """Fast, deterministic word/subword token approximation (zero downloads)."""
    words = _TOKEN_RE.findall(text)
    if not words:
        return 0
    # Typical BPE factor ~1.3 tokens per whitespace-separated word for mixed prose/code
    return max(1, int(round(len(words) * 1.25)))


def _split_words_with_overlap(
    text: str, chunk_size_tokens: int, overlap_tokens: int
) -> list[str]:
    words = text.split()
    if not words:
        return []
    max_words = max(16, int(chunk_size_tokens / 1.25))
    overlap_words = max(0, min(int(overlap_tokens / 1.25), max_words // 2))
    if len(words) <= max_words:
        return [" ".join(words)]

    chunks: list[str] = []
    start = 0
    step = max(1, max_words - overlap_words)
    while start < len(words):
        window = words[start : start + max_words]
        chunks.append(" ".join(window))
        if start + max_words >= len(words):
            break
        start += step
    return chunks


def chunk_document(
    content: str,
    chunk_size_tokens: int = 512,
    chunk_overlap_tokens: int = 64,
) -> list[TextChunk]:
    """
    Heading-aware, token-aware Markdown chunker.
    Preserves hierarchical heading breadcrumbs (e.g. 'Root > Section > Sub').
    """
    body = _FRONTMATTER_RE.sub("", content).strip()
    if not body:
        return []

    sections: list[tuple[str, str]] = []
    heading_stack: list[tuple[int, str]] = []
    current_lines: list[str] = []
    in_code_fence = False

    def flush_section() -> None:
        text = "\n".join(current_lines).strip()
        if text:
            hierarchy = " > ".join(title for _, title in heading_stack)
            sections.append((hierarchy, text))
        current_lines.clear()

    for line in body.splitlines():
        if line.strip().startswith("```"):
            in_code_fence = not in_code_fence
            current_lines.append(line)
            continue

        if not in_code_fence:
            heading_match = _HEADING_RE.match(line.strip())
            if heading_match:
                flush_section()
                level = len(heading_match.group(1))
                title = heading_match.group(2).strip()
                while heading_stack and heading_stack[-1][0] >= level:
                    heading_stack.pop()
                heading_stack.append((level, title))
                current_lines.append(line)
                continue

        current_lines.append(line)

    flush_section()

    chunks: list[TextChunk] = []
    for hierarchy, section_text in sections:
        est = estimate_token_count(section_text)
        if est <= chunk_size_tokens:
            pieces = [section_text]
        else:
            pieces = _split_words_with_overlap(
                section_text, chunk_size_tokens, chunk_overlap_tokens
            )
        for piece in pieces:
            cleaned = piece.strip()
            if not cleaned:
                continue
            chunks.append(
                TextChunk(
                    chunk_index=len(chunks),
                    heading_hierarchy=hierarchy,
                    content=cleaned,
                    content_hash=compute_content_hash(cleaned),
                    token_count=estimate_token_count(cleaned),
                )
            )
    return chunks
