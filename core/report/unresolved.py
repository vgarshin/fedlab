"""Find and validate proposed topics for rows left unresolved by Report metrics."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from core.manifest import hash_obj
from core.report.evidence import invalid_evidence_fields
from core.report.snapshot import WorkRow

_METRICS = {
    "benchmark": {"product_types": ("product_type",), "problems": ("problem",), "causes": ("cause",)},
    "ideas": {"product_types": ("product_type",), "mechanisms": ("product_type", "uniqueness")},
    "promotions": {"triggers": ("promotion",), "benefits": ("promotion",), "channels": ("channel",), "goals": ("goal",)},
}


@dataclass(frozen=True)
class TopicCase:
    id: str
    group: str
    metric: str
    row_id: str
    fields: dict[str, str]
    slides: dict[str, int]


class SuggestedTopic(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    topic: str = Field(min_length=1, max_length=160)
    field: str
    quote: str = Field(min_length=1, max_length=300)


class TopicDecision(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    id: str
    status: Literal["topics", "unclear"]
    topics: list[SuggestedTopic] = Field(max_length=3)


class TopicResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    cases: list[TopicDecision]


def topic_cases(table_metrics: dict, rows: Mapping[str, WorkRow], *,
                primary_mechanisms: bool = False) -> list[TopicCase]:
    entries = []
    for group, measures in _METRICS.items():
        for metric, fields in measures.items():
            if primary_mechanisms and metric == "mechanisms":
                fields = ("uniqueness",)
            for row_id in table_metrics[group][metric]["unresolved_row_ids"]:
                evidence = rows[row_id].evidence
                values = {field: value for field in fields if (value := evidence.fields.get(field)) and value.text.strip()}
                entries.append(TopicCase(
                    f"u{len(entries) + 1}", group, metric, row_id,
                    {field: value.text for field, value in values.items()},
                    {field: value.slide for field, value in values.items()},
                ))
    return entries


def validate_topic_decision(decision: TopicDecision, case: TopicCase) -> None:
    if decision.id != case.id or (decision.status == "topics") != bool(decision.topics):
        raise ValueError("Inconsistent topic decision")
    names = set()
    for topic in decision.topics:
        name = " ".join(topic.topic.casefold().split())
        source = case.fields.get(topic.field)
        if not name or name in names or not topic.quote.strip() or source is None or "[скрыто]" in topic.quote:
            raise ValueError("Missing or duplicate topic evidence")
        if invalid_evidence_fields({"quote": topic.quote}, [1], {1: source}):
            raise ValueError("Topic quote is outside its source field")
        names.add(name)


def validate_topic_response(response_json: str, cases: list[TopicCase]) -> dict[str, TopicDecision]:
    """Verify the response covers exactly the cases that had text to analyse."""
    expected = {case.id: case for case in cases if case.fields}
    response = TopicResponse.model_validate_json(response_json)
    decisions = {decision.id: decision for decision in response.cases}
    if len(decisions) != len(response.cases) or decisions.keys() != expected.keys():
        raise ValueError("Topic response has missing, duplicate, or unexpected cases")
    for case_id, decision in decisions.items():
        validate_topic_decision(decision, expected[case_id])
    return decisions


def topic_diagnostics(cases: list[TopicCase], decisions: Mapping[str, TopicDecision]) -> list[dict]:
    result = []
    for case in cases:
        decision = decisions.get(case.id)
        if decision is not None:
            validate_topic_decision(decision, case)
        result.append({
            "row_id": case.row_id, "group": case.group, "metric": case.metric,
            "status": decision.status if decision else "not_assessed" if case.fields else "missing_source",
            "topics": [
                {**topic.model_dump(), "slide": case.slides[topic.field]}
                for topic in (decision.topics if decision else ())
            ],
        })
    return result


def with_topic_diagnostics(snapshot: dict, cases: list[dict], *, model: str) -> dict:
    """Keep classification counts intact and version the supplementary diagnostics."""
    amended = {key: value for key, value in snapshot.items() if key != "snapshot_id"}
    amended["unresolved_topics"] = {
        "source_snapshot_id": snapshot["snapshot_id"], "model": model, "cases": cases,
    }
    return {**amended, "snapshot_id": hash_obj(amended)}


def unresolved_coverage(snapshot: dict) -> dict | None:
    """Reconcile the diagnostic counters with the primary metric denominators."""
    diagnostics = snapshot.get("unresolved_topics")
    if diagnostics is None:
        return None

    def counts(count: int, total: int | None) -> dict:
        return {"count": count, "total": total}

    cases = {(item["group"], item["metric"], item["row_id"]): item
             for item in diagnostics["cases"]}
    links = {item["row_id"]: item["team_id"] for item in snapshot.get("evidence_links", ())}
    row_ids = {row_id for _, _, row_id in cases}
    work_ids = {links[row_id] for row_id in row_ids if links.get(row_id) is not None}
    missing_links = sum(links.get(row_id) is None for row_id in row_ids)
    with_topics = [key for key, item in cases.items() if item["topics"]]
    metrics = snapshot["table_metrics"]
    denominators = [metrics.get(group, {}).get(metric, {}).get("denominator")
                    for group, keys in _METRICS.items() for metric in keys]
    pair_total = sum(denominators) if all(value is not None for value in denominators) else None
    row_total = snapshot["source"].get("evidence_rows")
    return {
        "works": counts(len(work_ids), snapshot["participation"]["works"]),
        "rows": counts(len(row_ids), row_total),
        "pairs": counts(len(cases), pair_total),
        "pairs_with_topics": counts(len(with_topics), pair_total),
        "rows_with_topics": counts(len({row_id for _, _, row_id in with_topics}), row_total),
        "missing_source_rows": missing_links,
    }
