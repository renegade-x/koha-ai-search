"""PrivacyGuard: strip or block sensitive data before it leaves the process (no AI imports).

Used in two places:
  * the SearchAdapter runs strip_fields() on every incoming request mapping, so fields such
    as private_note or cardnumber never travel further than the adapter;
  * any provider that sends data outside the process (the stub remote provider) runs
    guard_payload() immediately before the call.
Each attempt is logged with field names only, never values.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Mapping

logger = logging.getLogger("kohasearch.privacy")

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
# 12 to 19 digits, optionally grouped: card-number-like or library-card-like numbers.
_LONG_NUMBER = re.compile(r"\b(?:\d[ -]?){12,19}\b")
MASK = "[MASKED]"


class PrivacyGuard:
    """Removes configured sensitive fields and masks e-mail and long-number patterns."""

    def __init__(self, sensitive_fields: list[str]) -> None:
        self._sensitive = {name.lower() for name in sensitive_fields}
        self.events: list[dict] = []  # in-memory record of blocked attempts (field names only)

    def strip_fields(self, data: Mapping[str, object], context: str) -> dict[str, object]:
        """Return a copy of data without sensitive keys. Logs which keys were removed."""
        removed = sorted(key for key in data if str(key).lower() in self._sensitive)
        if removed:
            self._record(context, removed)
        return {key: value for key, value in data.items() if key not in removed}

    def mask_text(self, text: str) -> tuple[str, int]:
        """Mask e-mail addresses and long digit runs. Returns (text, number of masks)."""
        text, emails = _EMAIL.subn(MASK, text)
        text, numbers = _LONG_NUMBER.subn(MASK, text)
        return text, emails + numbers

    def guard_payload(self, payload: dict[str, object], context: str) -> dict[str, object]:
        """Prepare an outbound payload: drop sensitive keys and mask patterns in 'texts'."""
        clean = self.strip_fields(payload, context)
        texts = clean.get("texts")
        if isinstance(texts, list):
            masked_texts = []
            total = 0
            for text in texts:
                masked, count = self.mask_text(str(text))
                masked_texts.append(masked)
                total += count
            if total:
                self._record(context, [f"pattern_mask x{total}"])
            clean["texts"] = masked_texts
        return clean

    def _record(self, context: str, fields: list[str]) -> None:
        event = {"event": "privacy_guard_blocked", "context": context, "fields": fields}
        self.events.append(event)
        logger.warning("privacy_guard_blocked context=%s fields=%s", context, ",".join(fields))
