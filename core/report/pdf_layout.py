"""Prepare positioned slide text for the Report extraction model."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass

import fitz


@dataclass(frozen=True)
class TextLine:
    box: tuple[float, float, float, float]
    text: str


@dataclass(frozen=True)
class PreparedSlide:
    number: int
    blocks: tuple[tuple[TextLine, ...], ...]

    def model_input(self) -> dict:
        return {
            "slide": self.number,
            "blocks": [
                [{"box": line.box, "text": line.text} for line in block]
                for block in self.blocks
            ],
        }

    def citation_text(self) -> str:
        # Keep block boundaries explicit so adjacent blocks cannot form a quote.
        return "\n␞\n".join("\n".join(line.text for line in block) for block in self.blocks)


@dataclass(frozen=True)
class PreparedTable:
    number: int
    cells: tuple[TextLine, ...]

    def model_input(self) -> dict:
        return {"slide": self.number, "cells": [{"box": cell.box, "text": cell.text} for cell in self.cells]}

    def citation_text(self) -> str:
        return "\n␞\n".join(cell.text for cell in self.cells)


def prepare_table_cells(
    page: fitz.Page, cell_boxes: Sequence[Sequence[float]], *,
    redact: Callable[[str], str] | None = None,
) -> PreparedTable:
    """Join fragments within a physical cell and preserve merged cell bounds."""
    cells = []
    for bounds in cell_boxes:
        original = page.get_text("text", clip=fitz.Rect(bounds), sort=True)
        value = redact(original) if redact else original
        if value.strip():
            cells.append(TextLine(tuple(round(v, 1) for v in bounds), " ".join(value.split())))
    return PreparedTable(page.number + 1, tuple(cells))


def prepare_slide(
    page: fitz.Page, *, clip: Sequence[float] | None = None,
    redact: Callable[[str], str] | None = None,
) -> PreparedSlide:
    """Preserve PDF block boundaries, visual line positions and original punctuation."""
    region = fitz.Rect(clip) if clip is not None else page.rect
    blocks = []
    for block in page.get_text("dict", clip=region, sort=True)["blocks"]:
        if block["type"] != 0:
            continue
        lines = []
        for line in block["lines"]:
            original = "".join(span["text"] for span in line["spans"])
            value = redact(original) if redact else original
            if value.strip():
                lines.append(TextLine(tuple(round(v, 1) for v in line["bbox"]), value))
        if lines:
            blocks.append(tuple(lines))
    return PreparedSlide(page.number + 1, tuple(blocks))
