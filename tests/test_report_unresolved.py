import pytest

from core.report.metrics import BenchmarkRow, WorkCoverage, calculate_table_metrics
from core.report.unresolved import (
    TopicCase, TopicDecision, topic_diagnostics, unresolved_coverage, validate_topic_response, with_topic_diagnostics,
)

CASE = TopicCase("u1", "benchmark", "problems", "row", {"problem": "Нет лимита\nрасходов"}, {"problem": 4})


def test_topic_report_grounds_primary_topic_and_keeps_slide():
    result = TopicDecision(id="u1", status="topics", topics=[
        {"topic": "Контроль расходов", "field": "problem", "quote": "лимита расходов"},
    ])
    diagnostic = topic_diagnostics([CASE], {"u1": result})[0]
    assert diagnostic["topics"][0]["slide"] == 4
    assert diagnostic["row_id"] == "row"


def test_topic_report_rejects_an_invented_quote():
    result = TopicDecision(id="u1", status="topics", topics=[
        {"topic": "Контроль расходов", "field": "problem", "quote": "выдуманный текст"},
    ])
    with pytest.raises(ValueError, match="outside its source"):
        topic_diagnostics([CASE], {"u1": result})


def test_topic_report_distinguishes_missing_source_and_unassessed_text():
    missing = TopicCase("u2", "benchmark", "problems", "other", {}, {})
    assert [x["status"] for x in topic_diagnostics([CASE, missing], {})] == ["not_assessed", "missing_source"]


def test_topic_response_requires_all_cases_and_leaves_metrics_intact():
    with pytest.raises(ValueError, match="missing, duplicate"):
        validate_topic_response('{"cases":[]}', [CASE])

    decisions = validate_topic_response('{"cases":[{"id":"u1","status":"unclear","topics":[]}]}', [CASE])
    snapshot = {"snapshot_id": "base", "table_metrics": {"denominator": 22}}
    amended = with_topic_diagnostics(snapshot, topic_diagnostics([CASE], decisions), model="model")
    assert amended["table_metrics"] == snapshot["table_metrics"]
    assert amended["snapshot_id"] != snapshot["snapshot_id"]


def test_diagnostic_coverage_reconciles_distinct_works_rows_and_pairs():
    rows = [BenchmarkRow("row", "work"), BenchmarkRow("other", "work")]
    causes = TopicCase("u2", "benchmark", "causes", "row", {}, {})
    other = TopicCase("u3", "benchmark", "problems", "other", {}, {})
    proposed = TopicDecision(id="u1", status="topics", topics=[
        {"topic": "Контроль расходов", "field": "problem", "quote": "лимита расходов"},
    ])
    payload = {
        "snapshot_id": "base", "source": {"evidence_rows": 2}, "participation": {"works": 4},
        "table_metrics": calculate_table_metrics([WorkCoverage("work", "partial", "missing", "missing")], rows, [], []),
        "evidence_links": [{"row_id": "row", "team_id": 45}],
    }
    amended = with_topic_diagnostics(payload, topic_diagnostics([CASE, causes, other], {"u1": proposed}), model="model")
    assert unresolved_coverage(amended) == {
        "works": {"count": 1, "total": 4},
        "rows": {"count": 2, "total": 2},
        "pairs": {"count": 3, "total": 6},
        "pairs_with_topics": {"count": 1, "total": 6},
        "rows_with_topics": {"count": 1, "total": 2},
        "missing_source_rows": 1,
    }
