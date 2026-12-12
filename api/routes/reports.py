"""Report operations and saved results."""

import asyncio
import io
import json
from collections import Counter
from datetime import timedelta, timezone
from functools import partial
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, File, Form, HTTPException, Response, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import defer

from api.deps import Db, SessionAdmin, SessionUser, State
from core.db import (
    AppSetting,
    AuditLog, ReportPipeline, ReportPreparation, ReportRecovery, ReportRecoveryBatch, ReportSemanticJob, ReportSnapshot,
    ReportTableScan, ReportTableScanWork, ReportTaxonomyJob, Run, Team, now,
)
from core.manifest import hash_obj, sha256_bytes
from core.report.assemble import assemble_draft, collect_draft_evidence
from core.report.cohort import eligibility_counts, table_eligibility, worksheet_team_memberships
from core.report.extraction import CitedValue
from core.report.export import export_docx, export_xlsx, validate_export_data
from core.report.glossary import active_glossary
from core.report.llm_config import DEFAULT_MODEL, STAGES, model_config, resolve_prompt
from core.report.metrics import row_match_coverage
from core.report.preparation import QUEUE, STALE_AFTER
from core.report.recovery import (
    MAX_OUTPUT_TOKENS, RECOVERY_TIMEOUT_SECONDS, RecoveryError, prepare_recovery, recoverable_slides, recovery_reservation,
)
from core.report.semantic_job import CLASSIFY, CONTEXT_INSTRUCTIONS, CONTEXT_VERSION, TOPICS, TIMEOUT as SEMANTIC_TIMEOUT
from core.report.results import viewer_results
from core.report.unresolved import unresolved_coverage
from core.report.roster import active_roster, roster_key, roster_source
from core.report.table_scan import SCAN_STALE_AFTER
from core.report.taxonomy import (
    GROUNDED_MECHANISM_POLICY, MECHANISM_CLASSIFY_INSTRUCTIONS, MECHANISM_EVIDENCE_INSTRUCTIONS,
    MECHANISM_POLICY, MECHANISM_TAXONOMY_INSTRUCTIONS, Aspect, build_corpus,
)
from core.report.taxonomy_job import STAGES as TAXONOMY_STAGES, TIMEOUT as TAXONOMY_TIMEOUT, redact_evidence, taxonomy_sample
from core.report.participation import SubmittedWork, calculate_participation_preview
from core.report.participants import (
    MAX_UPLOAD_BYTES, InvalidParticipantSource, ParticipantSource, Source, parse_participant_source,
)

router = APIRouter(prefix="/api/reports", tags=["reports"])


async def _parse_upload(source: Source, file: UploadFile) -> ParticipantSource:
    raw = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(raw) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "Participant file exceeds the upload size limit")
    try:
        return await asyncio.to_thread(parse_participant_source, source, raw)
    except InvalidParticipantSource as exc:
        raise HTTPException(422, str(exc)) from exc



@router.post("/participant-sources/{source}/preview")
async def participant_source_preview(source: Source, _: SessionAdmin,
                                     file: Annotated[UploadFile, File()]) -> dict:
    return (await _parse_upload(source, file)).preview()


@router.post("/runs/{run_id}/participation-preview")
async def participation_preview(run_id: int, _: SessionAdmin, db: Db, state: State,
                                questionnaire: Annotated[UploadFile, File()],
                                championship: Annotated[UploadFile, File()]) -> dict:
    run = await db.get(Run, run_id)
    if run is None:
        raise HTTPException(404, "Run not found")

    roster = await _parse_upload("questionnaire", questionnaire)
    workbook = await _parse_upload("championship", championship)
    rows = (await db.execute(select(Team.id, Team.name, Team.is_pdf, Team.precheck_code, Team.grade_status).where(
        Team.run_id == run_id, Team.file_key != "",
    ))).all()
    works = [SubmittedWork(row.id, row.name, str(row.id)) for row in rows]
    outcomes = [table_eligibility(row.is_pdf, row.precheck_code, row.grade_status) for row in rows]
    worksheet_teams = None
    if worksheet_key := (run.source or {}).get("worksheet_key"):
        if raw := await state.stores.data.get(worksheet_key):
            worksheet_teams = await asyncio.to_thread(worksheet_team_memberships, raw, works)
    glossary_id, glossary = await active_glossary(db)
    return {
        "run_id": run_id,
        "source_hashes": {source.source: source.sha256 for source in (roster, workbook)},
        "membership_source": "worksheet" if worksheet_teams is not None else "roster",
        "glossary_version": glossary_id,
        "table_analysis_eligibility": eligibility_counts(outcomes),
        **calculate_participation_preview(works, [roster, workbook], worksheet_teams=worksheet_teams, glossary=glossary),
    }


def _snapshot_summary(row: ReportSnapshot) -> dict:
    created_at = row.created_at.replace(tzinfo=row.created_at.tzinfo or timezone.utc)
    return {"id": row.id, "name": row.name, "source_run_id": row.source_run_id, "created_at": created_at}


def _validate_snapshot(raw: bytes) -> dict:
    try:
        payload = json.loads(raw)
        if (
            not isinstance(payload, dict) or type(payload.get("schema_version")) is not int
            or payload["schema_version"] != 1 or payload.get("status") != "draft"
        ):
            raise ValueError("Unsupported snapshot schema")
        run_id = payload["source"]["run_id"]
        if type(run_id) is not int or not 0 < run_id < 2**31:
            raise ValueError("Invalid source run")
        claimed = payload["snapshot_id"]
        if claimed != hash_obj({key: value for key, value in payload.items() if key != "snapshot_id"}):
            raise ValueError("Snapshot hash does not match")
        validate_export_data(payload)
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError, OverflowError):
        raise HTTPException(422, "Invalid report snapshot") from None
    return payload


def _viewer_snapshot_filter():
    # Saved artifacts also contain pilots, imports, and drafts from unfinished jobs.
    return (
        ReportSnapshot.payload["source"]["classification_mode"].as_string() == "semantic",
        ReportSnapshot.payload["source"]["pilot_team_ids"].as_string().is_(None),
        select(ReportSemanticJob.id).where(
            ReportSemanticJob.status == "complete",
            ReportSemanticJob.progress["snapshot_id"].as_string() == ReportSnapshot.id,
        ).exists(),
    )


@router.get("/snapshots")
async def list_snapshots(user: SessionUser, db: Db, latest: bool = False) -> list[dict]:
    statement = select(ReportSnapshot).options(defer(ReportSnapshot.payload)).order_by(
        ReportSnapshot.created_at.desc(), ReportSnapshot.id,
    )
    if latest or user.role != "admin":
        statement = statement.where(*_viewer_snapshot_filter())
    rows = (await db.scalars(statement)).all()
    if latest:
        by_run = {}
        for row in rows:
            by_run.setdefault(row.source_run_id, row)
        rows = list(by_run.values())
    return [_snapshot_summary(row) for row in rows]


