from datetime import timedelta

from core.db import ReportPreparation, Run, Team, now
from core.manifest import sha256_bytes
from core.report.preparation import STALE_AFTER, prepare_report_source
from tests.test_api import H, login, seeded_client


async def test_report_preparation_pins_source_and_leaves_grading_unchanged(tmp_path):
    client, queue = await seeded_client(tmp_path)
    async with client:
        await login(client)
        run_id = (await client.post("/api/runs", json={"name": "Report preparation"}, headers=H)).json()["id"]
        state = client._transport.app.state.fedlab
        worksheet = b"Group,Email address\nTeam,member@example.com\n"
        await state.stores.data.put("worksheet.csv", worksheet)
        async with state.sessions() as db:
            run = await db.get(Run, run_id)
            run.source = {"worksheet_key": "worksheet.csv"}
            db.add_all([
                Team(run_id=run_id, slug="evaluated", name="Team", file_key="tested.pdf", file_sha256="a" * 64,
                     grade_status="EVALUATED", grade_total=80),
                Team(run_id=run_id, slug="unreadable", name="Other", file_key="other.pdf", file_sha256="b" * 64,
                     precheck_code="NOT_MACHINE_READABLE", grade_status="DISQUALIFIED"),
            ])
            await db.commit()
        url = f"/api/reports/runs/{run_id}/preparation"
        assert (await client.get(url)).json() is None
        queued = (await client.post(url, headers=H)).json()
        assert queued["status"] == "queued"
        execution = queued["execution_id"]
        assert (await client.post(url, headers=H)).json()["execution_id"] == execution
        assert all(job == ("prepare_report_job", (run_id, execution)) for job in queue.jobs)
        await prepare_report_source(state.sessions, state.stores.data, run_id, execution)
        await prepare_report_source(state.sessions, state.stores.data, run_id, execution)
        status = (await client.get(url)).json()
        assert status["status"] == "ready" and status["works"] == 2
        assert status["eligibility"]["eligible"] == status["eligibility"]["unreadable"] == 1
        assert status["eligible_with_hash"] == 1 and status["worksheet_available"]
        assert "worksheet.csv" not in str(status) and "tested.pdf" not in str(status)
        async with state.sessions() as db:
            report = await db.get(ReportPreparation, run_id)
            assert report.manifest["worksheet"]["sha256"] == sha256_bytes(worksheet)
            assert report.manifest["works"][0]["sha256"] == "a" * 64
            team = await db.get(Team, report.manifest["works"][0]["team_id"])
            assert team.grade_status == "EVALUATED" and team.grade_total == 80
            report.status = "preparing"
            report.updated_at = now() - STALE_AFTER - timedelta(seconds=1)
            await db.commit()
        assert (await client.get(url)).json()["error"] == "interrupted"
        restarted = (await client.post(url, headers=H)).json()
        assert restarted["status"] == "queued" and restarted["execution_id"] != execution
        await prepare_report_source(state.sessions, state.stores.data, run_id, execution)
        assert (await client.get(url)).json()["execution_id"] == restarted["execution_id"]
        await prepare_report_source(state.sessions, state.stores.data, run_id, restarted["execution_id"])
        assert (await client.post(url, json={"team_ids": [999999]}, headers=H)).status_code == 422
        scoped = await client.post(url, json={"team_ids": [team.id]}, headers=H)
        assert scoped.status_code == 202
        assert (await client.post(url, json={"team_ids": None}, headers=H)).status_code == 409
        await prepare_report_source(state.sessions, state.stores.data, run_id, scoped.json()["execution_id"])
        status = (await client.get(url)).json()
        assert status["pilot_team_ids"] == [team.id] and status["works"] == 1
        assert status["eligibility"]["unreadable"] == 0
