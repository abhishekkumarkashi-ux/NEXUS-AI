import csv
import io
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.core.exceptions import BadRequestError
from app.services.sync_service import parse_markdown_metadata

CODE_EXTENSIONS = {
    ".py",
    ".ts",
    ".tsx",
    ".js",
    ".jsx",
    ".java",
    ".go",
    ".rs",
    ".c",
    ".cpp",
    ".h",
    ".sql",
    ".json",
    ".yaml",
    ".yml",
    ".toml",
    ".sh",
    ".html",
    ".css",
}

SUPPORTED_EXTENSIONS = {".md", ".markdown", ".txt", ".pdf", ".docx", ".csv"} | CODE_EXTENSIONS


@dataclass
class ExtractedDocument:
    title: str
    content: str
    source_type: str
    frontmatter: dict[str, Any] = field(default_factory=dict)
    tags: list[str] = field(default_factory=list)
    wikilinks: list[str] = field(default_factory=list)


def normalize_text(text: str) -> str:
    """Clean control characters and normalize whitespace while preserving Markdown structure."""
    cleaned = text.replace("\x00", "").replace("\r\n", "\n").replace("\r", "\n")
    # Collapse 3+ consecutive blank lines into 2
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def extract_from_bytes(filename: str, raw_bytes: bytes) -> ExtractedDocument:
    ext = Path(filename).suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise BadRequestError(
            f"Unsupported file type '{ext}'. Supported: {', '.join(sorted(SUPPORTED_EXTENSIONS))}"
        )

    title = Path(filename).stem or filename

    if ext in (".md", ".markdown"):
        text = normalize_text(_decode_utf8(raw_bytes, filename))
        fm, tags, wikilinks = parse_markdown_metadata(text)
        fm_title = fm.get("title")
        return ExtractedDocument(
            title=str(fm_title).strip() if fm_title else title,
            content=text,
            source_type="markdown",
            frontmatter=fm,
            tags=tags,
            wikilinks=wikilinks,
        )

    if ext == ".txt":
        text = normalize_text(_decode_utf8(raw_bytes, filename))
        return ExtractedDocument(title=title, content=text, source_type="text")

    if ext in CODE_EXTENSIONS:
        lang = ext.lstrip(".")
        code_text = normalize_text(_decode_utf8(raw_bytes, filename))
        return ExtractedDocument(
            title=filename,
            content=code_text,
            source_type="code",
            frontmatter={"language": lang, "filename": filename},
            tags=[f"lang/{lang}"],
        )

    if ext == ".csv":
        text = _extract_csv(raw_bytes, filename)
        return ExtractedDocument(
            title=title,
            content=text,
            source_type="csv",
            frontmatter={"filename": filename},
            tags=["data/csv"],
        )

    if ext == ".pdf":
        text = _extract_pdf(raw_bytes, filename)
        return ExtractedDocument(
            title=title,
            content=text,
            source_type="pdf",
            frontmatter={"filename": filename},
            tags=["doc/pdf"],
        )

    if ext == ".docx":
        text = _extract_docx(raw_bytes, filename)
        return ExtractedDocument(
            title=title,
            content=text,
            source_type="docx",
            frontmatter={"filename": filename},
            tags=["doc/docx"],
        )

    raise BadRequestError(f"Unsupported file type: {ext}")


def _decode_utf8(raw_bytes: bytes, filename: str) -> str:
    try:
        return raw_bytes.decode("utf-8")
    except UnicodeDecodeError:
        try:
            return raw_bytes.decode("latin-1")
        except UnicodeDecodeError as exc:
            raise BadRequestError(f"Unable to decode text file: {filename}") from exc


def _extract_csv(raw_bytes: bytes, filename: str) -> str:
    try:
        decoded = _decode_utf8(raw_bytes, filename)
        reader = csv.reader(io.StringIO(decoded))
        rows = [row for row in reader if any(cell.strip() for cell in row)]
        if not rows:
            return ""
        headers = rows[0]
        lines = [f"# {Path(filename).stem}", f"Columns: {', '.join(headers)}"]
        for idx, row in enumerate(rows[1:], start=1):
            pairs = [
                f"{headers[i] if i < len(headers) else f'col_{i}'}: {val}"
                for i, val in enumerate(row)
            ]
            lines.append(f"Row {idx}: " + " | ".join(pairs))
        return normalize_text("\n".join(lines))
    except Exception as exc:
        raise BadRequestError(f"Failed to parse CSV file '{filename}': {exc}") from exc


def _extract_pdf(raw_bytes: bytes, filename: str) -> str:
    try:
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(raw_bytes))
        pages = []
        for idx, page in enumerate(reader.pages, start=1):
            page_text = (page.extract_text() or "").strip()
            if page_text:
                pages.append(f"## Page {idx}\n{page_text}")
        return normalize_text("\n\n".join(pages))
    except Exception as exc:
        raise BadRequestError(f"Failed to parse PDF file '{filename}': {exc}") from exc


def _extract_docx(raw_bytes: bytes, filename: str) -> str:
    try:
        from docx import Document

        doc = Document(io.BytesIO(raw_bytes))
        parts: list[str] = []
        for para in doc.paragraphs:
            text = para.text.strip()
            if not text:
                continue
            style_name = (para.style.name or "").lower() if para.style else ""
            if style_name.startswith("heading"):
                level_str = "".join(ch for ch in style_name if ch.isdigit())
                level = min(max(int(level_str) if level_str else 2, 1), 6)
                parts.append(f"{'#' * level} {text}")
            else:
                parts.append(text)
        return normalize_text("\n\n".join(parts))
    except Exception as exc:
        raise BadRequestError(f"Failed to parse DOCX file '{filename}': {exc}") from exc
