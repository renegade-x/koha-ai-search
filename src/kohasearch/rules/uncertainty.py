"""Uncertainty bands and the display rule for AI candidates (deterministic, no AI imports).

Cosine similarity from an embedding model is a ranking signal, NOT a calibrated
probability. It is never shown as a percentage. It is mapped to a band:

    similarity >= high            -> "high"
    low <= similarity < high      -> "medium"
    similarity < low              -> "low"

">=" means a value exactly at a threshold goes to the upper band (TC-29). Similarities
are rounded to 6 decimal places first, so float noise cannot flip a band between runs.

Display rule for a candidate after fusion and visibility checks:
    found by lexical search (lexical or both)  -> show as "exact match"
    semantic only, band high                   -> show as "AI related (tentative)"
    semantic only, band medium                 -> not shown; Pending Review for librarians
    semantic only, band low                    -> dropped
A librarian decision for the same query hash overrides medium/high semantic-only items:
accepted -> shown as "AI related (reviewed)", rejected -> never shown.
"""

from __future__ import annotations

BAND_HIGH = "high"
BAND_MEDIUM = "medium"
BAND_LOW = "low"

ACTION_SHOW_EXACT = "show_exact"
ACTION_SHOW_TENTATIVE = "show_tentative"
ACTION_SHOW_REVIEWED = "show_reviewed"
ACTION_PENDING_REVIEW = "pending_review"
ACTION_DROP = "drop"

LABEL_EXACT = "Exact match"
LABEL_TENTATIVE = "AI related (tentative)"
LABEL_REVIEWED = "AI related (reviewed by librarian)"


def uncertainty_band(similarity: float, high: float, low: float) -> str:
    """Map a cosine similarity to high / medium / low using >= at each threshold."""
    value = round(float(similarity), 6)
    if value >= round(high, 6):
        return BAND_HIGH
    if value >= round(low, 6):
        return BAND_MEDIUM
    return BAND_LOW


def display_action(source: str, band: str | None, review_outcome: str | None = None) -> str:
    """Decide what happens to one candidate. source is lexical, semantic or both."""
    if source in ("lexical", "both"):
        return ACTION_SHOW_EXACT
    if review_outcome == "rejected":
        return ACTION_DROP
    if band == BAND_LOW or band is None:
        return ACTION_DROP
    if review_outcome == "accepted":
        return ACTION_SHOW_REVIEWED
    if band == BAND_HIGH:
        return ACTION_SHOW_TENTATIVE
    return ACTION_PENDING_REVIEW
