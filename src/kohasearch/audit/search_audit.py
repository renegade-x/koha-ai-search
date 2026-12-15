"""SearchAudit: one JSON line per search or security event.

Allowed content: run id, query hash, method, model_version, index build time, counts,
per-stage latency, fallback reason, a similarity summary, and event metadata.
Never: raw query text, patron identity, keys. A final safety pass drops forbidden keys
and redacts secret values even if a caller passes them by mistake.
"""

from __future__ import annotations

import json
import threading
from datetime import UTC, datetime
from pathlib import Path

from kohasearch.logging_setup import redact

FORBIDDEN_KEYS = frozenset(
    {
        "query",
        "raw_query",
        "query_text",
        "q",
        "api_key",
        "password",
        "token",
        "patron",
        "borrowernumber",
        "cardnumber",
        "email",
        "private_note",
    }
)


class SearchAudit:
    """Thread-safe JSONL writer."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    def _write(self, record: dict) -> None:
        clean = {k: v for k, v in record.items() if k not in FORBIDDEN_KEYS}
        clean["logged_at"] = datetime.now(UTC).isoformat(timespec="milliseconds")
        line = redact(json.dumps(clean, sort_keys=True, default=str))
        with self._lock, self.path.open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")

    def log_search(self, record: dict) -> None:
        """Write one search event (event = 'search')."""
        self._write({"event": "search", **record})

    def log_event(self, event: str, **fields: object) -> None:
        """Write a non-search event, for example access_denied or request_rejected."""
        self._write({"event": event, **fields})

    def read_all(self) -> list[dict]:
        """All events (used by the admin log viewer and tests)."""
        if not self.path.exists():
            return []
        with self.path.open(encoding="utf-8") as handle:
            return [json.loads(line) for line in handle if line.strip()]
