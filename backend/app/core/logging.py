import json
import logging
import sys
from datetime import UTC, datetime
from typing import Any

from app.core.middleware import redact_sensitive_value


class StructuredJsonFormatter(logging.Formatter):
    """Structured JSON log formatter with automatic secret/token redaction."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": str(redact_sensitive_value(record.getMessage())),
        }
        if record.exc_info:
            payload["exception"] = str(redact_sensitive_value(self.formatException(record.exc_info)))
        if hasattr(record, "extra_data") and isinstance(record.extra_data, dict):
            payload["data"] = redact_sensitive_value(record.extra_data)
        return json.dumps(payload, default=str)


def configure_logging(level: str = "INFO") -> None:
    root = logging.getLogger()
    root.setLevel(getattr(logging, level.upper(), logging.INFO))
    if not root.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(StructuredJsonFormatter())
        root.addHandler(handler)
    else:
        for handler in root.handlers:
            handler.setFormatter(StructuredJsonFormatter())
