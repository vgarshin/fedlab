import io
import json

from docx import Document
from openpyxl import load_workbook

from core.db import ReportSemanticJob, ReportTableScan
from core.manifest import hash_obj
from core.report.export import export_xlsx
from core.report.metrics import BenchmarkRow, WorkCoverage, calculate_table_metrics
from core.report.results import viewer_results
from tests.test_api import H, login, seeded_client


def snapshot():
    payload = {
        "schema_version": 1, "status": "draft",
        "source": {"run_id": 12, "evidence_works": 0, "evidence_rows": 0,
                   "holdout_exact": 0, "holdout_total": 0},
        "participation": {"teams": 0, "works": 0, "university_labels": [], "regions": [],
                          "federal_districts": [], "coverage": {"distinct_linked_students": 0,
                                                               "students_with_office_region": 0}},
        "classification": {"expected": 0, "unresolved": 0},
        "taxonomy": {"categories": []},
        "table_metrics": calculate_table_metrics([], [], [], []),
    }
    return {**payload, "snapshot_id": hash_obj(payload)}


def test_coverage_export_reconciles_works_unique_rows_and_category_assignments():
    value = snapshot()
    value["source"].update(classification_mode="semantic", evidence_works=1, evidence_rows=2)
    value["participation"]["works"] = 4
    statuses = ("partial", "unreadable", "invalid", "not_reviewed")
    works = [WorkCoverage(status, status, status, status) for status in statuses]
    rows = [BenchmarkRow("matched", "partial", problems=("fees", "access")), BenchmarkRow("blank", "partial")]
    value["table_metrics"] = calculate_table_metrics(works, rows, [], [])
    value["table_metrics"]["benchmark"]["problems"]["unmatched_source"] = {
        "missing": 1, "protected": 0, "with_text": 0,
    }
    value["taxonomy"]["categories"] = [{"id": key, "name": key} for key in ("fees", "access")]
    value["evidence_coverage"] = {"deferred_recovery_candidates": 0, "tables": {"benchmark": {
        "works_total": 4, "works_by_status": dict.fromkeys(statuses, 1) | {"missing": 0, "complete": 0},
        "rows": 2, "excluded": 0, "fields": {"problem": {"missing": 1, "protected": 0}},
    }}}
    for payload in (value, viewer_results(value)):
        file = io.BytesIO()
        export_xlsx(payload, file)
        workbook = load_workbook(file)
        assert list(workbook["Охват извлечения"].values)[1][1:8] == (4, 1, 3, 1, 1, 1, 2)
        assert list(workbook["Охват полей"].values)[1][2:] == (2, 1, 0, 1)
        coverage = {row[0]: row[1:] for row in workbook["Охват показателей"].values}
        assert coverage["Таблица 1 · Сравнение банков / Проблемы"] == (2, 1, 1, 2, 1, 0, 0)