@router.post("/snapshots", status_code=201)
async def save_snapshot(
    user: SessionAdmin, db: Db, file: Annotated[UploadFile, File()],
    name: Annotated[str, Form(min_length=1, max_length=160)],
) -> dict:
    raw = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(raw) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "Report snapshot exceeds the upload size limit")
    if not (name := name.strip()):
        raise HTTPException(422, "Report name is empty")
    payload = await asyncio.to_thread(_validate_snapshot, raw)
    snapshot_id = payload["snapshot_id"]
    if existing := await db.get(ReportSnapshot, snapshot_id):
        return _snapshot_summary(existing)
    snapshot = ReportSnapshot(
        id=snapshot_id, source_run_id=payload["source"]["run_id"], name=name,
        payload=payload, created_by=user.id,
    )
    db.add(snapshot)
    db.add(AuditLog(user_id=user.id, action="report_snapshot_saved", details={"snapshot_id": snapshot_id}))
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        existing = await db.get(ReportSnapshot, snapshot_id)
        if existing is None:
            raise
        return _snapshot_summary(existing)
    return _snapshot_summary(snapshot)


async def _snapshot_for_user(db: Db, snapshot_id: str, *, admin: bool) -> dict:
    statement = select(ReportSnapshot).where(ReportSnapshot.id == snapshot_id)
    if not admin:
        statement = statement.where(*_viewer_snapshot_filter())
    snapshot = await db.scalar(statement)
    if snapshot is None:
        raise HTTPException(404, "Report snapshot not found")
    return snapshot.payload if admin else viewer_results(snapshot.payload)


@router.get("/snapshots/{snapshot_id}")
async def get_snapshot(snapshot_id: str, user: SessionUser, db: Db, include_row_coverage: bool = False) -> Response:
    payload = await _snapshot_for_user(db, snapshot_id, admin=user.role == "admin")
    if include_row_coverage and user.role == "admin":
        additions = {
            "row_match_coverage": row_match_coverage(
                payload["table_metrics"], works_total=payload["participation"]["works"],
                evidence_links=payload.get("evidence_links", ()),
            ),
            "unresolved_coverage": unresolved_coverage(payload),
        }
        payload = {**payload, **{key: value for key, value in additions.items() if value is not None}}
    return Response(json.dumps(payload, ensure_ascii=False), media_type="application/json",
                    headers={"Cache-Control": "no-store"})


