"""Replay a reviewed evidence correction on a completed Report snapshot."""

from collections import Counter
import json

from core.manifest import hash_obj
from core.report.extraction import ExtractedRow, TABLE_FIELDS
from core.report.semantic_job import CONTEXT_VERSION, _snapshot
from core.report.snapshot import WorkRow
from core.report.taxonomy import (
    Category, Classification, PRIMARY_MECHANISM_POLICIES, Taxonomy, build_corpus, validate_classification,
)
from core.report.unresolved import TopicDecision, topic_cases, topic_diagnostics, with_topic_diagnostics

GROUPS = ("benchmark", "ideas", "promotions")
EXAMPLE_FIELDS = {
    "benchmark": {"problems": "problem", "causes": "cause"},
    "ideas": {"mechanisms": "uniqueness"},
    "promotions": {"triggers": "promotion", "benefits": "promotion"},
}


def _key(case):
    return case.group, case.metric, case.row_id


def _replay_examples(metrics, rows, links):
    for group, fields in EXAMPLE_FIELDS.items():
        def visit(node, path=()):
            if "ranking" in node:
                field = fields.get(path[-1]) if path else None
                if path and path[0] in {"causes_by_problem", "causes_by_product"}:
                    field = "cause"
                if field:
                    for rank in node["ranking"]:
                        _examples(rank, field, rows, links)
                return
            for key, value in node.items():
                if isinstance(value, dict) and key != "coverage":
                    visit(value, (*path, key))

        visit(metrics[group])


def _examples(rank, field, rows, links):
    prior = {example["row_id"]: index for index, example in enumerate(rank.get("examples", ()))}
    candidates = []
    distinct = set()
    for row_id in rank["row_ids"]:
        value = rows[row_id].evidence.fields.get(field)
        if value is None or "[скрыто]" in value.text:
            continue
        excerpt = " ".join(value.text.split())
        if excerpt:
            distinct.add(excerpt.casefold().replace("ё", "е"))
            candidates.append((row_id, value, excerpt))
    seen, works, examples = set(), set(), []
    while candidates and len(examples) < 10:
        index = max(range(len(candidates)), key=lambda index: (
            candidates[index][0] in prior, -prior.get(candidates[index][0], 0),
            rows[candidates[index][0]].work_id not in works,
            1 <= len(candidates[index][2]) <= 420, min(len(candidates[index][2]), 240),
        ))
        row_id, value, excerpt = candidates.pop(index)
        identity = excerpt.casefold().replace("ё", "е")
        if not identity or identity in seen:
            continue
        seen.add(identity)
        works.add(rows[row_id].work_id)
        link = links[row_id]
        example = {"row_id": row_id, "team_id": link["team_id"], "slide": value.slide, "text": excerpt}
        product = rows[row_id].evidence.fields.get("product_type")
        if field == "uniqueness" and product and "[скрыто]" not in product.text:
            example["product_type"] = " ".join(product.text.split())
        examples.append(example)
    rank["examples"] = examples
    rank["example_count"] = len(examples)
    rank["available_examples"] = len(distinct)


def _coverage(snapshot, rows, excluded, restored, deferred):
    tables = {}
    for table, group in enumerate(GROUPS, start=1):
        in_table = [row for row in rows.values() if row.evidence.table == table]
        coverage = snapshot["table_metrics"][group]["coverage"]
        statuses = {key: len(ids) for key, ids in coverage["work_ids_by_status"].items()}
        missing = Counter()
        protected = Counter()
        for row in in_table:
            for field in TABLE_FIELDS[table]:
                value = row.evidence.fields.get(field)
                if value is None or not value.text.strip():
                    missing[field] += 1
                elif "[скрыто]" in value.text:
                    protected[field] += 1
        tables[group] = {
            "rows": len(in_table), "excluded": sum(link["table"] == table for link in excluded),
            "restored": sum(link["table"] == table for link in restored),
            "works_total": coverage["denominator"], "works_by_status": statuses,
            "fields": {field: {"missing": missing[field], "protected": protected[field]}
                       for field in TABLE_FIELDS[table]},
        }
        if sum(statuses.values()) != coverage["denominator"] or coverage["denominator"] != snapshot["participation"]["works"]:
            raise ValueError("Coverage does not reconcile with the cohort")
    return {"deferred_recovery_candidates": deferred, "tables": tables}


