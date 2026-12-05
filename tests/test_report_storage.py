import io
import json

from docx import Document
from openpyxl import load_workbook

from core.manifest import hash_obj
from core.report.metrics import calculate_table_metrics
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


async def test_snapshot_storage_is_idempotent_and_exports_are_admin_only(tmp_path):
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
        tampered = {**value, "status": "published"}
        assert (await client.post(base, files={"file": ("snapshot.json", json.dumps(tampered))},
                                  data={"name": "Пилот"}, headers=H)).status_code == 422
        xlsx = await client.get(url + "/download/xlsx")
        assert xlsx.status_code == 200
        assert dict(load_workbook(io.BytesIO(xlsx.content))["Сводка"].values)["Идентификатор снимка"] == value["snapshot_id"]
        docx = await client.get(url + "/download/docx")
        assert docx.status_code == 200
        assert Document(io.BytesIO(docx.content)).paragraphs[0].text == "Пилотный аналитический отчёт"
        assert (await client.post("/api/users", json={"email": "viewer@example.com", "role": "viewer"},
                                  headers=H)).status_code == 201
        client.cookies.clear()
        await login(client, "viewer@example.com")
        for path in (base, url, url + "/download/docx"):
            assert (await client.get(path)).status_code == 403