@router.get("/snapshots/{snapshot_id}/download/{format}")
async def download_snapshot(snapshot_id: str, format: Literal["xlsx", "docx"], user: SessionUser, db: Db) -> Response:
    payload = await _snapshot_for_user(db, snapshot_id, admin=user.role == "admin")
    stream = io.BytesIO()
    renderer, media_type = {
        "xlsx": (export_xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
        "docx": (export_docx, "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
    }[format]
    await asyncio.to_thread(renderer, payload, stream)
    return Response(content=stream.getvalue(), media_type=media_type, headers={
        "Content-Disposition": f'attachment; filename="report-{snapshot_id}.{format}"',
        "Cache-Control": "no-store",
    })


def _preparation_out(row: ReportPreparation) -> dict:
    manifest = row.manifest or {}
    stale = row.status == "preparing" and (
        row.updated_at.replace(tzinfo=row.updated_at.tzinfo or timezone.utc) <= now() - STALE_AFTER
    )
    return {
        "execution_id": row.execution_id, "status": "failed" if stale else row.status,
        "phase": row.phase, "error": "interrupted" if stale else row.error,
        "works": len(manifest["works"]) if "works" in manifest else None,
        "pilot_team_ids": manifest.get("pilot_team_ids"),
        "eligibility": manifest.get("eligibility"), "eligible_with_hash": manifest.get("eligible_with_hash"),
        "worksheet_available": bool(manifest.get("worksheet", {}).get("sha256")) if manifest else None,
        "fingerprint": manifest.get("fingerprint"),
    }


@router.get("/runs/{run_id}/preparation")
async def get_preparation(run_id: int, _: SessionAdmin, db: Db) -> dict | None:
    row = await db.get(ReportPreparation, run_id)
    return _preparation_out(row) if row else None


class PreparationStart(BaseModel):
    team_ids: list[Annotated[int, Field(gt=0)]] | None = Field(default=None, min_length=1, max_length=15)


@router.post("/runs/{run_id}/preparation", status_code=202)
async def start_preparation(run_id: int, user: SessionAdmin, db: Db, state: State,
                            body: PreparationStart | None = None) -> dict:
    if await db.get(Run, run_id) is None:
        raise HTTPException(404, "Run not found")
    row = await db.get(ReportPreparation, run_id, with_for_update=True)
    if row and (scan := await db.get(ReportTableScan, row.execution_id)):
        if scan.status == "queued" or (scan.status == "scanning" and not _scan_stale(scan)):
            raise HTTPException(409, "Wait for the current table scan")
        recovery_rows = await db.scalars(select(ReportRecovery).where(
            ReportRecovery.scan_id == scan.id, ReportRecovery.status.in_(("queued", "running")),
        ))
        if any(_recovery_out(attempt)["status"] in {"queued", "running"} for attempt in recovery_rows):
            raise HTTPException(409, "Wait for pending model recovery")
        for job in await db.scalars(select(ReportTaxonomyJob).where(
            ReportTaxonomyJob.scan_id == scan.id, ReportTaxonomyJob.status.in_(("queued", "running")),
        )):
            if not _taxonomy_interrupted(job):
                raise HTTPException(409, "Wait for the current taxonomy job")
        for job in await db.scalars(select(ReportSemanticJob).where(
            ReportSemanticJob.scan_id == scan.id, ReportSemanticJob.status.in_(("queued", "running")),
        )):
            if not _semantic_interrupted(job):
                raise HTTPException(409, "Wait for the current semantic job")
    team_ids = sorted(set(body.team_ids)) if body and body.team_ids is not None else None
    if row and (row.status == "queued" or _preparation_out(row)["status"] == "preparing"):
        if body is not None and (row.manifest or {}).get("pilot_team_ids") != team_ids:
            raise HTTPException(409, "Wait for the current preparation")
    if team_ids:
        known = set(await db.scalars(select(Team.id).where(
            Team.run_id == run_id, Team.id.in_(team_ids), Team.file_key != "",
        )))
        if known != set(team_ids):
            raise HTTPException(422, "Pilot team IDs must belong to this run and have a work")
    new_id = uuid4().hex
    values = {"execution_id": new_id, "status": "queued", "phase": "queued",
              "manifest": {"pilot_team_ids": team_ids} if team_ids else None, "error": None, "updated_at": now()}
    created = False
    if row is None:
        db.add(ReportPreparation(source_run_id=run_id, **values))
        created = True
    elif row.status != "queued" and _preparation_out(row)["status"] != "preparing":
        update_result = await db.execute(update(ReportPreparation).where(
            ReportPreparation.source_run_id == run_id,
            ReportPreparation.execution_id == row.execution_id,
            ReportPreparation.status == row.status,
            ReportPreparation.updated_at == row.updated_at,
        ).values(**values).execution_options(synchronize_session=False))
        created = update_result.rowcount == 1
    if created:
        db.add(AuditLog(user_id=user.id, action="report_preparation_requested",
                        details={"run_id": run_id, "execution_id": new_id}))
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        if await db.get(ReportPreparation, run_id) is None:
            raise
    row = await db.get(ReportPreparation, run_id, populate_existing=True)
    if row.status == "queued":
        try:
            await state.queue.enqueue_job("prepare_report_job", run_id, row.execution_id,
                                          _job_id=f"report:prepare:{row.execution_id}", _queue_name=QUEUE)
        except Exception:
            await db.execute(update(ReportPreparation).where(
                ReportPreparation.execution_id == row.execution_id, ReportPreparation.status == "queued",
            ).values(status="failed", error="queue_unavailable", updated_at=now()))
            await db.commit()
            row = await db.get(ReportPreparation, run_id, populate_existing=True)
    return _preparation_out(row)


def _scan_stale(scan: ReportTableScan) -> bool:
    updated = scan.updated_at.replace(tzinfo=scan.updated_at.tzinfo or timezone.utc)
    return scan.status == "scanning" and updated <= now() - SCAN_STALE_AFTER


async def _scan_status(db: Db, scan: ReportTableScan) -> dict:
    counted = (await db.execute(select(
        ReportTableScanWork.outcome, ReportTableScanWork.candidate_rows, ReportTableScanWork.candidate_slides,
    ).where(ReportTableScanWork.scan_id == scan.id))).all()
    outcomes = Counter(row.outcome for row in counted)
    stale = _scan_stale(scan)
    return {
        "scan_id": scan.id, "status": "failed" if stale else scan.status,
        "error": "interrupted" if stale else scan.error,
        "total": scan.source["eligible_with_hash"], "processed": len(counted), "successful": outcomes["done"],
        "failures": {name: count for name, count in outcomes.items() if name != "done"},
        "candidate_rows": sum(row.candidate_rows for row in counted),
        "candidate_slides": sum(row.candidate_slides for row in counted),
    }


@router.get("/runs/{run_id}/table-scan")
async def get_table_scan(run_id: int, _: SessionAdmin, db: Db) -> dict | None:
    prep = await db.get(ReportPreparation, run_id)
    scan = await db.get(ReportTableScan, prep.execution_id) if prep else None
    return await _scan_status(db, scan) if scan else None


@router.post("/runs/{run_id}/table-scan", status_code=202)
async def start_table_scan(run_id: int, user: SessionAdmin, db: Db, state: State) -> dict:
    if await db.get(Run, run_id) is None:
        raise HTTPException(404, "Run not found")
    prep = await db.get(ReportPreparation, run_id, with_for_update=True)
    if prep is None or prep.status != "ready" or not prep.manifest or not prep.manifest["eligible_with_hash"]:
        raise HTTPException(409, "Prepare eligible source PDFs before scanning")
    scan_id = prep.execution_id
    scan = await db.get(ReportTableScan, scan_id, with_for_update=True)
    if scan is None:
        scan = ReportTableScan(id=scan_id, source_run_id=run_id, source=prep.manifest, status="queued")
        db.add(scan)
        db.add(AuditLog(user_id=user.id, action="report_table_scan_requested", details={"scan_id": scan.id}))
    elif scan.status in {"complete", "failed"} or _scan_stale(scan):
        outcome = await _scan_status(db, scan)
        if scan.status == "complete" and not outcome["failures"]:
            return outcome
        scan.status, scan.error, scan.updated_at = "queued", None, now()
        await db.execute(delete(ReportTableScanWork).where(
            ReportTableScanWork.scan_id == scan_id, ReportTableScanWork.outcome != "done",
        ))
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        scan = await db.get(ReportTableScan, scan_id)
        if scan is None:
            raise
    if scan.status == "queued":
        try:
            await state.queue.enqueue_job("scan_report_tables_job", scan.id,
                                          _job_id=f"report:scan:{scan.id}:{scan.updated_at.isoformat()}",
                                          _queue_name=QUEUE)
        except Exception:
            await db.execute(update(ReportTableScan).where(
                ReportTableScan.id == scan.id, ReportTableScan.status == "queued",
            ).values(status="failed", error="queue_unavailable", updated_at=now()))
            await db.commit()
    scan = await db.get(ReportTableScan, scan.id, populate_existing=True)
    return await _scan_status(db, scan)


class SlideSelection(BaseModel):
    team_id: int = Field(gt=0)
    slide: int = Field(gt=0)
    table: Literal[1, 2, 3]


class RecoveryStart(SlideSelection):
    input_hash: str = Field(pattern=r"^[a-f0-9]{32}$")


async def _recovery_scan(db: Db, run_id: int) -> ReportTableScan:
    prep = await db.get(ReportPreparation, run_id)
    scan = await db.get(ReportTableScan, prep.execution_id) if prep else None
    if scan is None or scan.status != "complete":
        raise HTTPException(409, "Complete table scanning first")
    return scan


@router.get("/runs/{run_id}/recoverable-slides")
async def list_recoverable_slides(run_id: int, _: SessionAdmin, db: Db) -> list[dict]:
    scan = await _recovery_scan(db, run_id)
    rows = (await db.execute(select(
        ReportTableScanWork.team_id, Team.name, ReportTableScanWork.evidence,
    ).join(Team, Team.id == ReportTableScanWork.team_id).where(
        ReportTableScanWork.scan_id == scan.id, ReportTableScanWork.outcome == "done",
        Team.run_id == run_id,
    ).order_by(Team.name, Team.id))).all()
    return [{"team_id": row.team_id, "team_name": row.name, "slide": slide, "table": table}
            for row in rows for slide, table in recoverable_slides(row.evidence)]


async def _report_model(db: Db, selected_id: str | None = None) -> dict:
    try:
        return await model_config(db, selected_id)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


async def _recovery_config(db: Db, model: dict | None = None) -> dict:
    model = model if model is not None else await _report_model(db)
    try:
        prompt = await resolve_prompt(db, "report_extract")
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    return {**model, "prompt": {"version": prompt.version, "hash": prompt.hash, "text": prompt.text}}


async def _prepare_recovery_selection(state: State, scan_id: str, selection: SlideSelection, config: dict):
    try:
        return await prepare_recovery(
            state.sessions, state.stores.data, scan_id, selection.team_id, selection.slide, selection.table,
            prompt=config["prompt"]["text"], model_config=config,
        )
    except RecoveryError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/runs/{run_id}/recovery-preview")
async def preview_recovery(run_id: int, selection: SlideSelection, _: SessionAdmin, db: Db, state: State) -> Response:
    scan = await _recovery_scan(db, run_id)
    config = await _recovery_config(db)
    prepared = await _prepare_recovery_selection(state, scan.id, selection, config)
    payload = {"input_hash": prepared.input_hash, "text": prepared.source, "max_output_tokens": MAX_OUTPUT_TOKENS,
               "model_id": config["id"], "prompt_version": config["prompt"]["version"],
               "reservation_rub": recovery_reservation(prepared, config)}
    return Response(json.dumps(payload, ensure_ascii=False), media_type="application/json",
                    headers={"Cache-Control": "no-store"})


def _recovery_out(row: ReportRecovery) -> dict:
    result = row.result or {}
    stale = row.status == "running" and row.updated_at.replace(
        tzinfo=row.updated_at.tzinfo or timezone.utc,
    ) <= now() - timedelta(seconds=RECOVERY_TIMEOUT_SECONDS * 2)
    return {
        "id": row.id, "team_id": row.team_id, "table": row.table_number, "slide": row.slide,
        "input_hash": row.input_hash,
        "status": "failed" if stale else row.status, "error": "interrupted" if stale else row.error,
        "model_id": row.model_config["id"], "prompt_version": row.model_config.get("prompt", {}).get("version"),
        "accepted_rows": len(result.get("rows", ())), "rows": result.get("rows", []),
        "rejected_rows": result.get("rejected"), "input_tokens": result.get("input_tokens"),
        "output_tokens": result.get("output_tokens"), "cost_rub": result.get("cost_rub"),
    }


@router.get("/runs/{run_id}/recoveries")
async def list_recoveries(run_id: int, _: SessionAdmin, db: Db) -> list[dict]:
    scan = await _recovery_scan(db, run_id)
    rows = await db.scalars(select(ReportRecovery).where(ReportRecovery.scan_id == scan.id)
                            .order_by(ReportRecovery.updated_at.desc()))
    return [_recovery_out(row) for row in rows]


async def _lock_recovery_scan(db: Db, run_id: int, scan_id: str) -> None:
    prep = await db.get(ReportPreparation, run_id, with_for_update=True, populate_existing=True)
    if prep is None or prep.execution_id != scan_id:
        raise HTTPException(409, "Report recovery preview changed")


def _recovery_id(scan_id: str, selection: RecoveryStart) -> str:
    return hash_obj([scan_id, selection.team_id, selection.slide, selection.table, selection.input_hash])


async def _enqueue_recovery(state: State, attempt: ReportRecovery) -> None:
    if attempt.status == "queued":
        try:
            await state.queue.enqueue_job("recover_report_table_job", attempt.id,
                                          _job_id=f"report:recover:{attempt.id}", _queue_name=QUEUE)
        except Exception:
            raise HTTPException(503, "Report queue is unavailable") from None


@router.post("/runs/{run_id}/recoveries", status_code=202)
async def start_recovery(run_id: int, selection: RecoveryStart, user: SessionAdmin, db: Db, state: State) -> dict:
    scan = await _recovery_scan(db, run_id)
    work = await db.get(ReportTableScanWork, (scan.id, selection.team_id))
    if work is None or work.outcome != "done" or (selection.slide, selection.table) not in recoverable_slides(work.evidence):
        raise HTTPException(404, "Slide candidate not found")
    await _lock_recovery_scan(db, run_id, scan.id)
    recovery_id = _recovery_id(scan.id, selection)
    attempt = await db.get(ReportRecovery, recovery_id)
    if attempt is None:
        model_config = await _recovery_config(db)
        prepared = await _prepare_recovery_selection(state, scan.id, selection, model_config)
        if prepared.input_hash != selection.input_hash:
            raise HTTPException(409, "Report recovery preview changed")
        attempt = ReportRecovery(
            id=recovery_id, scan_id=scan.id, team_id=selection.team_id, slide=selection.slide,
            table_number=selection.table, input_hash=selection.input_hash, model_config=model_config, status="queued",
        )
        db.add(attempt)
        db.add(AuditLog(user_id=user.id, action="report_recovery_requested", details={"recovery_id": recovery_id}))
        try:
            await db.commit()
        except IntegrityError:
            await db.rollback()
            attempt = await db.get(ReportRecovery, recovery_id)
            if attempt is None:
                raise
    await _enqueue_recovery(state, attempt)
    return _recovery_out(attempt)


class RecoveryBatchStart(BaseModel):
    selections: list[RecoveryStart] = Field(min_length=1, max_length=20)
    cap_rub: float = Field(gt=0, le=100)


async def _batch_attempts(db: Db, batch: ReportRecoveryBatch) -> list[ReportRecovery]:
    attempts = await db.scalars(select(ReportRecovery).where(
        ReportRecovery.scan_id == batch.scan_id, ReportRecovery.id.in_(batch.reservations),
    ))
    by_id = {row.id: row for row in attempts}
    return [by_id[key] for key in batch.reservations]


def _batch_out(batch: ReportRecoveryBatch, attempts: list[ReportRecovery]) -> dict:
    entries = []
    accounted = 0.0
    for attempt in attempts:
        entry = _recovery_out(attempt)
        reservation = batch.reservations[attempt.id]
        if reservation is not None:
            cost = entry["cost_rub"]
            if cost is not None:
                accounted += cost
            elif entry["status"] in {"queued", "running"} or attempt.status == "running" or (
                attempt.result or {}
            ).get("provider_requested"):
                accounted += reservation
        entries.append({**entry, "reused": reservation is None})
    return {"id": batch.id, "cap_rub": batch.cap_rub, "accounted_rub": round(accounted, 6), "entries": entries}


@router.get("/runs/{run_id}/recovery-batches")
async def latest_recovery_batch(run_id: int, _: SessionAdmin, db: Db) -> dict | None:
    scan = await _recovery_scan(db, run_id)
    batch = await db.scalar(select(ReportRecoveryBatch).where(ReportRecoveryBatch.scan_id == scan.id)
                            .order_by(ReportRecoveryBatch.created_at.desc(), ReportRecoveryBatch.id).limit(1))
    return _batch_out(batch, await _batch_attempts(db, batch)) if batch else None


@router.post("/runs/{run_id}/recovery-batches", status_code=202)
async def start_recovery_batch(run_id: int, body: RecoveryBatchStart, user: SessionAdmin, db: Db, state: State) -> dict:
    return await _start_recovery_batch(run_id, body, user, db, state)


async def _start_recovery_batch(
    run_id: int, body: RecoveryBatchStart, user: SessionAdmin, db: Db, state: State,
    *, model: dict | None = None, legacy_plan: bool = False,
) -> dict:
    scan = await _recovery_scan(db, run_id)
    scopes = {(item.team_id, item.slide, item.table) for item in body.selections}
    if len(scopes) != len(body.selections):
        raise HTTPException(422, "Duplicate recovery selection")
    ids = {_recovery_id(scan.id, item): item for item in body.selections}
    batch_id = hash_obj([scan.id, sorted(ids), body.cap_rub])
    await _lock_recovery_scan(db, run_id, scan.id)
    batch = await db.get(ReportRecoveryBatch, batch_id)
    if batch is None:
        existing = {row.id: row for row in await db.scalars(select(ReportRecovery).where(ReportRecovery.id.in_(ids)))}
        config = None
        if len(existing) < len(ids):
            if legacy_plan:
                # The previous coordinator hashed the former recovery model when planning this batch.
                setting = await db.get(AppSetting, "report.model.report_extract")
                model = await _report_model(db, setting.value if setting and isinstance(setting.value, str) else DEFAULT_MODEL)
            config = await _recovery_config(db, model)
        reservations = {}
        attempts = []
        for recovery_id, selection in ids.items():
            if recovery_id in existing:
                reservations[recovery_id] = None
                attempts.append(existing[recovery_id])
                continue
            prepared = await _prepare_recovery_selection(state, scan.id, selection, config)
            if prepared.input_hash != selection.input_hash:
                raise HTTPException(409, "Report recovery preview changed")
            reservations[recovery_id] = recovery_reservation(prepared, config)
            attempts.append(ReportRecovery(
                id=recovery_id, scan_id=scan.id, team_id=selection.team_id, slide=selection.slide,
                table_number=selection.table, input_hash=selection.input_hash, model_config=config, status="queued",
            ))
        if round(sum(value for value in reservations.values() if value is not None), 6) > body.cap_rub:
            raise HTTPException(409, "Recovery batch exceeds budget")
        batch = ReportRecoveryBatch(id=batch_id, scan_id=scan.id, cap_rub=body.cap_rub, reservations=reservations)
        db.add(batch)
        db.add_all([row for row in attempts if row.id not in existing])
        db.add(AuditLog(user_id=user.id, action="report_recovery_batch_requested",
                        details={"batch_id": batch.id, "size": len(attempts), "cap_rub": body.cap_rub}))
        await db.commit()
    else:
        attempts = await _batch_attempts(db, batch)
    for attempt in attempts:
        await _enqueue_recovery(state, attempt)
    return _batch_out(batch, attempts)


@router.post("/runs/{run_id}/recovery-batches/{batch_id}/resume", status_code=202)
async def resume_recovery_batch(run_id: int, batch_id: str, _: SessionAdmin, db: Db, state: State) -> dict:
    scan = await _recovery_scan(db, run_id)
    batch = await db.get(ReportRecoveryBatch, batch_id)
    if batch is None or batch.scan_id != scan.id:
        raise HTTPException(404, "Recovery batch not found")
    attempts = await _batch_attempts(db, batch)
    for attempt in attempts:
        await _enqueue_recovery(state, attempt)
    return _batch_out(batch, attempts)


async def _draft_inputs(db: Db, scan: ReportTableScan) -> tuple[list[ReportTableScanWork], list[ReportRecovery]]:
    recoveries = list(await db.scalars(select(ReportRecovery).where(ReportRecovery.scan_id == scan.id)
                                       .order_by(ReportRecovery.updated_at, ReportRecovery.id)))
    if any(_recovery_out(row)["status"] in {"queued", "running"} for row in recoveries):
        raise HTTPException(409, "Wait for pending model recovery")
    items = list(await db.scalars(select(ReportTableScanWork).where(ReportTableScanWork.scan_id == scan.id)))
    return items, recoveries


def _semantic_corpus_counts(items: list[ReportTableScanWork], recoveries: list[ReportRecovery]) -> dict:
    rows, _ = collect_draft_evidence(items, recoveries)
    corpus = build_corpus({key: row.evidence for key, row in rows.items()})
    return {"works": len({row.work_id for row in rows.values()}), "rows": len(rows),
            "records": len(corpus), "aspects": dict(Counter(record.aspect for record in corpus))}


@router.get("/runs/{run_id}/semantic-readiness")
async def semantic_readiness(run_id: int, _: SessionAdmin, db: Db) -> dict:
    return await _semantic_readiness(run_id, db)


async def _semantic_readiness(run_id: int, db: Db, model: dict | None = None) -> dict:
    scan = await _recovery_scan(db, run_id)
    items, recoveries = await _draft_inputs(db, scan)
    corpus = await asyncio.to_thread(_semantic_corpus_counts, items, recoveries)
    steps = []
    if model is None:
        try:
            model = await model_config(db)
        except ValueError:
            pass
    for stage in STAGES:
        if stage == "report_extract":
            continue
        try:
            prompt = await resolve_prompt(db, stage)
            steps.append({"stage": stage, "model_id": model["id"] if model else None, "prompt_version": prompt.version})
        except ValueError:
            steps.append({"stage": stage, "model_id": None, "prompt_version": None})
    return {"scan_id": scan.id, "corpus": corpus, "steps": steps}


class TaxonomyStart(BaseModel):
    cap_rub: float = Field(gt=0, le=100)


def _taxonomy_interrupted(job: ReportTaxonomyJob) -> bool:
    updated = job.updated_at.replace(tzinfo=job.updated_at.tzinfo or timezone.utc)
    return job.status == "running" and updated < now() - timedelta(seconds=TAXONOMY_TIMEOUT * 2)


def _taxonomy_out(job: ReportTaxonomyJob) -> dict:
    steps = job.progress["steps"]
    interrupted = _taxonomy_interrupted(job)
    return {"id": job.id, "status": "failed" if interrupted else job.status, "sample_size": len(job.inputs["records"]),
            "cap_rub": job.progress.get("cap_rub", job.inputs["cap_rub"]), "spent_rub": job.progress["spent_rub"],
            "completed_steps": len(steps), "rejected_categories": sum(step.get("rejected", 0) for step in steps),
            "parent_id": job.inputs.get("parent_id"), "mechanism_policy": job.inputs.get("mechanism_policy"),
            "reused_from": job.inputs.get("reused_from"), "categories": steps[-1]["categories"] if steps else [],
            "diagnostic": job.progress.get("diagnostic"),
            "error": "interrupted" if interrupted else job.progress.get("error")}


@router.get("/runs/{run_id}/taxonomy")
async def latest_taxonomy(run_id: int, _: SessionAdmin, db: Db) -> dict | None:
    scan = await _recovery_scan(db, run_id)
    job = await db.scalar(select(ReportTaxonomyJob).where(ReportTaxonomyJob.scan_id == scan.id)
                          .order_by(ReportTaxonomyJob.updated_at.desc(), ReportTaxonomyJob.id).limit(1))
    return _taxonomy_out(job) if job else None


@router.post("/runs/{run_id}/taxonomy", status_code=202)
async def start_taxonomy(run_id: int, body: TaxonomyStart, user: SessionAdmin, db: Db, state: State) -> dict:
    return await _start_taxonomy(run_id, body, user, db, state)


async def _start_taxonomy(
    run_id: int, body: TaxonomyStart, user: SessionAdmin, db: Db, state: State,
    *, model: dict | None = None,
) -> dict:
    scan = await _recovery_scan(db, run_id)
    await db.scalar(select(ReportTableScan.id).where(ReportTableScan.id == scan.id).with_for_update())
    running = await db.scalar(select(ReportTaxonomyJob).where(ReportTaxonomyJob.scan_id == scan.id,
                              ReportTaxonomyJob.status.in_(("queued", "running"))).limit(1))
    if running is not None:
        job = running
    else:
        items, recoveries = await _draft_inputs(db, scan)
        worksheet = scan.source["worksheet"]
        if not worksheet.get("sha256"):
            raise HTTPException(409, "Taxonomy requires a pinned worksheet")
        raw = await state.stores.data.get(worksheet["key"])
        if raw is None or sha256_bytes(raw) != worksheet["sha256"]:
            raise HTTPException(409, "Pinned worksheet changed")
        rows, _ = await asyncio.to_thread(collect_draft_evidence, items, recoveries)
        names = {work["team_name"] for work in scan.source["works"] if work.get("team_name")}
        records = await asyncio.to_thread(taxonomy_sample, rows, names, raw)
        if not records:
            raise HTTPException(422, "No usable taxonomy evidence")
        model = model if model is not None else await _report_model(db)
        configs = {}
        for stage in TAXONOMY_STAGES:
            try:
                prompt = await resolve_prompt(db, stage)
            except ValueError as exc:
                raise HTTPException(409, str(exc)) from exc
            text = prompt.text + MECHANISM_TAXONOMY_INSTRUCTIONS
            configs[stage] = {"model": model, "prompt": text, "version": prompt.version, "hash": hash_obj(text)}
        inputs = {"records": records, "configs": configs, "cap_rub": body.cap_rub, "mechanism_policy": MECHANISM_POLICY}
        job_id = hash_obj([scan.id, inputs])
        job = await db.get(ReportTaxonomyJob, job_id)
        if job is None:
            job = ReportTaxonomyJob(id=job_id, scan_id=scan.id, inputs=inputs, status="queued",
                                    progress={"spent_rub": 0.0, "steps": []})
            db.add(job)
            db.add(AuditLog(user_id=user.id, action="report_taxonomy_requested",
                            details={"run_id": run_id, "job_id": job_id}))
            try:
                await db.commit()
            except IntegrityError:
                await db.rollback()
                job = await db.get(ReportTaxonomyJob, job_id)
                if job is None:
                    raise
    await _enqueue_taxonomy(state, job)
    return _taxonomy_out(job)


async def _enqueue_taxonomy(state: State, job: ReportTaxonomyJob) -> None:
    if job.status == "queued":
        attempt = job.progress.get("attempt", 0)
        try:
            await state.queue.enqueue_job("report_taxonomy_job", job.id,
                                          _job_id=f"report:taxonomy:{job.id}:{attempt}", _queue_name=QUEUE)
        except Exception:
            raise HTTPException(503, "Report queue is unavailable") from None


@router.post("/runs/{run_id}/taxonomy/{job_id}/retry", status_code=202)
async def retry_taxonomy(run_id: int, job_id: str, user: SessionAdmin, db: Db, state: State,
                         body: TaxonomyStart | None = None) -> dict:
    scan = await _recovery_scan(db, run_id)
    job = await db.get(ReportTaxonomyJob, job_id, with_for_update=True)
    if job is None or job.scan_id != scan.id:
        raise HTTPException(404, "Taxonomy not found")
    if _taxonomy_interrupted(job) or (job.status == "failed" and job.progress.get("error") in {
        "provider_error", "invalid_response", "budget_limit",
    }):
        previous = job.progress.get("cap_rub", job.inputs["cap_rub"])
        cap = body.cap_rub if body else previous
        if cap < previous or (job.progress.get("error") == "budget_limit" and cap <= previous):
            raise HTTPException(422, "Increase the taxonomy budget")
        job.status = "queued"
        job.progress = {**job.progress, "attempt": job.progress.get("attempt", 0) + 1, "error": None, "diagnostic": None, "cap_rub": cap}
        job.updated_at = now()
        db.add(AuditLog(user_id=user.id, action="report_taxonomy_retried", details={"job_id": job.id}))
        await db.commit()
    elif job.status != "queued":
        raise HTTPException(409, "Taxonomy cannot be retried")
    await _enqueue_taxonomy(state, job)
    return _taxonomy_out(job)


@router.get("/runs/{run_id}/taxonomy/versions")
async def taxonomy_versions(run_id: int, _: SessionAdmin, db: Db) -> list[dict]:
    scan = await _recovery_scan(db, run_id)
    jobs = await db.scalars(select(ReportTaxonomyJob).where(
        ReportTaxonomyJob.scan_id == scan.id, ReportTaxonomyJob.status.in_(("complete", "approved")),
    ).order_by(ReportTaxonomyJob.updated_at.desc(), ReportTaxonomyJob.id))
    return [_taxonomy_out(job) for job in jobs]


@router.get("/runs/{run_id}/taxonomy/reusable")
async def reusable_taxonomies(run_id: int, _: SessionAdmin, db: Db) -> list[dict]:
    await _recovery_scan(db, run_id)
    rows = (await db.execute(select(
        ReportTaxonomyJob.id, Run.id.label("run_id"), Run.name,
    ).join(ReportTableScan, ReportTableScan.id == ReportTaxonomyJob.scan_id)
     .join(Run, Run.id == ReportTableScan.source_run_id)
     .where(ReportTaxonomyJob.status == "approved", Run.id != run_id)
     .order_by(ReportTaxonomyJob.updated_at.desc(), ReportTaxonomyJob.id))).all()
    return [{"id": row.id, "run_id": row.run_id, "run_name": row.name} for row in rows]


class TaxonomyReuse(BaseModel):
    source_id: str = Field(pattern=r"^[a-f0-9]{32}$")


@router.post("/runs/{run_id}/taxonomy/reuse", status_code=201)
async def reuse_taxonomy(run_id: int, body: TaxonomyReuse, user: SessionAdmin, db: Db) -> dict:
    scan = await _recovery_scan(db, run_id)
    await _lock_recovery_scan(db, run_id, scan.id)
    parent = await db.get(ReportTaxonomyJob, body.source_id)
    if parent is None or parent.status != "approved":
        raise HTTPException(422, "Choose an approved taxonomy")
    original_scan = await db.get(ReportTableScan, parent.scan_id)
    if original_scan is None or original_scan.source_run_id == run_id:
        raise HTTPException(422, "Choose a taxonomy from another run")
    job_id = hash_obj(["reuse", scan.id, parent.id])
    if existing := await db.get(ReportTaxonomyJob, job_id):
        return _taxonomy_out(existing)
    categories = [{**item, "example_ids": []} for item in parent.progress["steps"][-1]["categories"]]
    job = ReportTaxonomyJob(
        id=job_id, scan_id=scan.id, status="complete",
        inputs={"cap_rub": 0.0, "records": [], "mechanism_policy": parent.inputs.get("mechanism_policy"),
                "reused_from": {"run_id": original_scan.source_run_id, "taxonomy_id": parent.id}},
        progress={"spent_rub": 0.0, "steps": [{"stage": "reuse", "categories": categories}]},
    )
    db.add(job)
    db.add(AuditLog(user_id=user.id, action="report_taxonomy_reused",
                    details={"job_id": job_id, "source_id": parent.id, "run_id": run_id}))
    await db.commit()
    return _taxonomy_out(job)


class EditedCategory(BaseModel):
    id: str = Field(pattern=r"^[a-z][a-z0-9_]{0,63}$")
    aspect: Aspect
    name: str = Field(min_length=1, max_length=160)
    definition: str = Field(min_length=1, max_length=600)
    example_ids: list[str] = Field(default_factory=list, max_length=28)


class TaxonomyRevision(BaseModel):
    categories: list[EditedCategory] = Field(min_length=1, max_length=100)


@router.post("/runs/{run_id}/taxonomy/{job_id}/revision", status_code=201)
async def revise_taxonomy(run_id: int, job_id: str, body: TaxonomyRevision, user: SessionAdmin, db: Db) -> dict:
    scan = await _recovery_scan(db, run_id)
    parent = await db.get(ReportTaxonomyJob, job_id, with_for_update=True)
    if parent is None or parent.scan_id != scan.id:
        raise HTTPException(404, "Taxonomy not found")
    if parent.status not in {"complete", "approved"}:
        raise HTTPException(409, "Taxonomy cannot be edited")
    aspects = {item["evidence_id"]: item["aspect"] for item in parent.inputs["records"]}
    categories = []
    ids = set()
    names = set()
    for item in body.categories:
        name, definition = item.name.strip(), item.definition.strip()
        label = (item.aspect, " ".join(name.casefold().split()))
        if item.id in ids or label in names or not name or not definition:
            raise HTTPException(422, "Invalid or duplicate category")
        if any(aspects.get(key) != item.aspect for key in item.example_ids):
            raise HTTPException(422, "Category example must match its aspect")
        ids.add(item.id)
        names.add(label)
        categories.append({**item.model_dump(), "name": name, "definition": definition,
                           "example_ids": sorted(set(item.example_ids))})
    categories.sort(key=lambda category: category["id"])
    revision_id = hash_obj([job_id, categories])
    if existing := await db.get(ReportTaxonomyJob, revision_id):
        return _taxonomy_out(existing)
    steps = parent.progress["steps"]
    revision = ReportTaxonomyJob(
        id=revision_id, scan_id=scan.id, status="complete", inputs={**parent.inputs, "parent_id": job_id},
        progress={**parent.progress, "steps": [*steps[:-1], {**steps[-1], "categories": categories}]},
    )
    db.add(revision)
    db.add(AuditLog(user_id=user.id, action="report_taxonomy_revised",
                    details={"job_id": revision_id, "parent_id": job_id}))
    await db.commit()
    return _taxonomy_out(revision)


@router.put("/runs/{run_id}/taxonomy/{job_id}/approve")
async def approve_taxonomy(run_id: int, job_id: str, user: SessionAdmin, db: Db) -> dict:
    scan = await _recovery_scan(db, run_id)
    job = await db.get(ReportTaxonomyJob, job_id, with_for_update=True)
    if job is None or job.scan_id != scan.id:
        raise HTTPException(404, "Taxonomy not found")
    if job.status == "complete" and job.progress["steps"][-1]["categories"]:
        job.status = "approved"
        job.updated_at = now()
        db.add(AuditLog(user_id=user.id, action="report_taxonomy_approved", details={"job_id": job.id}))
        await db.commit()
    elif job.status != "approved":
        raise HTTPException(409, "Taxonomy cannot be approved")
    return _taxonomy_out(job)


async def _pinned_worksheet(scan: ReportTableScan, state: State) -> bytes | None:
    worksheet = scan.source["worksheet"]
    if not worksheet.get("sha256"):
        return None
    raw = await state.stores.data.get(worksheet["key"])
    if raw is None or sha256_bytes(raw) != worksheet["sha256"]:
        raise HTTPException(409, "Pinned worksheet changed")
    return raw


async def _assemble_current(db: Db, state: State, scan: ReportTableScan,
                            items: list[ReportTableScanWork], recoveries: list[ReportRecovery],
                            raw: bytes | None) -> dict:
    run_id = scan.source_run_id
    glossary_id, glossary = await active_glossary(db)
    roster = await active_roster(db, run_id)
    join_key = None
    if roster is not None:
        join_key = partial(roster_key, state.secrets.require("app", "session_secret"), run_id)
        if roster.payload["key_id"] != join_key():
            raise HTTPException(409, "Roster join key changed")
    return await asyncio.to_thread(assemble_draft, scan.source, scan.id, items, recoveries, raw,
                                      glossary=glossary, glossary_id=glossary_id,
                                      attached_roster=roster_source(roster) if roster else None,
                                      join_key=join_key)


class SemanticBudget(BaseModel):
    cap_rub: float = Field(gt=0, le=1500)


class SemanticStart(SemanticBudget):
    taxonomy_id: str = Field(pattern=r"^[a-f0-9]{32}$")


def _semantic_interrupted(job: ReportSemanticJob) -> bool:
    updated = job.updated_at.replace(tzinfo=job.updated_at.tzinfo or timezone.utc)
    return job.status == "running" and updated < now() - timedelta(seconds=SEMANTIC_TIMEOUT * 2)


def _semantic_out(job: ReportSemanticJob) -> dict:
    progress = job.progress
    interrupted = _semantic_interrupted(job)
    return {"id": job.id, "status": "failed" if interrupted else job.status, "stage": progress.get("stage"),
            "error": "interrupted" if interrupted else progress.get("error"),
            "classified": len(progress.get("assignments", {})), "topics": len(progress.get("topics", {})),
            "classify_total": progress.get("classify_total"), "topics_total": progress.get("topics_total"),
            "spent_rub": progress["spent_rub"], "cap_rub": progress.get("cap_rub", job.inputs["cap_rub"]),
            "snapshot_id": progress.get("snapshot_id")}


@router.get("/runs/{run_id}/semantic")
async def latest_semantic(run_id: int, _: SessionAdmin, db: Db) -> dict | None:
    scan = await _recovery_scan(db, run_id)
    job = await db.scalar(select(ReportSemanticJob).where(ReportSemanticJob.scan_id == scan.id)
                          .order_by(ReportSemanticJob.updated_at.desc(), ReportSemanticJob.id).limit(1))
    return _semantic_out(job) if job else None


async def _enqueue_semantic(state: State, job: ReportSemanticJob) -> None:
    if job.status == "queued":
        try:
            attempt = job.progress.get("attempt", 0)
            await state.queue.enqueue_job("report_semantic_job", job.id,
                                          _job_id=f"report:semantic:{job.id}:{attempt}", _queue_name=QUEUE)
        except Exception:
            raise HTTPException(503, "Report queue is unavailable") from None


@router.post("/runs/{run_id}/semantic", status_code=202)
async def start_semantic(run_id: int, body: SemanticStart, user: SessionAdmin, db: Db, state: State) -> dict:
    return await _start_semantic(run_id, body, user, db, state)


async def _start_semantic(
    run_id: int, body: SemanticStart, user: SessionAdmin, db: Db, state: State,
    *, model: dict | None = None,
) -> dict:
    scan = await _recovery_scan(db, run_id)
    await db.scalar(select(ReportTableScan.id).where(ReportTableScan.id == scan.id).with_for_update())
    taxonomy = await db.get(ReportTaxonomyJob, body.taxonomy_id)
    if taxonomy is None or taxonomy.scan_id != scan.id or taxonomy.status != "approved":
        raise HTTPException(409, "Approve the taxonomy first")
    active = await db.scalar(select(ReportSemanticJob).where(
        ReportSemanticJob.scan_id == scan.id, ReportSemanticJob.status.in_(("queued", "running")),
    ).limit(1))
    if active:
        await _enqueue_semantic(state, active)
        return _semantic_out(active)
    items, recoveries = await _draft_inputs(db, scan)
    raw = await _pinned_worksheet(scan, state)
    if raw is None:
        raise HTTPException(409, "Taxonomy requires a pinned worksheet")
    base = await _assemble_current(db, state, scan, items, recoveries, raw)
    rows, _ = await asyncio.to_thread(collect_draft_evidence, items, recoveries)
    if not rows:
        raise HTTPException(422, "No usable taxonomy evidence")
    names = {work["team_name"] for work in scan.source["works"] if work.get("team_name")}
    safe_rows = await asyncio.to_thread(redact_evidence, rows, names, raw)
    reviewed_sources = taxonomy.inputs.get("reviewed_mechanism_sources", {})
    applied_sources = []
    for row_id, patch in reviewed_sources.items():
        row = safe_rows.get(row_id)
        if row is None or row.table != 2 or hash_obj(row.model_dump(mode="json")) != patch["row_fingerprint"]:
            continue
        citation = CitedValue.model_validate(patch["citation"])
        if "[скрыто]" in citation.text:
            continue
        safe_rows[row_id] = row.model_copy(update={"fields": {**row.fields, "uniqueness": citation}})
        applied_sources.append(row_id)
    prepared_rows = {key: {"work_id": rows[key].work_id, "evidence": value.model_dump(mode="json")}
                     for key, value in safe_rows.items()}
    model = model if model is not None else await _report_model(db)
    configs = {}
    for stage in (CLASSIFY, TOPICS):
        try:
            prompt = await resolve_prompt(db, stage)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        text = prompt.text
        if stage == CLASSIFY:
            text += CONTEXT_INSTRUCTIONS + MECHANISM_CLASSIFY_INSTRUCTIONS + MECHANISM_EVIDENCE_INSTRUCTIONS
        configs[stage] = {"model": model, "prompt": text, "version": prompt.version, "hash": hash_obj(text) if stage == CLASSIFY else prompt.hash}
    inputs = {"base": base, "rows": prepared_rows, "taxonomy_id": taxonomy.id,
              "categories": taxonomy.progress["steps"][-1]["categories"], "configs": configs,
              "cap_rub": body.cap_rub, "classification_context": CONTEXT_VERSION, "mechanism_policy": GROUNDED_MECHANISM_POLICY}
    if reviewed_sources:
        inputs["reviewed_mechanism_sources"] = {
            "requested": len(reviewed_sources), "applied": sorted(applied_sources),
        }
    if reused_from := taxonomy.inputs.get("reused_from"):
        inputs["taxonomy_reused_from"] = reused_from
    job_id = hash_obj([scan.id, inputs])
    job = await db.get(ReportSemanticJob, job_id)
    if job is None:
        run = await db.get(Run, run_id)
        job = ReportSemanticJob(id=job_id, scan_id=scan.id, status="queued",
                                inputs={**inputs, "name": f"Аналитический отчёт · {run.name}"[:160], "user_id": user.id},
                                progress={"spent_rub": 0.0})
        db.add(job)
        db.add(AuditLog(user_id=user.id, action="report_semantic_requested", details={"job_id": job.id}))
        await db.commit()
    await _enqueue_semantic(state, job)
    return _semantic_out(job)


@router.post("/runs/{run_id}/semantic/{job_id}/retry", status_code=202)
async def retry_semantic(run_id: int, job_id: str, user: SessionAdmin, db: Db, state: State,
                         body: SemanticBudget | None = None) -> dict:
    scan = await _recovery_scan(db, run_id)
    job = await db.get(ReportSemanticJob, job_id, with_for_update=True)
    if job is None or job.scan_id != scan.id:
        raise HTTPException(404, "Semantic job not found")
    if _semantic_interrupted(job) or (job.status == "failed" and job.progress.get("error") in {
        "provider_error", "invalid_response", "budget_limit", "interrupted",
    }):
        previous_cap = job.progress.get("cap_rub", job.inputs["cap_rub"])
        cap = body.cap_rub if body else previous_cap
        if cap < previous_cap or (job.progress.get("error") == "budget_limit" and cap <= previous_cap):
            raise HTTPException(422, "Increase the semantic budget")
        split_stage = job.progress.get("stage") if job.progress.get("error") == "invalid_response" else None
        job.status = "queued"
        job.progress = {**job.progress, "attempt": job.progress.get("attempt", 0) + 1,
                        "error": None, "cap_rub": cap, "split_next_classification": split_stage == CLASSIFY,
                        "split_next_topics": split_stage == TOPICS}
        job.updated_at = now()
        db.add(AuditLog(user_id=user.id, action="report_semantic_retried", details={"job_id": job.id}))
        await db.commit()
    elif job.status != "queued":
        raise HTTPException(409, "Semantic job cannot be retried")
    await _enqueue_semantic(state, job)
    return _semantic_out(job)


@router.post("/runs/{run_id}/draft", status_code=201)
async def create_draft(run_id: int, user: SessionAdmin, db: Db, state: State) -> dict:
    run = await db.get(Run, run_id)
    if run is None:
        raise HTTPException(404, "Run not found")
    scan = await _recovery_scan(db, run_id)
    items, recoveries = await _draft_inputs(db, scan)
    raw = await _pinned_worksheet(scan, state)
    payload = await _assemble_current(db, state, scan, items, recoveries, raw)
    snapshot_id = payload["snapshot_id"]
    if existing := await db.get(ReportSnapshot, snapshot_id):
        return _snapshot_summary(existing)
    report = ReportSnapshot(id=snapshot_id, source_run_id=run_id, name=f"Черновик · {run.name}"[:160],
                            payload=payload, created_by=user.id)
    db.add(report)
    db.add(AuditLog(user_id=user.id, action="report_draft_generated",
                    details={"snapshot_id": snapshot_id, "scan_id": scan.id}))
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        report = await db.get(ReportSnapshot, snapshot_id)
        if report is None:
            raise
    return _snapshot_summary(report)


class PipelineStart(BaseModel):
    cap_rub: float = Field(ge=1, le=1500)


def pipeline_out(job: ReportPipeline) -> dict:
    public = ("step", "done", "total", "skipped", "snapshot_id", "error", "cap_rub")
    return {"id": job.id, "status": job.status, **{key: job.progress.get(key) for key in public}}


@router.get("/runs/{run_id}/pipeline")
async def get_pipeline(run_id: int, _: SessionAdmin, db: Db) -> dict | None:
    job = await db.get(ReportPipeline, run_id)
    if job is None:
        return None
    result = pipeline_out(job)
    if job.status == "running" and result["step"] == "scan" and (scan_id := job.progress.get("scan_id")):
        scan = await db.get(ReportTableScan, scan_id)
        if scan and scan.source_run_id == run_id:
            result["done"] = await db.scalar(select(func.count()).select_from(ReportTableScanWork).where(
                ReportTableScanWork.scan_id == scan_id,
            ))
            result["total"] = scan.source["eligible_with_hash"]
    if job.status == "running" and result["step"] == "semantic" and (semantic_id := job.progress.get("semantic_id")):
        progress = await db.scalar(select(ReportSemanticJob.progress).where(
            ReportSemanticJob.id == semantic_id, ReportSemanticJob.scan_id == job.progress.get("scan_id"),
        ))
        if progress and (total := progress.get("classify_total")) is not None:
            result["done"] = len(progress.get("assignments", {})) + len(progress.get("topics", {}))
            result["total"] = total + (progress.get("topics_total") or 0)
    return result


@router.post("/runs/{run_id}/pipeline", status_code=202)
async def start_pipeline(run_id: int, body: PipelineStart, user: SessionAdmin, db: Db, state: State) -> dict:
    if await db.get(Run, run_id, with_for_update=True) is None:
        raise HTTPException(404, "Run not found")
    job = await db.get(ReportPipeline, run_id, with_for_update=True)
    if job is None or job.status != "running":
        model = await _report_model(db)
        prep = await db.get(ReportPreparation, run_id)
        scope = (prep.manifest or {}).get("pilot_team_ids") if prep else None
        if job is None:
            job = ReportPipeline(source_run_id=run_id)
            db.add(job)
        job.id, job.status, job.requested_by = uuid4().hex, "running", user.id
        job.progress = {"step": "prepare", "cap_rub": body.cap_rub, "pilot_team_ids": scope, "model": model}
        db.add(AuditLog(user_id=user.id, action="report_pipeline_started",
                        details={"run_id": run_id, "pipeline_id": job.id, "cap_rub": body.cap_rub}))
        await db.commit()
    await _wake_pipeline(state, run_id)
    return pipeline_out(job)


async def _wake_pipeline(state: State, run_id: int) -> None:
    try:
        await state.queue.enqueue_job("advance_report_pipeline_job", run_id, _queue_name=QUEUE)
    except Exception:
        # The periodic worker sweep will pick up the committed pipeline after Redis recovers.
        pass


@router.post("/runs/{run_id}/pipeline/resume", status_code=202)
async def resume_pipeline(run_id: int, user: SessionAdmin, db: Db, state: State,
                          body: PipelineStart | None = None) -> dict:
    job = await db.get(ReportPipeline, run_id, with_for_update=True)
    if job is None or job.status != "failed":
        raise HTTPException(409, "No failed pipeline to resume")
    old_error = job.progress.get("error")
    previous = job.progress["cap_rub"]
    cap = body.cap_rub if body else previous
    if cap < previous or (old_error == "budget_limit" and cap <= previous):
        raise HTTPException(422, "Increase the pipeline budget")
    job.status, job.requested_by = "running", user.id
    job.progress = {**job.progress, "error": None, "retry": old_error, "cap_rub": cap}
    await db.commit()
    await _wake_pipeline(state, run_id)
    return pipeline_out(job)
