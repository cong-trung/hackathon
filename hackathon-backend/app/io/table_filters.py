"""Shared helpers for DataTable column filters (f__<column>=<value> query params)."""

import re
from typing import Collection, Iterable

from fastapi import HTTPException

COLUMN_FILTER_PREFIX = "f__"


def parse_column_filters(
    query_items: Iterable[tuple[str, str]],
    allowed: Collection[str],
    pattern: re.Pattern | None = None,
) -> dict[str, str]:
    """Collect f__<column> filters from query params, rejecting unknown columns."""
    filters: dict[str, str] = {}
    for key, value in query_items:
        if not key.startswith(COLUMN_FILTER_PREFIX):
            continue
        column = key[len(COLUMN_FILTER_PREFIX):]
        if column not in allowed and not (pattern is not None and pattern.fullmatch(column)):
            raise HTTPException(
                status_code=422,
                detail={"field": key, "message": "Unknown filter column."},
            )
        value = value.strip()
        if value:
            filters[column] = value
    return filters


def split_filter_terms(raw: str) -> list[str]:
    """Split an `a|b|c` filter value into case-folded, non-empty terms."""
    return [term.strip().casefold() for term in raw.split("|") if term.strip()]
