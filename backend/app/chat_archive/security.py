import re
from urllib.parse import urlparse

from app.core.exceptions import BadRequestError

MAX_CAPTURE_BYTES = 5 * 1024 * 1024  # 5 MB per conversation capture
MAX_IMPORT_BYTES = 20 * 1024 * 1024  # 20 MB per export file upload

ALLOWED_PLATFORM_DOMAINS: dict[str, tuple[str, ...]] = {
    "chatgpt": ("chatgpt.com", "chat.openai.com"),
    "gemini": ("gemini.google.com",),
    "claude": ("claude.ai",),
    "copilot": ("copilot.microsoft.com",),
}

_CONTROL_CHAR_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def sanitize_text(value: str) -> str:
    return _CONTROL_CHAR_RE.sub("", value)


def validate_source_url(platform: str, url: str | None) -> str | None:
    if not url:
        return None
    cleaned = url.strip()
    if not cleaned:
        return None
    parsed = urlparse(cleaned)
    if parsed.scheme not in ("http", "https"):
        raise BadRequestError("source_url must use http:// or https://")
    host = (parsed.hostname or "").lower()
    allowed = ALLOWED_PLATFORM_DOMAINS.get(platform, ())
    if allowed and not any(host == d or host.endswith(f".{d}") for d in allowed):
        raise BadRequestError(f"source_url host '{host}' is not allowed for platform '{platform}'")
    # Strip fragment/query tracking parameters for canonical comparison while keeping safe path
    return canonicalize_url(cleaned)


def canonicalize_url(url: str | None) -> str | None:
    if not url:
        return None
    parsed = urlparse(url.strip())
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return None
    host = parsed.hostname.lower()
    path = re.sub(r"/+$", "", parsed.path or "")
    return f"{parsed.scheme}://{host}{path}"


def validate_safe_vault_relative_path(path: str) -> str:
    path = path.strip()
    if "\x00" in path or "\\" in path or path.startswith("/") or ".." in path.split("/"):
        raise BadRequestError("Invalid vault_relative_path")
    if re.match(r"^[a-zA-Z]:", path):
        raise BadRequestError("Absolute drive paths are not allowed")
    cleaned = path.strip()
    if not cleaned or not cleaned.endswith(".md"):
        raise BadRequestError("Archive vault_relative_path must point to a .md file")
    return cleaned
