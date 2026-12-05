"""Read-only grading source inventory for the Report worker."""

from __future__ import annotations

import asyncio
import re
from datetime import timedelta

from sqlalchemy import select, update

from core.db import ReportPreparation, Run, Team, now
from core.manifest import hash_obj, sha256_bytes
from core.report.cohort import eligibility_counts, table_eligibility

QUEUE = "fedlab:report"
TIMEOUT_SECONDS = 60
STALE_AFTER = timedelta(seconds=TIMEOUT_SECONDS * 2)
_SHA256 = re.compile(r"^[0-9a-f]{64}$")


async def _advance(sessions, execution_id: str, expected: str, **values) -> bool:
    async with sessions() as db:
        result = await db.execute(update(ReportPreparation).where(
            ReportPreparation.execution_id == execution_id, ReportPreparation.status == expected,
        ).values(updated_at=now(), **values))
        await db.commit()
        return result.rowcount == 1


async def prepare_report_source(sessions, data, run_id: int, execution_id: str) -> None:
    if not await _advance(sessions, execution_id, "queued", status="preparing", phase="inventory"):
        return
    try:
        # A single statement reads the worksheet pointer and inventory at the same DB snapshot.
        async with sessions() as db:
            prep = await db.get(ReportPreparation, run_id)
            team_ids = (prep.manifest or {}).get("pilot_team_ids") if prep else None
            team_scope = (Team.run_id == Run.id) & (Team.file_key != "")
            if team_ids:
                team_scope = team_scope & Team.id.in_(team_ids)
            rows = (await db.execute(select(
                Run.source, Team.id, Team.name, Team.file_key, Team.file_sha256, Team.is_pdf,
                Team.precheck_code, Team.grade_status,
            ).outerjoin(Team, team_scope)
              .where(Run.id == run_id).order_by(Team.id))).all()
        if not rows:
            await _advance(sessions, execution_id, "preparing", status="failed", error="source_run_missing")
            return
        works = []
        for row in rows:
            if row.id is None:
                continue
            sha256 = row.file_sha256.casefold()
            works.append({
                "team_id": row.id, "team_name": row.name, "file_key": row.file_key,
                "sha256": sha256 if _SHA256.fullmatch(sha256) else None,
                "eligibility": table_eligibility(row.is_pdf, row.precheck_code, row.grade_status),
            })
        if team_ids and len(works) != len(team_ids):
            await _advance(sessions, execution_id, "preparing", status="failed", error="pilot_works_missing")
            return
        if not await _advance(sessions, execution_id, "preparing", phase="worksheet"):
            return
        worksheet_key = (rows[0].source or {}).get("worksheet_key")
        worksheet = await data.get(worksheet_key) if worksheet_key else None
        manifest = {
            "schema_version": 1,
            "source_run_id": run_id,
            "works": works,
            "worksheet": {
                "key": worksheet_key, "sha256": sha256_bytes(worksheet) if worksheet is not None else None,
            },
            "eligibility": eligibility_counts([work["eligibility"] for work in works]),
            "eligible_with_hash": sum(work["eligibility"] == "eligible" and work["sha256"] is not None for work in works),
        }
        if team_ids:
            manifest["pilot_team_ids"] = team_ids
        # The terminal state and manifest are committed together.
        await _advance(sessions, execution_id, "preparing", status="ready", phase="complete",
                       manifest={**manifest, "fingerprint": hash_obj(manifest)})
    except asyncio.CancelledError:
        await _advance(sessions, execution_id, "preparing", status="failed", error="interrupted")
        raise
    except Exception:
        await _advance(sessions, execution_id, "preparing", status="failed", error="source_read_failed")
        raise
