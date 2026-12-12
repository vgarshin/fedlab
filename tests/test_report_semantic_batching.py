import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

from core.report import semantic_job
from core.report.extraction import CitedValue, ExtractedRow
from core.report.semantic_job import MAX_INPUT, _input_size, _provider_batches
from core.report.snapshot import WorkRow
from core.report.taxonomy import Category, Taxonomy


def test_semantic_batches_keep_long_evidence_and_respect_utf8_byte_limit():
    medium = {"text": "а" * 450}
    large = {"text": "б" * 8000}
    too_large = {"text": "в" * MAX_INPUT}
    body = dict_records

    batches = list(_provider_batches([medium, large, large, too_large, medium], "Промпт", body))

    assert batches == [[medium, large], [large, medium]]
    assert all(_input_size("Промпт", json.dumps(body(batch), ensure_ascii=False)) <= MAX_INPUT for batch in batches)


def dict_records(records):
    return {"records": records}


async def test_invalid_classification_batch_is_split_and_checkpointed(monkeypatch):
    rows = {
        key: WorkRow("work", ExtractedRow(table=1, fields={"problem": CitedValue(text=key, slide=1)}))
        for key in ("first", "second")
    }
    taxonomy = Taxonomy(categories=(Category(
        id="one", aspect="problem", name="Category", definition="Definition", example_ids=(),
    ),))
    job = SimpleNamespace(inputs={"configs": {semantic_job.CLASSIFY: {"prompt": "Prompt"}}}, progress={})
    db = SimpleNamespace(commit=AsyncMock())
    batches = []

    async def call(db, job, gateway, stage, request):
        records = request["records"]
        batches.append(len(records))
        if len(records) > 1:
            return "{}"
        return json.dumps({"assignments": [
            {"evidence_id": record["evidence_id"], "category_ids": ["one"], "unresolved": False}
            for record in records
        ]})

    monkeypatch.setattr(semantic_job, "_call", call)
    result = await semantic_job._classify(db, job, None, taxonomy, rows)

    assert batches == [2, 1, 1]
    assert len(result) == len(job.progress["assignments"]) == db.commit.await_count == 2
    assert all(item.category_ids == ("one",) for item in result)


async def test_invalid_topic_is_retried_and_then_left_unassessed(monkeypatch):
    from core.report.unresolved import TopicCase

    cases = [TopicCase(key, "ideas", "mechanisms", key, {"uniqueness": "Проверено"}, {"uniqueness": 2})
             for key in ("first", "second")]
    monkeypatch.setattr(semantic_job, "topic_cases", lambda *args, **kwargs: cases)
    job = SimpleNamespace(inputs={"configs": {semantic_job.TOPICS: {"prompt": "Prompt"}}}, progress={})
    db = SimpleNamespace(commit=AsyncMock())
    attempts = []

    async def call(db, job, gateway, stage, request):
        ids = [case["id"] for case in request["cases"]]
        attempts.append((ids, "format_check" in request))
        if "first" in ids:
            return "{}"
        return json.dumps({"cases": [{"id": "second", "status": "unclear", "topics": []}]})

    monkeypatch.setattr(semantic_job, "_call", call)
    diagnostics = await semantic_job._topics(db, job, None, {"table_metrics": {}}, {})
    assert attempts == [(["first", "second"], False), (["first"], False),
                        (["first"], True), (["second"], False)]
    assert [item["status"] for item in diagnostics] == ["not_assessed", "unclear"]
    assert job.progress["topic_format_failures"] == ["first"]
    await semantic_job._topics(db, job, None, {"table_metrics": {}}, {})
    assert len(attempts) == 4
