"""Dedicated queue for Report jobs. It does not run grading jobs."""

from arq import cron, func

from api.deps import AppState

from core.config import get_secrets, get_settings
from core.db import db_url, make_session_factory
from core.llm import Gateway
from core.report.preparation import QUEUE, TIMEOUT_SECONDS, prepare_report_source
from core.report.recovery import RECOVERY_TIMEOUT_SECONDS, run_recovery
from core.report.semantic_job import TIMEOUT as SEMANTIC_TIMEOUT, run_semantic_job
from core.report.table_scan import SCAN_TIMEOUT_SECONDS, run_table_scan
from core.report.taxonomy_job import TIMEOUT as TAXONOMY_TIMEOUT, run_taxonomy_job
from core.stores import make_stores
from worker.main import _redis_settings
from worker.report_pipeline import advance_pipeline, sweep_pipelines


async def startup(ctx: dict) -> None:
    settings, secrets = get_settings(), get_secrets()
    ctx["sessions"], ctx["engine"] = make_session_factory(db_url(settings, secrets))
    stores = make_stores(settings, secrets)
    ctx["data"] = stores.data
    ctx["pipeline_state"] = AppState(settings, secrets, ctx["sessions"], stores, ctx["redis"], None, None)
    ctx["gateway"] = Gateway(settings, secrets, ctx["sessions"], ctx["data"])


async def shutdown(ctx: dict) -> None:
    for client in ctx["gateway"]._clients.values():
        await client.close()
    await ctx["engine"].dispose()


async def prepare_report_job(ctx: dict, run_id: int, execution_id: str) -> None:
    await prepare_report_source(ctx["sessions"], ctx["data"], run_id, execution_id)


async def scan_report_tables_job(ctx: dict, scan_id: str) -> None:
    await run_table_scan(ctx["sessions"], ctx["data"], scan_id)


async def recover_report_table_job(ctx: dict, recovery_id: str) -> None:
    await run_recovery(ctx["sessions"], ctx["data"], ctx["gateway"], recovery_id)


async def report_taxonomy_job(ctx: dict, job_id: str) -> None:
    await run_taxonomy_job(ctx["sessions"], ctx["gateway"], job_id)


async def report_semantic_job(ctx: dict, job_id: str) -> None:
    await run_semantic_job(ctx["sessions"], ctx["gateway"], job_id)


async def advance_report_pipeline_job(ctx: dict, run_id: int) -> None:
    await advance_pipeline(ctx["pipeline_state"], run_id)


async def sweep_report_pipelines_job(ctx: dict) -> None:
    await sweep_pipelines(ctx["pipeline_state"])


class ReportWorkerSettings:
    functions = [prepare_report_job, advance_report_pipeline_job, func(scan_report_tables_job, timeout=SCAN_TIMEOUT_SECONDS),
                 func(recover_report_table_job, timeout=RECOVERY_TIMEOUT_SECONDS),
                 func(report_taxonomy_job, timeout=TAXONOMY_TIMEOUT),
                 func(report_semantic_job, timeout=SEMANTIC_TIMEOUT)]
    cron_jobs = [cron(sweep_report_pipelines_job, second={0, 10, 20, 30, 40, 50}, run_at_startup=True)]
    queue_name = QUEUE
    on_startup = startup
    on_shutdown = shutdown
    redis_settings = _redis_settings()
    max_jobs = 1
    max_tries = 1
    job_timeout = TIMEOUT_SECONDS
    keep_result = 0
