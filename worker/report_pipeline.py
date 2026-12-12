"""Advance one persisted Report stage without waiting on the shared worker queue."""

from fastapi import HTTPException
from sqlalchemy import select

from api.routes import reports
from core.report.preparation import QUEUE
from core.report.taxonomy import MECHANISM_POLICY
from core.db import ReportPipeline, ReportRecoveryBatch, ReportSemanticJob, ReportTaxonomyJob, User

_TERMINAL = {"complete", "failed"}


class PipelineStopped(Exception):
    pass


def _scope(item: dict) -> tuple:
    return item["team_id"], item["slide"], item["table"]


async def _recover(state, db, run_id, user, p, allowance):
    planned = p.get("planned")
    if planned:
        if not p.get("batch_id") or p.get("retry"):
            batch = await reports._start_recovery_batch(
                run_id, reports.RecoveryBatchStart.model_validate(planned), user, db, state,
                model=p.get("model"), legacy_plan="model" not in p,
            )
            p.update(batch_id=batch["id"], retry=None)
        else:
            row = await db.get(ReportRecoveryBatch, p["batch_id"])
            if row is None:
                raise PipelineStopped("pipeline_changed")
            attempts = await reports._batch_attempts(db, row)
            for attempt in attempts:
                await reports._enqueue_recovery(state, attempt)
            batch = reports._batch_out(row, attempts)
        finished = sum(item["status"] in _TERMINAL for item in batch["entries"])
        p["done"] = p["recovered"] + finished
        if finished != len(batch["entries"]):
            return
        p.update(recovered=p["done"], recovery_spent=round(p.get("recovery_spent", 0) + batch["accounted_rub"], 6),
                 planned=None, batch_id=None)
        return

    if "candidates" not in p:
        candidates = await reports.list_recoverable_slides(run_id, user, db)
        prior = await reports.list_recoveries(run_id, user, db)
        if any(item["status"] not in _TERMINAL for item in prior):
            return
        seen = {_scope(item) for item in prior}
        remaining = [{key: value for key, value in item.items() if key != "team_name"}
                     for item in candidates if _scope(item) not in seen]
        p.update(candidates=remaining, total=len(candidates), cursor=0, skipped=0,
                 recovered=len(candidates) - len(remaining), done=len(candidates) - len(remaining))
    candidates = p["candidates"]
    if p["cursor"] >= len(candidates):
        p.update(step="taxonomy", done=0, total=2, retry=None)
        return

    scan_id = p["scan_id"]
    config = await reports._recovery_config(db, await _pinned_model(db, p))
    remaining = round(allowance - p.get("recovery_spent", 0), 6)
    reservation = 0.0
    selections = []
    # Bound each coordinator tick; the paid requests are separate worker jobs.
    for item in candidates[p["cursor"]:p["cursor"] + 10]:
        try:
            prepared = await reports._prepare_recovery_selection(state, scan_id, reports.SlideSelection(**item), config)
        except HTTPException as exc:
            if exc.detail not in {"source_needs_redaction", "input_too_large"}:
                raise
            p["skipped"] += 1
        else:
            price = reports.recovery_reservation(prepared, config)
            if round(reservation + price, 6) > min(remaining, 100):
                if selections:
                    break
                p["skipped"] += 1
            else:
                selections.append({**item, "input_hash": prepared.input_hash})
                reservation = round(reservation + price, 6)
        p["cursor"] += 1
    if selections:
        p["planned"] = {"selections": selections, "cap_rub": max(0.000001, reservation)}


async def _pinned_model(db, progress):
    if "model" not in progress:
        progress["model"] = await reports._report_model(db)
    return progress["model"]