def replay_reviewed_snapshot(previous, inputs, progress, review, *, taxonomy_id, deferred, restored_rows):
    """Reuse stable assignments and diagnostics. Apply only review decisions pinned to this snapshot."""
    previous_id = previous["snapshot_id"]
    if progress["snapshot_id"] != previous_id or review["baseline"] != previous_id:
        raise ValueError("Finalization baseline changed")
    old_rows = {row_id: WorkRow(raw["work_id"], ExtractedRow.model_validate(raw["evidence"]))
                for row_id, raw in inputs["rows"].items()}
    links = {link["row_id"]: link for link in inputs["base"]["evidence_links"]}
    if links.keys() != old_rows.keys():
        raise ValueError("Evidence inventory and links do not reconcile")
    excluded = review["excluded"]
    exclude_ids = {row["row_id"] for row in excluded}
    if len(exclude_ids) != len(excluded) or exclude_ids.intersection(review["retained_controls"]):
        raise ValueError("Inconsistent scope review")
    for item in excluded:
        link = links[item["row_id"]]
        if any(link[field] != item[field] for field in ("team_id", "slide", "table")) or link["method"] != "recovery":
            raise ValueError("Exclusion does not match the reviewed extraction")
    rows = {row_id: row for row_id, row in old_rows.items() if row_id not in exclude_ids}
    if not set(review["retained_controls"]) <= rows.keys():
        raise ValueError("A positive extraction control is missing")
    repairs = {item["row_id"]: item for item in review["source_repairs"]}
    if len(repairs) != len(review["source_repairs"]) or repairs.keys() != restored_rows.keys() or repairs.keys() & old_rows.keys():
        raise ValueError("Restored sources do not match the reviewed repairs")
    restored = []
    for row_id, item in repairs.items():
        row = restored_rows[row_id]
        if row.work_id != str(item["team_id"]) or row.evidence.table != item["table"] or any(
            value.slide != item["slide"] for value in row.evidence.fields.values() if value
        ):
            raise ValueError("Restored row does not match the reviewed source")
        restored.append({**{key: item[key] for key in ("row_id", "team_id", "slide", "table")},
                         "method": "reviewed_source"})
    links.update((link["row_id"], link) for link in restored)
    rows.update(restored_rows)

    primary = inputs.get("mechanism_policy") in PRIMARY_MECHANISM_POLICIES
    contextual = inputs.get("classification_context") == CONTEXT_VERSION

    def corpus(evidence):
        return {record.evidence_id: record for record in build_corpus(
            {key: row.evidence for key, row in evidence.items()}, contextual=contextual, primary_mechanisms=primary,
        )}

    old_records, records = corpus(old_rows), corpus(rows)
    by_row = {(row_id, record.aspect): record for record in records.values() for row_id in record.row_ids}
    assignments = {}
    for eid, record in records.items():
        if eid in progress["assignments"]:
            original = old_records[eid]
            if (record.aspect, record.text, record.context) != (original.aspect, original.text, original.context):
                raise ValueError("Stored assignment no longer matches the classification fields")
            assignments[eid] = Classification.model_validate_json(json.dumps(progress["assignments"][eid]))
    reviewed = {}
    confirmed_ids = {}
    for entry in review["edits"]:
        row_id, aspect = entry["row_id"], entry["aspect"]
        record = by_row[row_id, aspect]
        original = assignments.get(record.evidence_id)
        before = set(original.category_ids) if original else set()
        if not set(entry["drop"]) <= before or (entry["add"] and "[скрыто]" in record.text):
            raise ValueError(f"Classification review does not match pinned evidence: {row_id}/{aspect}")
        after = tuple(sorted(before.difference(entry["drop"]).union(entry["add"])))
        if not entry["add"] and not entry["drop"]:
            # This control can still carry an unrelated, supported existing category.
            reviewed[row_id, aspect] = entry["reason"]
            continue
        if record.evidence_id in confirmed_ids and confirmed_ids[record.evidence_id] != after:
            raise ValueError("Conflicting reviews of deduplicated evidence")
        if set(record.row_ids) != {row_id}:
            raise ValueError(f"Classify all rows sharing reviewed evidence explicitly: {row_id}/{aspect}")
        confirmed_ids[record.evidence_id] = after
    for eid, category_ids in confirmed_ids.items():
        assignments[eid] = Classification(evidence_id=eid, category_ids=category_ids, unresolved=not category_ids)

    categories = [Category.model_validate_json(json.dumps({
        **category, "example_ids": [eid for eid in category["example_ids"] if eid in records],
    })) for category in inputs["categories"]]
    for category in review["categories"]:
        examples = sorted(eid for eid, ids in confirmed_ids.items() if category["id"] in ids)
        if not examples:
            raise ValueError("A new category has no reviewed evidence")
        categories.append(Category.model_validate_json(json.dumps({**category, "example_ids": examples})))
    taxonomy = Taxonomy(categories=tuple(categories))
    for row_id, item in repairs.items():
        for aspect, decision in item["assignments"].items():
            record = by_row[row_id, aspect]
            existing = assignments.get(record.evidence_id)
            # An identical accepted record already provides a validated assignment.
            if existing is not None:
                continue
            validated, = validate_classification(json.dumps({"assignments": [{
                **decision, "evidence_id": record.evidence_id, "unresolved": not decision["category_ids"],
            }]}), taxonomy, {record.evidence_id: aspect}, primary_mechanisms=primary,
                mechanism_texts={record.evidence_id: record.text})
            assignments[record.evidence_id] = validated
    assignments = [assignments.get(eid, Classification(evidence_id=eid, category_ids=(), unresolved=True))
                   for eid in records]
    source = {
        **inputs["base"]["source"], "evidence_works": len({row.work_id for row in rows.values()}),
        "evidence_rows": len(rows), "finalized_from_snapshot": previous_id,
    }
    tables = {}
    for table, group in enumerate(GROUPS, start=1):
        data = inputs["base"]["table_metrics"][group]
        coverage = data["coverage"]
        statuses = {key: list(ids) for key, ids in coverage["work_ids_by_status"].items()}
        present = {row.work_id for row in rows.values() if row.evidence.table == table}
        for status in ("complete", "partial"):
            empty = set(statuses[status]) - present
            statuses[status] = sorted(set(statuses[status]) - empty)
            statuses["not_reviewed"] = sorted(set(statuses["not_reviewed"]) | empty)
        restored_works = present.intersection(statuses["not_reviewed"])
        statuses["not_reviewed"] = sorted(set(statuses["not_reviewed"]) - restored_works)
        statuses["partial"] = sorted(set(statuses["partial"]) | restored_works)
        tables[group] = {**data, "coverage": {**coverage, "work_ids_by_status": statuses}}
    kept_links = {row_id: links[row_id] for row_id in rows}
    corrected = {**inputs, "taxonomy_id": taxonomy_id,
                 "base": {**inputs["base"], "source": source, "table_metrics": tables,
                          "evidence_links": list(kept_links.values())}}
    snapshot = _snapshot(corrected, rows, taxonomy, assignments)
    snapshot["evidence_coverage"] = _coverage(snapshot, rows, excluded, restored, deferred)
    snapshot["evidence_exclusions"] = excluded
    _replay_examples(snapshot["table_metrics"], rows, kept_links)

    old_cases = {_key(case): case for case in topic_cases(previous["table_metrics"], old_rows, primary_mechanisms=primary)}
    stored = {(case["group"], case["metric"], case["row_id"]): case for case in previous["unresolved_topics"]["cases"]}
    cases = topic_cases(snapshot["table_metrics"], rows, primary_mechanisms=primary)
    decisions = {}
    for case in cases:
        key = _key(case)
        prior_case = old_cases.get(key)
        prior_result = stored.get(key)
        if prior_case and prior_result and case.fields == prior_case.fields and case.slides == prior_case.slides:
            if prior_result["status"] in {"topics", "unclear"}:
                decisions[case.id] = TopicDecision.model_validate({
                    "id": case.id, "status": prior_result["status"],
                    "topics": [{key: value for key, value in item.items() if key != "slide"}
                               for item in prior_result["topics"]],
                })
    diagnostics = topic_diagnostics(cases, decisions)
    for result in diagnostics:
        aspect = {"problems": "problem", "causes": "cause"}.get(result["metric"])
        if reason := reviewed.get((result["row_id"], aspect)):
            result.update(status="unclear", topics=[], review_reason=reason)
    snapshot.pop("snapshot_id")
    snapshot["snapshot_id"] = hash_obj(snapshot)
    snapshot = with_topic_diagnostics(snapshot, diagnostics, model=previous["unresolved_topics"]["model"])
    return snapshot, taxonomy, assignments, corrected
