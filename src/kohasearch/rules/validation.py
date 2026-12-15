"""Input validation for search requests (deterministic, no AI imports).

validate_search_request() is the single place that turns untrusted input (a web form,
the CLI, or a direct service call) into a SearchRequest. The SearchAdapter always calls
it, even when the web layer already checked the form, so a caller that bypasses the
form still meets this second validation layer (TC-22).
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass

_BRANCH_CODE = re.compile(r"^[A-Z0-9_]{1,10}$")
_ITYPE = re.compile(r"^[A-Z0-9_]{1,10}$")
_TRUE = {"1", "true", "yes", "on"}
_FALSE = {"0", "false", "no", "off", ""}


class ValidationError(ValueError):
    """A request field is missing or invalid. field names the offending field."""

    def __init__(self, field: str, message: str) -> None:
        super().__init__(f"{field}: {message}")
        self.field = field
        self.message = message


@dataclass(frozen=True)
class SearchRequest:
    """A validated search request. query is still raw text; sanitising happens next."""

    query: str
    method: str = "D"
    branch: str | None = None
    itype: str | None = None
    page: int = 1
    standard_only: bool = False


def _parse_int(name: str, value: object) -> int:
    """Accept int or a string of digits. Anything else is a type error."""
    if isinstance(value, bool):
        raise ValidationError(name, "must be a whole number")
    if isinstance(value, int):
        return value
    if isinstance(value, str) and re.fullmatch(r"-?\d{1,9}", value.strip()):
        return int(value.strip())
    raise ValidationError(name, "must be a whole number")


def _parse_bool(name: str, value: object) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str) and value.strip().lower() in _TRUE | _FALSE:
        return value.strip().lower() in _TRUE
    raise ValidationError(name, "must be true or false")


def validate_search_request(
    data: Mapping[str, object],
    max_query_length: int,
    max_page: int,
    allowed_methods: list[str],
    default_method: str = "D",
) -> SearchRequest:
    """Validate raw input and return a SearchRequest, or raise ValidationError.

    Rules:
      query  required string, 1..max_query_length characters after trimming
      method optional, one of allowed_methods
      branch optional, Koha-style branch code (A-Z, 0-9, _; up to 10 chars)
      itype  optional, Koha-style item type code
      page   optional whole number, 1..max_page (both boundaries accepted)
      standard_only optional boolean ("use standard search only" switch)
    """
    if not isinstance(data, Mapping):
        raise ValidationError("request", "must be a mapping of field names to values")

    if "query" not in data or data["query"] is None:
        raise ValidationError("query", "is required")
    query = data["query"]
    if not isinstance(query, str):
        raise ValidationError("query", "must be text")
    query = query.strip()
    if len(query) < 1:
        raise ValidationError("query", "must not be empty")
    if len(query) > max_query_length:
        raise ValidationError("query", f"must be at most {max_query_length} characters")

    method = data.get("method") or default_method
    if not isinstance(method, str) or method.upper() not in allowed_methods:
        raise ValidationError("method", f"must be one of {', '.join(allowed_methods)}")

    branch = data.get("branch") or None
    if branch is not None and (not isinstance(branch, str) or not _BRANCH_CODE.match(branch)):
        raise ValidationError("branch", "must be a branch code such as CPL")

    itype = data.get("itype") or None
    if itype is not None and (not isinstance(itype, str) or not _ITYPE.match(itype)):
        raise ValidationError("itype", "must be an item type code such as BK")

    page = _parse_int("page", data.get("page", 1))
    if page < 1 or page > max_page:
        raise ValidationError("page", f"must be between 1 and {max_page}")

    standard_only = _parse_bool("standard_only", data.get("standard_only", False))

    return SearchRequest(
        query=query,
        method=method.upper(),
        branch=branch,
        itype=itype,
        page=page,
        standard_only=standard_only,
    )
