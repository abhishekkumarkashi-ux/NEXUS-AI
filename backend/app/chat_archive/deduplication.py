import hashlib
import json

from app.chat_archive.schemas import ArchiveMessage, ChatCaptureRequest
from app.chat_archive.security import canonicalize_url


def compute_content_fingerprint(messages: list[ArchiveMessage]) -> str:
    """Deterministic SHA-256 over ordered message roles and content blocks."""
    ordered = sorted(messages, key=lambda m: (m.sequence, m.message_id))
    canonical = [
        {
            "role": m.role,
            "seq": m.sequence,
            "blocks": [
                {
                    "type": b.type,
                    "text": b.text,
                    "language": b.language,
                    "label": b.label or "",
                    "ref": b.reference_url or "",
                }
                for b in m.blocks
            ],
        }
        for m in ordered
    ]
    encoded = json.dumps(canonical, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def derive_stable_archive_id(payload: ChatCaptureRequest) -> str:
    """Identity priority:
    1. Platform + original platform conversation ID
    2. Canonical source URL
    3. Stable fallback fingerprint from platform + first user/assistant content (NEVER title alone)
    """
    if payload.archive_id and payload.archive_id.strip():
        return payload.archive_id.strip()[:128]

    if payload.source_conversation_id and payload.source_conversation_id.strip():
        raw = f"{payload.platform}:id:{payload.source_conversation_id.strip()}"
        return f"{payload.platform}-{hashlib.sha256(raw.encode('utf-8')).hexdigest()[:24]}"

    canon_url = canonicalize_url(payload.source_url)
    if canon_url:
        raw = f"{payload.platform}:url:{canon_url}"
        return f"{payload.platform}-{hashlib.sha256(raw.encode('utf-8')).hexdigest()[:24]}"

    # Fallback fingerprint uses first 2 ordered messages + platform (never title alone)
    ordered = sorted(payload.messages, key=lambda m: (m.sequence, m.message_id))[:2]
    seed_parts = [
        f"{m.role}:{' '.join(b.text[:240] for b in m.blocks)}" for m in ordered
    ]
    raw = f"{payload.platform}:fp:{'|'.join(seed_parts)}"
    return f"{payload.platform}-{hashlib.sha256(raw.encode('utf-8')).hexdigest()[:24]}"
