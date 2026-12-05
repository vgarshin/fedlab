"""Validate candidate quotations against the cited slides of a pinned work."""

from __future__ import annotations

import unicodedata
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence


def _source_text(value: str) -> str:
    return " ".join(unicodedata.normalize("NFC", value).split())


def invalid_evidence_fields(
    fields: Mapping[str, str | None],
    slide_numbers: Sequence[int],
    pages: Mapping[int, str],
) -> tuple[str, ...]:
    """Return required checks that fail without accepting cross-slide quotations.

    Empty optional fields are allowed. The caller validates required field presence
    and verifies that separately grounded fields belong to the same source row.
    """
    if not slide_numbers or any(slide not in pages for slide in slide_numbers):
        return ("slide_numbers",)
    cited_text = [_source_text(pages[slide]) for slide in slide_numbers]
    return tuple(
        name for name, value in fields.items()
        if value is not None and (quote := _source_text(value))
        and not any(quote in text for text in cited_text)
    )


def compare_reference_rows(
    reference: Iterable[Mapping[str, str | None]],
    extracted: Iterable[Mapping[str, str | None]],
    fields: Sequence[str],
) -> dict[str, int]:
    """Compare rows within one annotated work, table and slide.

    Matching is one-to-one. Extra copies and fragmented rows remain visible.
    """
    expected = Counter(tuple(_source_text(row.get(field) or "") for field in fields) for row in reference)
    actual = Counter(tuple(_source_text(row.get(field) or "") for field in fields) for row in extracted)
    return {
        "matched_rows": (expected & actual).total(),
        "missed_rows": (expected - actual).total(),
        "extra_rows": (actual - expected).total(),
    }
