from datetime import UTC, datetime, timedelta

BASE_BACKOFF_SECONDS = 15
MAX_BACKOFF_SECONDS = 3600


def compute_next_retry(attempts: int, now: datetime | None = None) -> datetime:
    """Bounded exponential backoff for failed Obsidian vault delivery attempts."""
    ref = now or datetime.now(UTC)
    delay = min(MAX_BACKOFF_SECONDS, BASE_BACKOFF_SECONDS * (2 ** max(0, attempts - 1)))
    return ref + timedelta(seconds=delay)
