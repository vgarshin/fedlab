"""Aggregate report data that can be shared with a viewer."""

from typing import Any

from core.report.metrics import row_match_coverage


def _metrics(node: dict[str, Any]) -> dict[str, Any]:
    if "ranking" in node:
        return {
            "denominator": node["denominator"],
            "unresolved_count": len(node["unresolved_row_ids"]),
            **({"unmatched_source": node["unmatched_source"]} if "unmatched_source" in node else {}),
            "ranking": [{key: row[key] for key in (
                "id", "rank", "count", "share_pct", "work_count", "mechanisms", "example_count", "available_examples",
            ) if key in row} for row in node["ranking"]],
        }
    result = {key: _metrics(value) for key, value in node.items() if isinstance(value, dict) and key != "coverage"}
    if "exclusive_problem_ids" in node:
        result["exclusive_problem_ids"] = node["exclusive_problem_ids"]
    return result


def viewer_results(snapshot: dict) -> dict:
    """Copy the aggregates without source rows, reviewer notes, or private provenance."""
    source = snapshot["source"]
    participation = snapshot["participation"]
    breakdowns = {
        "university_labels": ("label", "teams", "students"),
        "regions": ("region", "teams", "works", "universities", "students"),
        "federal_districts": ("district", "teams", "works", "universities", "students"),
    }
    result = {
        "schema_version": snapshot["schema_version"],
        "snapshot_id": snapshot["snapshot_id"],
        "status": "results",
        "source": {key: source[key] for key in ("run_id", "classification_mode", "evidence_works", "evidence_rows")},
        "participation": {
            "teams": participation["teams"],
            "works": participation["works"],
            "coverage": {key: participation["coverage"][key] for key in (
                "distinct_linked_students", "students_with_office_region",
            )},
            **{group: [{key: row[key] for key in fields} for row in participation[group]]
               for group, fields in breakdowns.items()},
        },
        "classification": {key: snapshot["classification"][key] for key in ("expected", "unresolved")},
        "taxonomy": {"categories": [{"id": item["id"], "name": item["name"], "definition": item.get("definition", "")}
                                    for item in snapshot["taxonomy"]["categories"]]},
        "table_metrics": _metrics(snapshot["table_metrics"]),
    }
    if "evidence_coverage" in snapshot:
        result["evidence_coverage"] = snapshot["evidence_coverage"]
    if coverage := row_match_coverage(snapshot["table_metrics"], works_total=participation["works"],
                                      evidence_links=snapshot.get("evidence_links", ())):
        result["row_match_coverage"] = coverage
    return result
