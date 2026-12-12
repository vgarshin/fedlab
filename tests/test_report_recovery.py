import io
import json
from types import SimpleNamespace

import fitz
from openpyxl import load_workbook
from sqlalchemy import func, select

from core.db import LlmCall, ModelEntry, ReportRecovery, ReportPreparation, ReportTableScan, ReportPipeline, ReportSemanticJob, Run, Team
from core.manifest import sha256_bytes
from core.report.preparation import prepare_report_source
from core.report.llm_config import DEFAULT_MODEL
from core.report.recovery import run_recovery
from core.report.table_scan import run_table_scan
from core.report.semantic_job import run_semantic_job
from core.report.taxonomy_job import run_taxonomy_job
from tests.test_api import H, login, seeded_client
from worker.report_pipeline import advance_pipeline


def irregular_pdf():
    with fitz.open() as doc:
        for _ in range(2):
            page = doc.new_page(width=600, height=260)
            page.insert_font(fontname="report", fontbuffer=fitz.Font("cjk").buffer)
            for y, line in ((60, "Таблица 1"), (90, "ВТБ"), (115, "Дебетовая карта"),
                            (140, "Нет лимита"), (165, "Условия тарифа"), (190, "user@example.test")):
                page.insert_text((40, y), line, fontname="report", fontsize=10)
        return doc.tobytes()


class FakeProvider:
    def __init__(self):
        self.calls = []
        self.chat = SimpleNamespace(completions=self)

    def with_options(self, **kwargs):
        assert kwargs["max_retries"] == 0
        return self

    def _client(self, provider):
        assert provider == "yandex"
        return self

    def _model_name(self, model):
        return model.model

    async def create(self, **kwargs):
        self.calls.append(kwargs)
        payload = kwargs["messages"][1]["content"]
        assert "user@example.test" not in payload and "[скрыто]" in payload
        fields = {name: {"text": value, "slide": 1}
                  for name, value in (("bank", "ВТБ"), ("product_type", "Дебетовая карта"),
                                      ("problem", "Нет лимита"), ("cause", "Условия тарифа"))}
        bad = {**fields, "cause": {"text": "Выдуманная причина", "slide": 1}}
        response = json.dumps({"rows": [{"table": 1, "fields": fields}, {"table": 1, "fields": bad}]})
        return SimpleNamespace(
            usage=SimpleNamespace(prompt_tokens=100, completion_tokens=40),
            choices=[SimpleNamespace(finish_reason="stop", message=SimpleNamespace(content=response))],
        )


class FakeTaxonomyProvider(FakeProvider):
    async def create(self, **kwargs):
        self.calls.append(kwargs)
        payload = json.loads(kwargs["messages"][1]["content"])
        assert "user@example.test" not in repr(payload)
        record = payload["records"][0]
        assert record["evidence_id"].startswith("e") and record["evidence_id"][1:].isdigit()
        review = bool(payload["categories"])
        category = {"id": "added_test" if review else "initial_test", "name": "Проверка",
                    "aspect": record["aspect"], "definition": "Определение",
                    "example_ids": [record["evidence_id"]]}
        content = '{"invalid":true}' if len(self.calls) == 2 else json.dumps({"categories": [category]})
        return SimpleNamespace(
            usage=SimpleNamespace(prompt_tokens=100, completion_tokens=40),
            choices=[SimpleNamespace(finish_reason="stop", message=SimpleNamespace(content=content))],
        )


