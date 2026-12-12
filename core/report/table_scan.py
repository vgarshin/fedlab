"""Extract deterministic table candidates from hash-pinned Report PDFs."""

from __future__ import annotations

import asyncio
import json
import os
import re
import sys
from contextlib import redirect_stdout
from datetime import timedelta

import fitz
from sqlalchemy import select, update

from core.db import ReportTableScan, ReportTableScanWork, now
from core.manifest import sha256_bytes

SCAN_TIMEOUT_SECONDS = 1800
SCAN_STALE_AFTER = timedelta(seconds=SCAN_TIMEOUT_SECONDS + 120)
PDF_SCAN_TIMEOUT_SECONDS = 90
PDF_SCAN_MEMORY_BYTES = 2 * 1024**3
_HEADER = {
    1: {"bank": ("банк",), "product_type": ("тип продукта",), "problem": ("потребност", "проблем"),
        "cause": ("причин",)},
    2: {"product_type": ("тип продукта",), "age": ("возраст",), "uniqueness": ("уникальност",)},
    3: {"promotion": ("суть акции",), "channel": ("канал",), "goal": ("цель акции", "цели акции")},
}
_TABLE_REFERENCE = re.compile(r"\bтаблиц[аы]?\s*№?\s*([123])\b")
_NUMBERED_TABLE_HEADING = re.compile(r"^\s*([123])\s+таблица\b")
_DEPENDENT_REFERENCE = re.compile(
    r"\b(?:по\s+(?:данным|итогам)|на\s+основе|(?:со\s+ссылкой\s+)?на\s+№?\s*строк\w*\s+(?:из\s+)?|связь\s+с|из)"
    r"\s*таблиц(?:[ыеау]|ей)?\s*№?\s*([123])\b"
)
_SUMMARY_TITLE = re.compile(r"\b(?:системные выводы|выводы на основе таблиц|итоги\s*:|логика решения\s*:)")
_TABLE_COLUMNS = {
    1: (r"\bбанк\b", r"тип продукта|продукт\s*/\s*сервис", r"незакрытая потребность|проблема продукта",
        r"причина|почему сохраняется"),
    2: (r"тип продукта", r"возраст|целевой подсегмент", r"уникальность", r"ключевые условия|обоснование идеи"),
    3: (r"суть акции", r"канал\w* продвижения", r"цел[ьи](?: акции)?\b"),
}


def _normalize(value: str | None) -> str:
    return " ".join((value or "").casefold().replace("ё", "е").split())


def _columns(row: list[str | None], table: int) -> dict[str, int] | None:
    cells = [_normalize(value).replace(" ", "") for value in row]
    choices = {
        field: [index for index, value in enumerate(cells) if any(hint.replace(" ", "") in value for hint in hints)]
        for field, hints in _HEADER[table].items()
    }
    if table == 1:
        choices["problem"] = [index for index in choices["problem"] if index not in choices["cause"]]
    if not all(len(indices) == 1 for indices in choices.values()):
        return None
    columns = {field: indices[0] for field, indices in choices.items()}
    return columns if len(set(columns.values())) == len(columns) else None


def _column_tables(text: str) -> set[int]:
    return {table for table, patterns in _TABLE_COLUMNS.items()
            if all(re.search(pattern, text) for pattern in patterns)}


def _candidate_tables(text: str, heading: str, confirmed: set[int], detected: set[int]) -> set[int]:
    # References inside justification columns and conclusion headings can mention
    # tables that are not on the slide. A grid or independent columns win.
    if _SUMMARY_TITLE.search(heading):
        return confirmed
    referenced = {int(match) for match in _DEPENDENT_REFERENCE.findall(text)}
    return (detected - (referenced - confirmed) if confirmed else detected) | confirmed


