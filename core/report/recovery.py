"""Prepare and validate one explicitly selected slide for Report model recovery."""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import fitz
from sqlalchemy import update

from core import moodle
from core.db import ModelEntry, ReportRecovery, ReportTableScan, ReportTableScanWork, Team, now
from core.llm import cost_rub
from core.manifest import hash_obj, sha256_bytes
from core.report.extraction import ExtractionResponse, validate_extraction
from core.report.pdf_layout import prepare_slide, prepare_table_cells

MAX_INPUT_BYTES = 32_000
MAX_OUTPUT_TOKENS = 2_500
RECOVERY_TIMEOUT_SECONDS = 120
PROMPT_PATH = Path(__file__).resolve().parents[2] / "prompts" / "report_extract_v3.md"
_CONTACT = re.compile(
    r"[\w.+-]+@[\w.-]+\.[a-zа-я]{2,}|https?://\S+|(?<!\w)@[\w_]{3,}|"
    r"(?<!\d)(?:\+7|8)[\s().-]*\d{3}[\s().-]*\d{3}[\s().-]*\d{2}[\s().-]*\d{2}(?!\d)", re.I,
)
_NAME_FIELDS = {"full name", "user full name", "полное имя пользователя", "фио"}


class RecoveryError(ValueError):
    pass


@dataclass(frozen=True)
class PreparedRecovery:
    payload: str
    source: str
    prompt: str
    input_hash: str


def recovery_reservation(prepared: PreparedRecovery, config: dict) -> float:
    model = ModelEntry(**{key: value for key, value in config.items() if key != "prompt"})
    input_bound = len(prepared.payload.encode()) + len(prepared.prompt.encode()) + 256
    return cost_rub(model, input_bound, MAX_OUTPUT_TOKENS)


def _redactor(names: set[str]) -> Callable[[str], str]:
    patterns = []
    for name in sorted(names, key=lambda value: (-len(value), value)):
        words = name.split()
        if not words:
            continue
        prefix = re.match(r"\w+", words[0])
        pattern = re.compile(r"(?<!\w)" + r"\s+".join(map(re.escape, words)) + r"(?!\w)", re.I)
        patterns.append((_fold_word(prefix[0]) if prefix else None, pattern))

    def redact(text: str) -> str:
        # A word-prefixed name can match only at the start of a source word.
        # Keep the original boundary checks and matching order for those candidates.
        source_words = {_fold_word(word) for word in re.findall(r"\w+", text)}
        text = _CONTACT.sub("[скрыто]", text)
        for prefix, pattern in patterns:
            if prefix is None or prefix in source_words:
                text = pattern.sub("[скрыто]", text)
        return text

    return redact


def _fold_word(word: str) -> str:
    # Python's case-insensitive regex also equates dotted and dotless I with I.
    return word.replace("İ", "I").replace("ı", "i").casefold()


def recoverable_slides(evidence: dict) -> list[tuple[int, int]]:
    incomplete = {(row["slide"], row["table"]) for row in evidence["rows"]
                  if any(not value or not value.strip() for value in row["fields"].values())}
    return [(entry["slide"], table) for entry in evidence["slides"] for table in entry["candidate_tables"]
            if table not in entry["structured_tables"] or (entry["slide"], table) in incomplete]


def _prepare_pdf(pdf: bytes, evidence: dict, slide: int, table: int, names: set[str], prompt: str | None = None,
                 model_config: dict | None = None) -> PreparedRecovery:
    if (slide, table) not in recoverable_slides(evidence):
        raise RecoveryError("candidate_missing")
    redact = _redactor(names)
    boxes = {tuple(row["box"]) for row in evidence["rows"] if row["slide"] == slide and row["table"] == table}
    with fitz.open(stream=pdf, filetype="pdf") as doc:
        page = doc[slide - 1]
        cells = [cell for grid in page.find_tables().tables
                 if any(all(abs(a - b) < 1 for a, b in zip(grid.bbox, box, strict=True)) for box in boxes)
                 for cell in grid.cells] if boxes else []
        if cells:
            prepared = prepare_table_cells(page, cells, redact=redact)
        else:
            rect = page.rect
            body = (rect.x0, rect.y0 + rect.height * .08, rect.x1, rect.y1 - rect.height * .06)
            prepared = prepare_slide(page, clip=body, redact=redact)
    value = prepared.model_input()
    source = prepared.citation_text()
    if not source.strip() or redact(source.replace("␞", " ")) != source.replace("␞", " "):
        raise RecoveryError("source_needs_redaction")
    payload = json.dumps({"slides": [{**value, "table": table}]}, ensure_ascii=False, separators=(",", ":"))
    if len(payload.encode()) > MAX_INPUT_BYTES:
        raise RecoveryError("input_too_large")
    if prompt is None:  # Existing queued attempts created before prompt versioning.
        prompt = PROMPT_PATH.read_text(encoding="utf-8")
    inputs = [prompt, payload]
    if model_config is not None:
        inputs.append(model_config)
    return PreparedRecovery(payload, source, prompt, hash_obj(inputs))