async def test_snapshot_storage_and_role_scoped_exports(tmp_path):
    client, _ = await seeded_client(tmp_path)
    async with client:
        base = "/api/reports/snapshots"
        await login(client)
        value = snapshot()
        files = {"file": ("snapshot.json", json.dumps(value))}
        saved = await client.post(base, files=files, data={"name": "Пилот"}, headers=H)
        assert saved.status_code == 201
        duplicate = await client.post(base, files=files, data={"name": "Другое название"}, headers=H)
        assert duplicate.json() == saved.json()
        assert (await client.get(base)).json() == [saved.json()]
        url = base + "/" + value["snapshot_id"]
        assert (await client.get(url)).json() == value
        covered = (await client.get(url + "?include_row_coverage=true")).json()
        coverage = covered.pop("row_match_coverage")
        assert coverage["overall"] == {"rows": 0, "matched": 0, "unmatched": 0}
        assert coverage["works"] == {"total": 0, "matched": 0, "unmatched": 0}
        assert covered == value
        tampered = {**value, "status": "published"}
        assert (await client.post(base, files={"file": ("snapshot.json", json.dumps(tampered))},
                                  data={"name": "Пилот"}, headers=H)).status_code == 422
        xlsx = await client.get(url + "/download/xlsx")
        assert xlsx.status_code == 200
        workbook = load_workbook(io.BytesIO(xlsx.content))
        assert dict(workbook["Сводка"].values)["Идентификатор снимка"] == value["snapshot_id"]
        assert next(workbook["Минимальный охват"].values)[:2] == ("Группа", "Всего строк")
        assert list(workbook["КПЭ охвата"].values)[1][:3] == ("Работы с хотя бы одним попаданием", 0, 0)
        docx = await client.get(url + "/download/docx")
        assert docx.status_code == 200
        assert Document(io.BytesIO(docx.content)).paragraphs[0].text == "Пилотный аналитический отчёт"
        state = client._transport.app.state.fedlab
        async with state.sessions() as db:
            for run_id in (12, 13):
                db.add(ReportTableScan(id=f"scan-{run_id}", source_run_id=run_id, source={}, status="complete"))
            await db.commit()

        async def save_semantic(name, state_of_job, **source):
            payload = {key: item for key, item in value.items() if key != "snapshot_id"}
            payload["source"] = {**value["source"], "classification_mode": "semantic",
                                 "taxonomy_job_id": "private-taxonomy", **source}
            payload["evidence_links"] = [{"row_id": "private-row", "team_id": 42, "slide": 1}]
            payload["snapshot_id"] = hash_obj(payload)
            uploaded = await client.post(base, files={"file": ("snapshot.json", json.dumps(payload))},
                                         data={"name": name}, headers=H)
            assert uploaded.status_code == 201
            async with state.sessions() as db:
                db.add(ReportSemanticJob(id=name, scan_id=f'scan-{payload["source"]["run_id"]}', status=state_of_job, inputs={},
                                         progress={"snapshot_id": payload["snapshot_id"]}))
                await db.commit()
            return uploaded.json()

        previous = await save_semantic("Предыдущий", "complete", roster_version="previous")
        ready = await save_semantic("Готовый", "complete")
        other = await save_semantic("Другой запуск", "complete", run_id=13)
        pilot = await save_semantic("Пилотный", "complete", pilot_team_ids=[42])
        partial = await save_semantic("Частичный", "failed", roster_version="partial")
        ready_url = base + "/" + ready["id"]
        assert (await client.get(base + "?latest=true")).json() == [other, ready]
        assert "evidence_links" in (await client.get(ready_url)).json()
        assert (await client.post("/api/users", json={"email": "viewer@example.com", "role": "viewer"},
                                  headers=H)).status_code == 201
        key = (await client.post("/api/meta/keys", json={"name": "Viewer", "role": "viewer"}, headers=H)).json()["key"]
        assert (await client.get(ready_url, headers={"X-API-Key": key})).status_code == 403
        client.cookies.clear()
        assert (await client.get(ready_url)).status_code == 401
        await login(client, "viewer@example.com")
        assert (await client.get(base)).json() == [other, ready, previous]
        assert (await client.get(base + "?latest=true")).json() == [other, ready]
        for hidden in (url, base + "/" + pilot["id"], base + "/" + partial["id"]):
            assert (await client.get(hidden)).status_code == 404
            assert (await client.get(hidden + "/download/docx")).status_code == 404
        visible = (await client.get(ready_url)).json()
        assert visible["status"] == "results"
        assert "evidence_links" not in visible
        assert "taxonomy_job_id" not in visible["source"]
        assert visible["row_match_coverage"]["overall"] == {"rows": 0, "matched": 0, "unmatched": 0}
        metric = visible["table_metrics"]["benchmark"]["product_types"]
        assert metric["unresolved_count"] == 0 and "unresolved_row_ids" not in metric
        viewer_xlsx = await client.get(ready_url + "/download/xlsx")
        assert viewer_xlsx.status_code == 200
        viewer_workbook = load_workbook(io.BytesIO(viewer_xlsx.content))
        assert "Неструктурированные темы" not in viewer_workbook.sheetnames
        assert "Минимальный охват" in viewer_workbook.sheetnames
        assert list(viewer_workbook["КПЭ охвата"].values) == list(workbook["КПЭ охвата"].values)
        viewer_docx = await client.get(ready_url + "/download/docx")
        assert viewer_docx.status_code == 200
        doc = Document(io.BytesIO(viewer_docx.content))
        assert doc.paragraphs[1].text.startswith("Готовый отчёт")
        assert doc.tables[0].rows[1].cells[0].text == "Работы с хотя бы одним попаданием"
        pipeline = "/api/reports/runs/12/pipeline"
        assert (await client.get(pipeline)).status_code == 403
        assert (await client.post(pipeline, json={"cap_rub": 10}, headers=H)).status_code == 403
        assert (await client.post(base, files=files, data={"name": "Пилот"}, headers=H)).status_code == 403
