"""Combine conservatively verified table rows into a deterministic draft report."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Sequence

from core.db import ReportRecovery, ReportTableScanWork
from core.manifest import hash_obj
from core.report.cohort import worksheet_team_memberships
from core.report.extraction import CitedValue, ExtractedRow, TABLE_FIELDS
from core.report.glossary import GlossaryData
from core.report.metrics import WorkCoverage
from core.report.participation import SubmittedWork, calculate_participation_preview
from core.report.participants import ParticipantSource, universities_from_worksheet
from core.report.snapshot import WorkRow, build_draft_snapshot
from core.report.taxonomy import Category, Classification, Taxonomy, build_corpus

# This seed dictionary deliberately uses whole-value matches. Free-form phrases
# await classification under a reviewed taxonomy.
_PRODUCT_TYPES = {
    "debit_card": ("Дебетовая карта", "Дебетовая платёжная карта"),
    "credit_card": ("Кредитная карта",),
    "savings_account": ("Накопительный счёт", "Накопит. счёт"),
    "deposit": ("Вклад", "Банковский вклад"),
    "brokerage_account": ("Брокерский счёт",),
    "mobile_app": ("Мобильное приложение", "Мобильный банк"),
    "payment_account": ("Платёжный счёт", "Дебетовый счёт"),
    "money_transfer_service": ("Сервис переводов", "Сервис денежных переводов"),
    "loyalty_program": ("Программа лояльности",),
}


def _key(value: str) -> str:
    return " ".join(value.casefold().replace("ё", "е").split()).rstrip(".")


def _classify(rows: dict[str, WorkRow]) -> tuple[Taxonomy, list[Classification]]:
    corpus = build_corpus({key: value.evidence for key, value in rows.items()})
    aliases = {_key(value): key for key, values in _PRODUCT_TYPES.items() for value in values}
    examples = defaultdict(list)
    assignments = []
    for record in corpus:
        category = aliases.get(_key(record.text)) if record.aspect == "product_type" else None
        if category:
            examples[category].append(record.evidence_id)
        assignments.append(Classification(evidence_id=record.evidence_id, category_ids=(category,) if category else (),
                                          unresolved=category is None))
    taxonomy = Taxonomy(categories=tuple(
        Category(id=key, aspect="product_type", name=names[0], definition=f"Тип продукта: {names[0]}.",
                 example_ids=tuple(examples[key]))
        for key, names in sorted(_PRODUCT_TYPES.items())
    ))
    return taxonomy, assignments


def collect_draft_evidence(
    items: Sequence[ReportTableScanWork], recoveries: Sequence[ReportRecovery],
) -> tuple[dict[str, WorkRow], list[dict]]:
    grids: dict[tuple[int, int, int], list[dict]] = defaultdict(list)
    for item in items:
        if item.outcome != "done":
            continue
        for row in (item.evidence or {}).get("rows", ()):
            grids[item.team_id, row["table"], row["slide"]].append(row)

    recovered = {(item.team_id, item.table_number, item.slide): item for item in recoveries
                 if item.status == "complete" and item.result and item.result.get("rows")}
    rows = {}
    links = []
    for team_id, table, slide in sorted(grids.keys() | recovered.keys()):
        scope = (team_id, table, slide)
        candidates = grids[scope]
        grid_verified = bool(candidates) and all(row.get("all_fields_from_cells") for row in candidates)
        recovery = recovered.get(scope)
        # One source per table/slide. Do not mix model rows and grid fragments.
        if grid_verified:
            values = [
                (row["row_id"], ExtractedRow(table=table, fields={
                    field: CitedValue(text=value, slide=slide) if (value := row["fields"][field]) and value.strip() else None
                    for field in TABLE_FIELDS[table]
                }))
                for row in candidates
            ]
            method = "grid"
        elif recovery:
            values = [(f"{recovery.id}-{index}", ExtractedRow.model_validate(row))
                      for index, row in enumerate(recovery.result["rows"], start=1)]
            method = "recovery"
        else:
            continue
        for row_id, evidence in values:
            if row_id in rows:
                raise ValueError("Duplicate evidence row")
            rows[row_id] = WorkRow(str(team_id), evidence)
            links.append({"row_id": row_id, "team_id": team_id, "table": table, "slide": slide, "method": method})
    return rows, links


def assemble_draft(
    manifest: dict, scan_id: str, items: Sequence[ReportTableScanWork],
    recoveries: Sequence[ReportRecovery], worksheet: bytes | None,
    *, glossary: GlossaryData | None = None, glossary_id: str | None = None,
    attached_roster: ParticipantSource | None = None, join_key: Callable[[str], str] | None = None,
) -> dict:
    rows, links = collect_draft_evidence(items, recoveries)
    work_tables = defaultdict(set)
    for link in links:
        work_tables[link["team_id"]].add(link["table"])

    inventory = manifest["works"]
    statuses = {item.team_id: item.outcome for item in items}
    works = []
    for work in inventory:
        team = work["team_id"]
        coverage = [
            "unreadable" if work["eligibility"] == "unreadable" else
            "invalid" if team in statuses and statuses[team] != "done" else
            "partial" if table in work_tables[team] else "not_reviewed"
            for table in (1, 2, 3)
        ]
        works.append(WorkCoverage(str(team), *coverage))
    submitted = [SubmittedWork(w["team_id"], w.get("team_name") or "", str(w["team_id"])) for w in inventory]
    membership = worksheet_team_memberships(worksheet, submitted) if worksheet else None
    roster = None
    if membership is not None:
        if attached_roster is not None:
            if join_key is None:
                raise ValueError("A join key is required for an attached roster")
            membership = {join_key(email): teams for email, teams in membership.items()}
            roster = attached_roster
        elif worksheet:
            roster = universities_from_worksheet(worksheet)
    participation = calculate_participation_preview(
        submitted, [roster] if roster else [], worksheet_teams=membership, glossary=glossary,
    )
    taxonomy, classifications = _classify(rows)
    source = {
        "run_id": manifest["source_run_id"], "table_scan_id": scan_id,
        "preparation_fingerprint": manifest["fingerprint"], "evidence_works": len({row.work_id for row in rows.values()}),
        "evidence_rows": len(rows), "classification_mode": "exact_aliases",
        "roster_version": attached_roster.sha256 if attached_roster else None,
        "participation_basis": "worksheet_roster" if roster and attached_roster else
            "worksheet_universities" if roster else
            "worksheet_only" if membership is not None else "inventory_only",
        "glossary_version": glossary_id,
    }
    if manifest.get("pilot_team_ids"):
        source["pilot_team_ids"] = manifest["pilot_team_ids"]
    snapshot = build_draft_snapshot(taxonomy=taxonomy, work_rows=rows, works=works,
                                   classifications=classifications, participation=participation, source=source)
    snapshot.pop("snapshot_id")
    snapshot["evidence_links"] = links
    return {**snapshot, "snapshot_id": hash_obj(snapshot)}
