"""Query sanitising and normalisation (deterministic, no AI imports)."""

from __future__ import annotations

import hashlib
import re
import unicodedata

_SCRIPT_BLOCK = re.compile(r"<\s*(script|style)[^>]*>.*?<\s*/\s*\1\s*>", re.IGNORECASE | re.DOTALL)
_TAG = re.compile(r"<[^>]*>")
# Keep letters, digits, spaces and a few harmless punctuation marks. Everything else
# (angle brackets, quotes, braces, backslashes, FTS operators like * ^ :) becomes a space.
_UNSAFE_CHARS = re.compile(r"[^\w\s\-'.,&/]", re.UNICODE)
_SPACES = re.compile(r"\s+")


def sanitise_query(text: str) -> str:
    """Return a cleaned query string.

    Steps: Unicode NFKC, drop control characters, remove <script>/<style> blocks and
    any other HTML tags, replace unsafe characters with spaces, collapse whitespace.
    Length limits are enforced by validation, not here.
    """
    text = unicodedata.normalize("NFKC", text)
    text = "".join(ch if unicodedata.category(ch)[0] != "C" else " " for ch in text)
    text = _SCRIPT_BLOCK.sub(" ", text)
    text = _TAG.sub(" ", text)
    text = _UNSAFE_CHARS.sub(" ", text)
    text = text.replace("_", " ")
    return _SPACES.sub(" ", text).strip()


def sanitise_note(text: str) -> str:
    """Clean a librarian note: keep its punctuation, remove markup and control characters.

    Notes are free text written by staff, so the query sanitiser (which removes most
    punctuation) is too aggressive for them. Templates escape the note on display.
    """
    text = unicodedata.normalize("NFKC", text)
    text = "".join(ch if unicodedata.category(ch)[0] != "C" else " " for ch in text)
    text = _SCRIPT_BLOCK.sub(" ", text)
    text = _TAG.sub(" ", text)
    return _SPACES.sub(" ", text).strip()


def normalise_for_hash(text: str) -> str:
    """Lowercase and collapse whitespace so trivially different queries hash the same."""
    return _SPACES.sub(" ", text.lower()).strip()


def query_hash(text: str, salt: str) -> str:
    """Salted SHA-256 of the normalised query. The raw query is never stored."""
    data = (salt + "\x1f" + normalise_for_hash(text)).encode("utf-8")
    return hashlib.sha256(data).hexdigest()
