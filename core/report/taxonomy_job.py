"""Bounded taxonomy discovery and gap review on a redacted evidence sample."""

import json
from collections import defaultdict

from sqlalchemy import update

from core import moodle
from core.db import ModelEntry, ReportTaxonomyJob, now
from core.llm import cost_rub
from core.report.extraction import ExtractedRow
from core.report.recovery import _NAME_FIELDS, _redactor
from core.report.taxonomy import build_corpus, validate_taxonomy

STAGES = ("report_taxonomy", "report_taxonomy_review")
TIMEOUT = 210
MAX_OUTPUT = 4500
MAX_INPUT_BYTES = 30_000


def redact_evidence(rows, team_names: set[str], worksheet: bytes | None) -> dict:
    names = set(team_names)
    if worksheet:
        for line in moodle.parse_worksheet(worksheet):
            for key, value in line.items():
                if isinstance(key, str) and isinstance(value, str) and value.strip():
                    if key.strip().casefold() in _NAME_FIELDS | {"first name", "last name", "email", "email address"}:
                        names.add(value.strip())
    redact = _redactor(names)
    redacted = {}
    for key, row in rows.items():
        fields = {field: value.model_copy(update={"text": redact(value.text)})
                  if value else None for field, value in row.evidence.fields.items()}
        redacted[key] = ExtractedRow.model_construct(table=row.evidence.table, fields=fields)
    return redacted


def taxonomy_sample(rows, team_names: set[str], worksheet: bytes | None) -> list[dict]:
    redacted = redact_evidence(rows, team_names, worksheet)
    by_aspect = defaultdict(list)
    for record in build_corpus(redacted, primary_mechanisms=True):
        if len(record.text) <= 400 and "[скрыто]" not in record.text:
            by_aspect[record.aspect].append(record)
    sample = []
    for aspect, records in by_aspect.items():
        count_limit, byte_limit = (16, 5000) if aspect == "mechanism" else (8, 2500)
        ranked = sorted(records, key=lambda row: (-len(row.row_ids), row.evidence_id))
        work_ids = {row.evidence_id: {rows[key].work_id for key in row.row_ids} for row in ranked}
        seen = set()
        remaining = list(ranked)
        selected = 0
        size = 0
        while remaining and selected < count_limit:
            index = 0 if selected < 2 else max(
                range(len(remaining)), key=lambda i: len(work_ids[remaining[i].evidence_id] - seen),
            )
            record = remaining.pop(index)
            entry = {"evidence_id": record.evidence_id, "aspect": record.aspect, "text": record.text}
            entry_size = len(json.dumps(entry, ensure_ascii=False).encode()) + 2
            if size + entry_size > byte_limit:
                continue
            sample.append(entry)
            seen.update(work_ids[record.evidence_id])
            selected += 1
            size += entry_size
    return sample


def validated_proposal(response_json: str, eligible: dict, original_ids: dict, prior: list[dict], *, review: bool):
    """Retain individually grounded categories from a structurally valid reply."""
    response = json.loads(response_json)
    if not isinstance(response, dict) or set(response) != {"categories"} or not isinstance(response["categories"], list):
        raise ValueError("Invalid taxonomy response envelope")
    used_ids = {item["id"] for item in prior}
    accepted = []
    rejected = 0
    for raw in response["categories"]:
        try:
            proposal = validate_taxonomy(json.dumps({"categories": [raw]}), eligible)
            category = proposal.categories[0]
            if category.id in used_ids or (review and not category.id.startswith("added_")):
                raise ValueError("Invalid or duplicate category ID")
        except ValueError:
            rejected += 1
            continue
        used_ids.add(category.id)
        accepted.append({**category.model_dump(mode="json"),
                         "example_ids": [original_ids[key] for key in category.example_ids]})
    if not accepted and (rejected or not review):
        raise ValueError("No verified taxonomy categories")
    return accepted, rejected


async def run_taxonomy_job(sessions, gateway, job_id: str) -> None:
    async with sessions() as db:
        claimed = await db.execute(update(ReportTaxonomyJob).where(
            ReportTaxonomyJob.id == job_id, ReportTaxonomyJob.status == "queued",
        ).values(status="running", updated_at=now()))
        await db.commit()
        if claimed.rowcount != 1:
            return
        job = await db.get(ReportTaxonomyJob, job_id)
        inputs = job.inputs
        progress = dict(job.progress)
        records = inputs["records"]
        aliases = {record["evidence_id"]: f"e{index}" for index, record in enumerate(records, start=1)}
        original_ids = {alias: key for key, alias in aliases.items()}
        diagnostic = None
        failure = "provider_error"
        for stage in STAGES[len(progress["steps"]):]:
            prior = progress["steps"][-1]["categories"] if progress["steps"] else []
            cited = {key for category in prior for key in category["example_ids"]}
            selected = [record for record in records if record["evidence_id"] not in cited]
            request_records = [{**record, "evidence_id": aliases[record["evidence_id"]]} for record in selected]
            request_categories = [{**category, "example_ids": [aliases[key] for key in category["example_ids"]]}
                                  for category in prior]
            payload = json.dumps({"records": request_records, "categories": request_categories}, ensure_ascii=False)
            config = inputs["configs"][stage]
            model = ModelEntry(**config["model"])
            prompt = config["prompt"]
            input_bytes = len(payload.encode()) + len(prompt.encode()) + 256
            reserved = cost_rub(model, input_bytes, MAX_OUTPUT)
            if selected and input_bytes > MAX_INPUT_BYTES:
                failure = "input_too_large"
                break
            if selected and round(progress["spent_rub"] + reserved, 6) > progress.get("cap_rub", inputs["cap_rub"]):
                failure = "budget_limit"
                break
            if selected:
                baseline = progress["spent_rub"]
                progress = {**progress, "spent_rub": round(baseline + reserved, 6), "stage": stage}
                job.progress, job.updated_at = progress, now()
                await db.commit()
                try:
                    client = gateway._client(model.provider).with_options(max_retries=0, timeout=85)
                    response = await client.chat.completions.create(
                        model=gateway._model_name(model), temperature=0, max_tokens=MAX_OUTPUT,
                        response_format={"type": "json_object"},
                        messages=[{"role": "system", "content": prompt}, {"role": "user", "content": payload}],
                        **({"reasoning_effort": model.reasoning_effort} if model.reasoning_effort else {}),
                    )
                except Exception:
                    break
                if response.usage:
                    price = cost_rub(model, response.usage.prompt_tokens, response.usage.completion_tokens)
                    progress = {**progress, "spent_rub": round(baseline + price, 6)}
                try:
                    choice = response.choices[0]
                    if choice.finish_reason != "stop":
                        diagnostic = "output_limit" if choice.finish_reason == "length" else "incomplete"
                        raise ValueError("Incomplete taxonomy")
                    eligible = {entry["evidence_id"]: entry["aspect"] for entry in request_records}
                    additions, rejected = validated_proposal(
                        choice.message.content or "", eligible, original_ids, prior, review=stage == STAGES[1],
                    )
                except (ValueError, IndexError):
                    failure = "invalid_response"
                    diagnostic = diagnostic or "schema_or_evidence"
                    break
            else:
                additions, rejected = [], 0
            progress = {**progress, "steps": [
                *progress["steps"], {"stage": stage, "categories": prior + additions, "rejected": rejected},
            ]}
            job.progress, job.updated_at = progress, now()
            await db.commit()
        else:
            failure = None
        job.status = "failed" if failure else "complete"
        job.progress = {**progress, "error": failure, "diagnostic": diagnostic}
        job.updated_at = now()
        await db.commit()
