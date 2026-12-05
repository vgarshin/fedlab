import fitz

from core.db import ReportPipeline, Run, Team
from core.manifest import sha256_bytes
from core.report.preparation import prepare_report_source
from core.report.table_scan import run_table_scan, scan_pdf
from tests.test_api import H, login, seeded_client


def table_pdf() -> bytes:
    with fitz.open() as doc:
        page = doc.new_page(width=600, height=180)
        page.insert_font(fontname="report", fontbuffer=fitz.Font("cjk").buffer)
        for left, right in zip((20, 150, 280, 410), (150, 280, 410, 560), strict=True):
            for top in (54, 79, 104, 129):
                page.draw_rect((left, top, right, top + 25), color=(0, 0, 0))
        header = ("Банк", "Тип продукта", "Проблема", "Причина")
        for y, row in ((70, header), (95, header), (120, header),
                       (145, ("ВТБ", "Карта", "Нет лимита", "Условия тарифа"))):
            for x, value in zip((25, 155, 285, 415), row, strict=True):
                page.insert_text((x, y), value, fontname="report", fontsize=9)
        return doc.tobytes()


def test_pdf_grid_resolves_candidates_and_skips_repeated_headings():
    result = scan_pdf(table_pdf(), 7)
    assert result["slides"] == [{"slide": 1, "candidate_tables": [1], "structured_tables": [1]}]
    assert len(result["rows"]) == 1
    assert result["rows"][0]["fields"]["problem"] == "Нет лимита"


async def test_report_scan_checks_hash_and_retries_only_failed_works(tmp_path):
    client, queue = await seeded_client(tmp_path)
    async with client:
        await login(client)
        run_id = (await client.post("/api/runs", json={"name": "Scan"}, headers=H)).json()["id"]
        state = client._transport.app.state.fedlab
        pdf = table_pdf()
        async with state.sessions() as db:
            assert await db.get(Run, run_id)
            for slug in ("matching", "changed"):
                db.add(Team(run_id=run_id, slug=slug, name=slug, file_key=slug, file_sha256=sha256_bytes(pdf),
                            grade_status="EVALUATED"))
            await db.commit()
        await state.stores.data.put("matching", pdf)
        await state.stores.data.put("changed", b"changed")
        base = f"/api/reports/runs/{run_id}"
        scan_url = base + "/table-scan"
        assert (await client.post(scan_url, headers=H)).status_code == 409
        source = (await client.post(base + "/preparation", headers=H)).json()
        await prepare_report_source(state.sessions, state.stores.data, run_id, source["execution_id"])
        assert (await client.get(scan_url)).json() is None
        queued = (await client.post(scan_url, headers=H)).json()
        assert queued["status"] == "queued" and queued["total"] == 2
        assert queue.jobs[-1] == ("scan_report_tables_job", (queued["scan_id"],))
        assert (await client.post(base + "/preparation", headers=H)).status_code == 409
        pipeline_url = base + "/pipeline"
        assert (await client.post(pipeline_url, json={"cap_rub": 10}, headers=H)).status_code == 202
        async with state.sessions() as db:
            pipeline = await db.get(ReportPipeline, run_id)
            pipeline.progress = {**pipeline.progress, "step": "scan", "scan_id": queued["scan_id"],
                                 "done": 0, "total": 2}
            await db.commit()
        await run_table_scan(state.sessions, state.stores.data, queued["scan_id"])
        # The coordinator has not run since the scanner wrote its per-work results.
        progress = (await client.get(pipeline_url)).json()
        assert (progress["step"], progress["done"], progress["total"]) == ("scan", 2, 2)
        result = (await client.get(scan_url)).json()
        assert result["status"] == "complete" and result["processed"] == 2
        assert result["successful"] == result["candidate_rows"] == 1
        assert result["failures"] == {"source_changed": 1}
        # A retry checks the failed work and retains the already-verified result.
        await state.stores.data.put("matching", b"changed after successful extraction")
        await state.stores.data.put("changed", pdf)
        assert (await client.post(scan_url, headers=H)).json()["status"] == "queued"
        await run_table_scan(state.sessions, state.stores.data, queued["scan_id"])
        result = (await client.get(scan_url)).json()
        assert result["successful"] == result["candidate_rows"] == 2
        assert result["failures"] == {}
        command = base + "/draft"
        saved = await client.post(command, headers=H)
        assert saved.status_code == 201
        repeat = await client.post(command, headers=H)
        assert repeat.json() == saved.json()
        snapshot = (await client.get("/api/reports/snapshots/" + saved.json()["id"])).json()
        assert snapshot["source"]["evidence_rows"] == 2
        assert snapshot["source"]["classification_mode"] == "exact_aliases"
        assert snapshot["participation"]["works"] == 2