def scan_pdf(pdf: bytes, team_id: int) -> dict:
    """Keep row and slide coordinates distinct from unverified interpretations."""
    slides = []
    candidates = []
    with fitz.open(stream=pdf, filetype="pdf") as doc:
        for page in doc:
            number = page.number + 1
            text = _normalize(page.get_text())
            heading = _normalize(page.get_text(clip=fitz.Rect(
                page.rect.x0, page.rect.y0, page.rect.x1, page.rect.y0 + page.rect.height * .25,
            )))
            types = {int(match) for match in _TABLE_REFERENCE.findall(text)}
            types.update(table for table, fields in _HEADER.items()
                         if all(any(hint in text for hint in hints) for hints in fields.values()))
            column_tables = _column_tables(text)
            if (numbered := _NUMBERED_TABLE_HEADING.match(heading)) and {
                2: "уникальность", 3: "суть акции",
            }.get(table := int(numbered[1]), "банк") in text:
                column_tables.add(table)
            types |= column_tables
            if not types:
                continue
            structured = set()
            for grid_index, grid in enumerate(page.find_tables().tables, start=1):
                grid_rows = grid.extract()
                headers = [(index, table, columns)
                           for index, row in enumerate(grid_rows[:3]) for table in sorted(types)
                           if (columns := _columns(row, table))]
                signatures = {(table, tuple(columns.items())) for _, table, columns in headers}
                if len(signatures) != 1:
                    continue
                header_index, table, columns = headers[0]
                cell_rows = grid.rows
                for index, row in enumerate(grid_rows[header_index + 1:], start=header_index + 2):
                    if _columns(row, table):
                        continue
                    values = {}
                    from_cells = True
                    cells = cell_rows[index - 1].cells
                    for field, column in columns.items():
                        fallback = row[column] if column < len(row) else None
                        cell = cells[column] if column < len(cells) else None
                        original = page.get_text("text", clip=fitz.Rect(cell), sort=True).strip() if cell else ""
                        from_cells = from_cells and bool(cell) and (bool(original) or not _normalize(fallback))
                        values[field] = original or fallback
                    if not any(_normalize(value) for value in values.values()):
                        continue
                    structured.add(table)
                    candidates.append({
                        "row_id": f"{team_id}-{number}-{grid_index}-{index}", "table": table,
                        "slide": number, "box": list(grid.bbox), "fields": values,
                        "all_fields_from_cells": from_cells,
                    })
            types = _candidate_tables(text, heading, structured | column_tables, types)
            if types:
                slides.append({"slide": number, "candidate_tables": sorted(types), "structured_tables": sorted(structured)})
    return {"schema_version": 1, "slides": slides, "rows": candidates}


async def _scan_work(data, work: dict) -> tuple[str, dict | None]:
    try:
        pdf = await data.get(work["file_key"])
    except Exception:
        return "read_failed", None
    if pdf is None:
        return "source_missing", None
    if sha256_bytes(pdf) != work["sha256"]:
        return "source_changed", None
    parser = await asyncio.create_subprocess_exec(
        sys.executable, "-m", "core.report.table_scan", str(work["team_id"]),
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
        env={**os.environ, "OPENBLAS_NUM_THREADS": "1"},
    )
    try:
        output, _ = await asyncio.wait_for(parser.communicate(pdf), timeout=PDF_SCAN_TIMEOUT_SECONDS)
    except (TimeoutError, asyncio.CancelledError) as exc:
        if parser.returncode is None:
            parser.kill()
        await parser.wait()
        if isinstance(exc, asyncio.CancelledError):
            raise
        return "scan_timeout", None
    if parser.returncode == 2:
        return "invalid_pdf", None
    if parser.returncode:
        return "scan_process_failed", None
    try:
        return "done", json.loads(output)
    except ValueError:
        return "scan_process_failed", None


async def run_table_scan(sessions, data, scan_id: str) -> None:
    async with sessions() as db:
        claimed = await db.execute(update(ReportTableScan).where(
            ReportTableScan.id == scan_id, ReportTableScan.status == "queued",
        ).values(status="scanning", updated_at=now()))
        await db.commit()
        if claimed.rowcount != 1:
            return
        scan = await db.get(ReportTableScan, scan_id)
        works = [work for work in scan.source["works"] if work["eligibility"] == "eligible" and work["sha256"]]
        done = set(await db.scalars(select(ReportTableScanWork.team_id).where(
            ReportTableScanWork.scan_id == scan_id, ReportTableScanWork.outcome == "done",
        )))
    error = None
    try:
        for work in works:
            team_id = work["team_id"]
            if team_id in done:
                continue
            outcome, evidence = await _scan_work(data, work)
            async with sessions() as db:
                row = await db.get(ReportTableScanWork, (scan_id, team_id))
                if row is None:
                    row = ReportTableScanWork(scan_id=scan_id, team_id=team_id)
                    db.add(row)
                row.outcome = outcome
                row.evidence = evidence
                row.candidate_rows = len(evidence["rows"]) if evidence else 0
                row.candidate_slides = len(evidence["slides"]) if evidence else 0
                await db.execute(update(ReportTableScan).where(ReportTableScan.id == scan_id).values(updated_at=now()))
                await db.commit()
    except asyncio.CancelledError:
        error = "interrupted"
        raise
    except Exception:
        error = "scan_failed"
        raise
    finally:
        async with sessions() as db:
            await db.execute(update(ReportTableScan).where(
                ReportTableScan.id == scan_id, ReportTableScan.status == "scanning",
            ).values(status="failed" if error else "complete", error=error, updated_at=now()))
            await db.commit()


if __name__ == "__main__":
    import resource

    resource.setrlimit(resource.RLIMIT_AS, (PDF_SCAN_MEMORY_BYTES, PDF_SCAN_MEMORY_BYTES))
    try:
        with redirect_stdout(sys.stderr):
            result = scan_pdf(sys.stdin.buffer.read(), int(sys.argv[1]))
    except (fitz.FileDataError, fitz.EmptyFileError, RuntimeError, ValueError):
        sys.exit(2)
    json.dump(result, sys.stdout, ensure_ascii=False)