async def _advance(state, db, job, user, p):
    run_id = job.source_run_id
    step = p["step"]
    allowance = round(p["cap_rub"] / 3, 6)
    if step == "prepare":
        prep = await reports.get_preparation(run_id, user, db)
        team_ids = p.get("pilot_team_ids")
        if prep and prep.get("pilot_team_ids") != team_ids:
            raise PipelineStopped("pipeline_changed")
        if not prep or prep["status"] == "queued" or p.get("retry") or (not p.get("prep_id") and prep["status"] == "failed"):
            prep = await reports.start_preparation(run_id, user, db, state, reports.PreparationStart(team_ids=team_ids))
            p.update(retry=None, prep_id=prep["execution_id"])
        if p.get("prep_id") and p["prep_id"] != prep["execution_id"]:
            raise PipelineStopped("pipeline_changed")
        p["prep_id"] = prep["execution_id"]
        if prep["status"] == "failed":
            raise PipelineStopped(prep["error"] or "prepare_failed")
        if prep["status"] == "ready":
            if not prep["worksheet_available"]:
                raise PipelineStopped("worksheet_missing")
            p.update(step="scan", done=0, total=None)
        return

    prep = await reports.get_preparation(run_id, user, db)
    if not prep or prep["execution_id"] != p["prep_id"]:
        raise PipelineStopped("pipeline_changed")
    if step == "scan":
        scan = await reports.get_table_scan(run_id, user, db)
        if not p.get("scan_id") or p.get("retry") or (scan and scan["status"] == "queued"):
            scan = await reports.start_table_scan(run_id, user, db, state)
            p.update(scan_id=scan["scan_id"], retry=None)
        if not scan or scan["scan_id"] != p["scan_id"]:
            raise PipelineStopped("pipeline_changed")
        p.update(done=scan["processed"], total=scan["total"])
        if scan["status"] == "failed":
            raise PipelineStopped(scan["error"] or "scan_failed")
        if scan["status"] == "complete":
            if not scan["successful"]:
                raise PipelineStopped("scan_failed")
            ready = await reports._semantic_readiness(run_id, db, p.get("model"))
            if any(not entry["model_id"] for entry in ready["steps"]):
                raise PipelineStopped("settings_missing")
            p.update(step="recover", done=0, total=None)
    elif step == "recover":
        await _recover(state, db, run_id, user, p, allowance)
    elif step == "taxonomy":
        taxonomy_budget = reports.TaxonomyStart(cap_rub=min(allowance, 100))
        if not p.get("taxonomy_id"):
            result = await reports.latest_taxonomy(run_id, user, db)
            if result and result["status"] in {"queued", "running"}:
                if result["status"] == "queued":
                    await reports._enqueue_taxonomy(state, await db.get(ReportTaxonomyJob, result["id"]))
                return
            p["taxonomy_reused"] = bool(result and result["status"] == "approved"
                                        and result.get("mechanism_policy") == MECHANISM_POLICY)
            if not p["taxonomy_reused"]:
                result = await reports._start_taxonomy(
                    run_id, taxonomy_budget, user, db, state, model=await _pinned_model(db, p),
                )
            p["taxonomy_id"] = result["id"]
        else:
            row = await db.get(ReportTaxonomyJob, p["taxonomy_id"])
            if row is None:
                raise PipelineStopped("pipeline_changed")
            result = reports._taxonomy_out(row)
            if result["status"] == "queued" or (p.get("retry") and result["status"] == "failed"):
                result = await reports.retry_taxonomy(run_id, row.id, user, db, state,
                                                      taxonomy_budget)
        p.update(done=result["completed_steps"], total=2, retry=None)
        if result["status"] == "failed":
            raise PipelineStopped(result["error"] or "taxonomy_failed")
        if result["status"] in {"complete", "approved"}:
            if not result["categories"]:
                raise PipelineStopped("no_categories")
            if result["status"] != "approved":
                await reports.approve_taxonomy(run_id, result["id"], user, db)
            taxonomy_spent = 0 if p.get("taxonomy_reused") else result["spent_rub"]
            p.update(step="semantic", done=0, total=None, taxonomy_spent=taxonomy_spent)
    elif step == "semantic":
        cap = round(p["cap_rub"] - p.get("taxonomy_spent", allowance) - p.get("recovery_spent", 0), 6)
        if not p.get("semantic_id"):
            prior = await reports.latest_semantic(run_id, user, db)
            if prior and prior["status"] in {"queued", "running"}:
                if prior["status"] == "queued":
                    await reports._enqueue_semantic(state, await db.get(ReportSemanticJob, prior["id"]))
                return
            result = await reports._start_semantic(run_id, reports.SemanticStart(
                cap_rub=cap, taxonomy_id=p["taxonomy_id"],
            ), user, db, state, model=await _pinned_model(db, p))
            p["semantic_id"] = result["id"]
        else:
            row = await db.get(ReportSemanticJob, p["semantic_id"])
            if row is None:
                raise PipelineStopped("pipeline_changed")
            result = reports._semantic_out(row)
            if result["status"] == "queued" or (p.get("retry") and result["status"] == "failed"):
                result = await reports.retry_semantic(run_id, row.id, user, db, state,
                                                      reports.SemanticBudget(cap_rub=cap))
        total = None if result["topics_total"] is None else (result["classify_total"] or 0) + result["topics_total"]
        p.update(done=result["classified"] + result["topics"], total=total, retry=None)
        if result["status"] == "failed":
            raise PipelineStopped(result["error"] or "semantic_failed")
        if result["status"] == "complete":
            p.update(step="complete", snapshot_id=result["snapshot_id"], done=1, total=1)
            job.status = "complete"


async def advance_pipeline(state, run_id: int) -> None:
    async with state.sessions() as tracker, state.sessions() as db:
        job = await tracker.get(ReportPipeline, run_id, with_for_update=True)
        if job is None or job.status != "running":
            return
        p = dict(job.progress)
        user = await db.get(User, job.requested_by) if job.requested_by else None
        try:
            if user is None or not user.active or user.role != "admin":
                raise PipelineStopped("administrator_unavailable")
            await _advance(state, db, job, user, p)
        except HTTPException as exc:
            if exc.status_code == 503:
                # The child rows were committed before enqueue. Retry dispatch on the next tick.
                p["retry"] = "queue_unavailable"
            else:
                job.status = "failed"
                p["error"] = exc.detail if isinstance(exc.detail, str) else "stage_failed"
        except PipelineStopped as exc:
            job.status = "failed"
            p["error"] = str(exc)
        job.progress = p
        await tracker.commit()


async def sweep_pipelines(state) -> None:
    async with state.sessions() as db:
        run_ids = list(await db.scalars(select(ReportPipeline.source_run_id).where(ReportPipeline.status == "running")))
    for run_id in run_ids:
        await state.queue.enqueue_job("advance_report_pipeline_job", run_id,
                                      _job_id=f"report:pipeline:tick:{run_id}", _queue_name=QUEUE)
