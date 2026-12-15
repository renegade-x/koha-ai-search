"""Application logging with secret redaction.

Every log record passes through RedactingFilter, which replaces the current values of
the secret environment variables with [REDACTED]. This is a safety net: code should
never log secrets in the first place.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

from kohasearch.config import SECRET_ENV_NAMES

REDACTED = "[REDACTED]"


def redact(text: str) -> str:
    """Replace any current secret value found in text with [REDACTED]."""
    for name in SECRET_ENV_NAMES:
        value = os.environ.get(name, "")
        if len(value) >= 4 and value in text:
            text = text.replace(value, REDACTED)
    return text


class RedactingFilter(logging.Filter):
    """Logging filter that redacts secret values from the formatted message."""

    def filter(self, record: logging.LogRecord) -> bool:
        """Rewrite the record message with secrets removed. Always keeps the record."""
        message = redact(record.getMessage())
        record.msg = message
        record.args = None
        return True


def setup_logging(log_path: Path | None = None, level: int = logging.INFO) -> logging.Logger:
    """Configure the 'kohasearch' logger once. Returns it."""
    logger = logging.getLogger("kohasearch")
    logger.setLevel(level)
    if getattr(logger, "_kohasearch_configured", False):
        return logger
    formatter = logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s")
    handlers: list[logging.Handler] = [logging.StreamHandler()]
    if log_path is not None:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        handlers.append(logging.FileHandler(log_path, encoding="utf-8"))
    for handler in handlers:
        handler.setFormatter(formatter)
        handler.addFilter(RedactingFilter())
        logger.addHandler(handler)
    logger._kohasearch_configured = True  # type: ignore[attr-defined]
    return logger