async def prepare_recovery(sessions, data, scan_id: str, team_id: int, slide: int, table: int,
                           *, prompt: str | None = None, model_config: dict | None = None) -> PreparedRecovery:
    async with sessions() as db:
        scan = await db.get(ReportTableScan, scan_id)
        item = await db.get(ReportTableScanWork, (scan_id, team_id))
        team = await db.get(Team, team_id)
    if scan is None or item is None or item.outcome != "done" or team is None or team.run_id != scan.source_run_id:
        raise RecoveryError("candidate_missing")
    work = next((w for w in scan.source["works"] if w["team_id"] == team_id), None)
    if work is None or not work["sha256"]:
        raise RecoveryError("candidate_missing")
    pdf = await data.get(work["file_key"])
    if pdf is None or sha256_bytes(pdf) != work["sha256"]:
        raise RecoveryError("source_changed")
    names = {team.name, work.get("team_name") or ""}
    worksheet = scan.source["worksheet"]
    if worksheet.get("sha256"):
        raw = await data.get(worksheet["key"])
        if raw is None or sha256_bytes(raw) != worksheet["sha256"]:
            raise RecoveryError("source_changed")
        groups = {moodle.norm_team(name) for name in names if name}
        for row in moodle.parse_worksheet(raw):
            fields = {k.strip().casefold(): v for k, v in row.items() if isinstance(k, str) and isinstance(v, str)}
            if moodle.norm_team(fields.get("group", "")) not in groups:
                continue
            names.update(fields[k] for k in _NAME_FIELDS & fields.keys() if fields[k].strip())
            first, last = fields.get("first name", "").strip(), fields.get("last name", "").strip()
            if first and last:
                names.update((f"{first} {last}", f"{last} {first}"))
    return await asyncio.to_thread(_prepare_pdf, pdf, item.evidence, slide, table, names, prompt, model_config)


async def run_recovery(sessions, data, gateway, recovery_id: str) -> None:
    async with sessions() as db:
        claimed = await db.execute(update(ReportRecovery).where(
            ReportRecovery.id == recovery_id, ReportRecovery.status == "queued",
        ).values(status="running", updated_at=now()))
        await db.commit()
        if claimed.rowcount != 1:
            return
        attempt = await db.get(ReportRecovery, recovery_id)
    status, error, result = "failed", "provider_error", {}
    try:
        model_config = dict(attempt.model_config)
        prompt = model_config.pop("prompt", None)
        prepared = await prepare_recovery(
            sessions, data, attempt.scan_id, attempt.team_id, attempt.slide, attempt.table_number,
            prompt=prompt["text"] if prompt else None, model_config=attempt.model_config if prompt else None,
        )
        if prepared.input_hash != attempt.input_hash:
            raise RecoveryError("input_changed")
        model = ModelEntry(**model_config)
        client = gateway._client(model.provider).with_options(max_retries=0, timeout=85)
        result["provider_requested"] = True
        response = await client.chat.completions.create(
            model=gateway._model_name(model), temperature=0, max_tokens=MAX_OUTPUT_TOKENS,
            response_format={"type": "json_object"},
            messages=[{"role": "system", "content": prepared.prompt}, {"role": "user", "content": prepared.payload}],
            **({"reasoning_effort": model.reasoning_effort} if model.reasoning_effort else {}),
        )
        usage = response.usage
        if usage:
            cached = getattr(getattr(usage, "prompt_tokens_details", None), "cached_tokens", 0) or 0
            result.update(input_tokens=usage.prompt_tokens, output_tokens=usage.completion_tokens,
                          cost_rub=cost_rub(model, usage.prompt_tokens, usage.completion_tokens, cached))
        choice = response.choices[0]
        if choice.finish_reason != "stop":
            raise RecoveryError("incomplete_response")
        try:
            candidate = ExtractionResponse.model_validate_json(choice.message.content or "")
        except ValueError:
            raise RecoveryError("invalid_response") from None
        rows = []
        for row in candidate.rows:
            try:
                accepted = validate_extraction(ExtractionResponse(rows=[row]).model_dump_json(),
                    {attempt.slide: prepared.source}, table_by_slide={attempt.slide: attempt.table_number})
            except ValueError:
                continue
            rows.append(accepted.rows[0].model_dump(mode="json"))
        rejected = len(candidate.rows) - len(rows)
        result.update(rows=rows, rejected=rejected)
        status, error = ("failed", "ungrounded_rows") if rejected and not rows else ("complete", None)
    except RecoveryError as exc:
        error = str(exc)
    except asyncio.CancelledError:
        error = "interrupted"
        raise
    except Exception:
        # Provider exceptions can contain request text. Do not record them in the job log.
        pass
    finally:
        async with sessions() as db:
            await db.execute(update(ReportRecovery).where(ReportRecovery.id == recovery_id).values(
                status=status, error=error, result=result, updated_at=now(),
            ))
            await db.commit()