class FakeSemanticProvider(FakeProvider):
    rejected_topics = False

    async def create(self, **kwargs):
        self.calls.append(kwargs)
        payload = json.loads(kwargs["messages"][1]["content"])
        assert "user@example.test" not in repr(payload)
        if "records" in payload:
            result = {"assignments": [
                {"evidence_id": record["evidence_id"], "category_ids": [payload["categories"][0]["id"]],
                 "unresolved": False}
                for record in payload["records"]
            ]}
        elif not self.rejected_topics:
            self.rejected_topics = True
            raise RuntimeError("Simulated transient provider failure")
        else:
            result = {"cases": [
                {"id": case["id"], "status": "topics", "topics": [
                    {"topic": "Тема", "field": next(iter(case["fields"])), "quote": next(iter(case["fields"].values()))}
                ]} for case in payload["cases"]
            ]}
        return SimpleNamespace(
            usage=SimpleNamespace(prompt_tokens=100, completion_tokens=40),
            choices=[SimpleNamespace(finish_reason="stop", message=SimpleNamespace(content=json.dumps(result)))],
        )


async def test_recovery_previews_redacted_text_and_isolates_model_usage(tmp_path):
    client, queue = await seeded_client(tmp_path)
    async with client:
        await login(client)
        run_id = (await client.post("/api/runs", json={"name": "Report recovery"}, headers=H)).json()["id"]
        state = client._transport.app.state.fedlab
        pdf = irregular_pdf()
        await state.stores.data.put("worksheet.csv", b"Group,Email address\nExample team,user@example.test\n")
        async with state.sessions() as db:
            run = await db.get(Run, run_id)
            run.source = {"worksheet_key": "worksheet.csv"}
            team = Team(run_id=run_id, slug="sample", name="Example team", file_key="sample.pdf",
                        file_sha256=sha256_bytes(pdf), grade_status="EVALUATED")
            db.add(team)
            db.add(ModelEntry(id=DEFAULT_MODEL, provider="yandex", model="fake", price_in_per_1m=300,
                              price_out_per_1m=500))
            await db.commit()
            team_id = team.id
        await state.stores.data.put("sample.pdf", pdf)
        root = f"/api/reports/runs/{run_id}"
        prep = (await client.post(root + "/preparation", json={"team_ids": [team_id]}, headers=H)).json()
        await prepare_report_source(state.sessions, state.stores.data, run_id, prep["execution_id"])
        scan = (await client.post(root + "/table-scan", headers=H)).json()
        await run_table_scan(state.sessions, state.stores.data, scan["scan_id"])
        selected = {"team_id": team_id, "slide": 1, "table": 1}
        assert (await client.get(root + "/recoverable-slides")).json()[0]["slide"] == 1
        preview = await client.post(root + "/recovery-preview", json=selected, headers=H)
        assert preview.status_code == 200 and preview.headers["cache-control"] == "no-store"
        assert "user@example.test" not in preview.json()["text"]
        assert preview.json()["model_id"] == DEFAULT_MODEL
        assert preview.json()["prompt_version"] == 3
        start = {**selected, "input_hash": preview.json()["input_hash"]}
        original = next(row for row in (await client.get("/api/prompts")).json()
                        if row["name"] == "report_extract")
        prompt = await client.post("/api/prompts", headers=H,
                                   json={"name": original["name"], "text": "Updated recovery prompt for the test"})
        assert prompt.json()["kind"] == "analytics"
        assert (await client.post(f"/api/prompts/{prompt.json()['id']}/publish", headers=H)).status_code == 200
        assert (await client.post(root + "/recoveries", json=start, headers=H)).status_code == 409
        preview = await client.post(root + "/recovery-preview", json=selected, headers=H)
        assert preview.json()["prompt_version"] == 4
        start["input_hash"] = preview.json()["input_hash"]
        result = (await client.post(root + "/recoveries", json=start, headers=H)).json()
        assert result["status"] == "queued"
        assert queue.jobs[-1] == ("recover_report_table_job", (result["id"],))
        changed = await client.put("/api/analytics-model-settings", headers=H, json={"model_id": "m1"})
        assert changed.status_code == 200
        assert not any(p["name"].startswith("report_")
                       for p in (await client.get("/api/playground/options")).json()["prompts"])
        fake = FakeProvider()
        await run_recovery(state.sessions, state.stores.data, fake, result["id"])
        await run_recovery(state.sessions, state.stores.data, fake, result["id"])
        assert len(fake.calls) == 1
        assert fake.calls[0]["messages"][0]["content"] == "Updated recovery prompt for the test"
        completed = (await client.get(root + "/recoveries")).json()[0]
        assert completed["status"] == "complete"
        assert completed["accepted_rows"] == completed["rejected_rows"] == 1
        assert completed["rows"][0]["fields"]["cause"]["text"] == "Условия тарифа"
        assert completed["cost_rub"] == 0.05
        assert (await client.post(root + "/recoveries", json=start, headers=H)).json() == completed
        async with state.sessions() as db:
            assert await db.scalar(select(func.count()).select_from(LlmCall)) == 0
            saved = await db.get(ReportRecovery, result["id"])
            assert saved.result["rows"][0]["fields"]["cause"]["text"] == "Условия тарифа"

        readiness = await client.get(root + "/semantic-readiness")
        assert readiness.status_code == 200
        assert readiness.json()["corpus"]["records"] >= 3
        assert len(readiness.json()["steps"]) == 4
        assert {step["model_id"] for step in readiness.json()["steps"]} == {"m1"}
        assert len(fake.calls) == 1

        taxonomy = FakeTaxonomyProvider()
        url = root + "/taxonomy"
        limited = await client.post(url, json={"cap_rub": 0.01}, headers=H)
        assert limited.status_code == 202, limited.text
        await run_taxonomy_job(state.sessions, taxonomy, limited.json()["id"])
        assert (await client.get(url)).json()["error"] == "budget_limit"
        assert not taxonomy.calls
        kickoff = await client.post(url, json={"cap_rub": 15}, headers=H)
        assert kickoff.status_code == 202, kickoff.text
        job_id = kickoff.json()["id"]
        await run_taxonomy_job(state.sessions, taxonomy, job_id)
        failed = (await client.get(url)).json()
        assert failed["completed_steps"] == 1 and failed["error"] == "invalid_response"
        assert failed["diagnostic"] == "schema_or_evidence"
        retry = await client.post(f"{url}/{job_id}/retry", headers=H)
        assert retry.status_code == 202, retry.text
        await run_taxonomy_job(state.sessions, taxonomy, job_id)
        complete = (await client.get(url)).json()
        assert complete["status"] == "complete" and complete["completed_steps"] == 2
        assert complete["spent_rub"] == 0.15 and len(taxonomy.calls) == 3
        approved = await client.put(f"{url}/{job_id}/approve", headers=H)
        assert approved.json()["status"] == "approved"
        async with state.sessions() as db:
            assert await db.scalar(select(func.count()).select_from(LlmCall)) == 0

        edit_url = f"{url}/{job_id}/revision"
        edited_categories = [{**category, "name": f"Правка {i}"}
                             for i, category in enumerate(approved.json()["categories"])]
        edited_categories.append({"id": "custom_1", "aspect": "cause", "name": "Условия",
                                  "definition": "Причина связана с условиями"})
        wrong_examples = [{**edited_categories[-1], "example_ids": ["unknown"]}]
        assert (await client.post(edit_url, json={"categories": wrong_examples}, headers=H)).status_code == 422
        revision = await client.post(edit_url, json={"categories": edited_categories}, headers=H)
        assert revision.status_code == 201, revision.text
        revised = revision.json()
        assert revised["status"] == "complete" and revised["parent_id"] == job_id
        history = (await client.get(f"{url}/versions")).json()
        assert next(item for item in history if item["id"] == job_id)["categories"] == approved.json()["categories"]
        pending = await client.post(root + "/semantic", json={"taxonomy_id": revised["id"], "cap_rub": 25}, headers=H)
        assert pending.status_code == 409
        job_id = revised["id"]
        assert (await client.put(f"{url}/{job_id}/approve", headers=H)).json()["status"] == "approved"

        other_run = (await client.post("/api/runs", json={"name": "Comparable run"}, headers=H)).json()["id"]
        async with state.sessions() as db:
            db.add_all([ReportPreparation(source_run_id=other_run, execution_id="comparable", status="ready", phase="complete"),
                        ReportTableScan(id="comparable", source_run_id=other_run, source={}, status="complete")])
            await db.commit()
        other_url = f"/api/reports/runs/{other_run}/taxonomy"
        assert any(item["id"] == job_id for item in (await client.get(other_url + "/reusable")).json())
        reuse = await client.post(other_url + "/reuse", json={"source_id": job_id}, headers=H)
        assert reuse.status_code == 201, reuse.text
        copied = reuse.json()
        assert copied["status"] == "complete" and copied["reused_from"]["taxonomy_id"] == job_id
        assert all(not category["example_ids"] for category in copied["categories"])
        assert (await client.post(other_url + "/reuse", json={"source_id": job_id}, headers=H)).json()["id"] == copied["id"]

        semantic_url = root + "/semantic"
        semantic = FakeSemanticProvider()
        start = await client.post(semantic_url, json={"taxonomy_id": job_id, "cap_rub": 0.01}, headers=H)
        assert start.status_code == 202, start.text
        semantic_id = start.json()["id"]
        await run_semantic_job(state.sessions, semantic, semantic_id)
        assert (await client.get(semantic_url)).json()["error"] == "budget_limit"
        assert not semantic.calls
        resume = await client.post(f"{semantic_url}/{semantic_id}/retry", json={"cap_rub": 50}, headers=H)
        assert resume.status_code == 202, resume.text
        await run_semantic_job(state.sessions, semantic, semantic_id)
        incomplete = (await client.get(semantic_url)).json()
        assert incomplete["error"] == "provider_error" and incomplete["classified"] > 0
        assert incomplete["snapshot_id"] is None
        calls_before_retry = len(semantic.calls)
        resume = await client.post(f"{semantic_url}/{semantic_id}/retry", headers=H)
        assert resume.status_code == 202, resume.text
        await run_semantic_job(state.sessions, semantic, semantic_id)
        finished = (await client.get(semantic_url)).json()
        assert finished["status"] == "complete", finished
        assert finished["classified"] == incomplete["classified"] and finished["topics"] > 0
        assert all('"cases"' in call["messages"][1]["content"] for call in semantic.calls[calls_before_retry:])
        snapshot_url = f"/api/reports/snapshots/{finished['snapshot_id']}"
        report = await client.get(snapshot_url)
        assert report.status_code == 200
        assert report.json()["source"]["pilot_team_ids"] == [team_id]
        assert report.json()["source"]["taxonomy_job_id"] == job_id
        assert report.json()["source"]["classification_mode"] == "semantic"
        assert any(case["status"] == "topics" for case in report.json()["unresolved_topics"]["cases"])
        xlsx = await client.get(f"{snapshot_url}/download/xlsx")
        assert xlsx.status_code == 200
        topics_sheet = load_workbook(io.BytesIO(xlsx.content))["Неструктурированные темы"]
        assert topics_sheet["F2"].alignment.wrap_text
        assert all(index == 1 for index in topics_sheet.row_dimensions)
        assert (await client.get(f"{snapshot_url}/download/docx")).status_code == 200
        async with state.sessions() as db:
            assert await db.scalar(select(func.count()).select_from(LlmCall)) == 0

        selected["slide"] = 2
        preview = await client.post(root + "/recovery-preview", json=selected, headers=H)
        batch_url = root + "/recovery-batches"
        pending_entry = {**selected, "input_hash": preview.json()["input_hash"]}
        completed_entry = {**selected, "slide": 1, "input_hash": completed["input_hash"]}
        selections = [completed_entry, pending_entry]
        assert preview.json()["reservation_rub"] > 0.01
        before = len(queue.jobs)
        insufficient = await client.post(batch_url, json={"selections": selections, "cap_rub": 0.01}, headers=H)
        assert insufficient.status_code == 409
        assert (await client.get(batch_url)).json() is None
        assert len(queue.jobs) == before
        request = {"selections": selections, "cap_rub": 25}
        accepted = await client.post(batch_url, json=request, headers=H)
        assert accepted.status_code == 202, accepted.text
        batch = accepted.json()
        assert batch["accounted_rub"] == preview.json()["reservation_rub"]
        reused, pending = batch["entries"]
        assert reused["status"] == "complete" and reused["reused"]
        assert pending["status"] == "queued" and not pending["reused"]
        repeated = await client.post(batch_url, json=request, headers=H)
        assert repeated.json()["id"] == batch["id"]
        assert (await client.post(f"{batch_url}/{batch['id']}/resume", headers=H)).status_code == 202
        assert (await client.post(root + "/preparation", headers=H)).status_code == 409
        assert all(job == ("recover_report_table_job", (pending["id"],)) for job in queue.jobs[before:])
        await state.stores.data.put("sample.pdf", b"replaced after preview")
        await run_recovery(state.sessions, state.stores.data, fake, pending["id"])
        final_batch = (await client.get(batch_url)).json()
        assert final_batch["accounted_rub"] == 0
        assert final_batch["entries"][1]["error"] == "source_changed"
        rejected = (await client.get(root + "/recoveries")).json()[0]
        assert rejected["status"] == "failed" and rejected["error"] == "source_changed"
        assert len(fake.calls) == 1


        pipeline_url = root + "/pipeline"
        above_cap = await client.post(pipeline_url, json={"cap_rub": 1501}, headers=H)
        assert above_cap.status_code == 422
        queued = await client.post(pipeline_url, json={"cap_rub": 1000}, headers=H)
        assert queued.status_code == 202
        changed = await client.put("/api/analytics-model-settings", headers=H, json={"model_id": DEFAULT_MODEL})
        assert changed.status_code == 200
        repeat = await client.post(pipeline_url, json={"cap_rub": 70}, headers=H)
        assert repeat.json()["id"] == queued.json()["id"] and repeat.json()["cap_rub"] == 1000
        # The worker advances independently of any browser polling.
        await state.stores.data.put("sample.pdf", pdf)
        pipeline_provider = FakeSemanticProvider()
        cursor = len(queue.jobs)

        async def run_worker_ticks():
            nonlocal cursor
            for _ in range(10):
                await advance_pipeline(state, run_id)
                for name, args in queue.jobs[cursor:]:
                    if name == "report_semantic_job":
                        await run_semantic_job(state.sessions, pipeline_provider, *args)
                        live = (await client.get(pipeline_url)).json()
                        semantic = (await client.get(semantic_url)).json()
                        assert live["step"] == "semantic"
                        assert live["done"] == semantic["classified"] + semantic["topics"] > 0
                        assert live["total"] == semantic["classify_total"] + (semantic["topics_total"] or 0)
                cursor = len(queue.jobs)

        await run_worker_ticks()
        paused = (await client.get(pipeline_url)).json()
        assert paused["status"] == "failed" and paused["step"] == "semantic"
        calls_before_resume = len(pipeline_provider.calls)
        resumed = await client.post(pipeline_url + "/resume", headers=H)
        assert resumed.status_code == 202 and resumed.json()["id"] == queued.json()["id"]
        await run_worker_ticks()
        outcome = (await client.get(pipeline_url)).json()
        assert outcome["status"] == "complete", outcome
        assert outcome["snapshot_id"] and outcome["skipped"] == 0
        async with state.sessions() as db:
            pipeline_row = await db.get(ReportPipeline, run_id)
            semantic_row = await db.get(ReportSemanticJob, pipeline_row.progress["semantic_id"])
            assert semantic_row.inputs["cap_rub"] == 1000
            assert pipeline_row.progress["model"]["id"] == "m1"
            assert {config["model"]["id"] for config in semantic_row.inputs["configs"].values()} == {"m1"}
        assert all('"cases"' in call["messages"][1]["content"] for call in pipeline_provider.calls[calls_before_resume:])
