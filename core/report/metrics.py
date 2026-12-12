"""Deterministic report calculations over validated, normalized evidence."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

BANKS = ("vtb", "sber", "alfa", "ozon", "yandex")
AGE_BANDS = ("14–17", "18–22", "23–25")
PROMOTION_GOALS = ("acquire", "retain", "increase_frequency")
Coverage = Literal["complete", "partial", "missing", "unreadable", "invalid", "not_reviewed"]


@dataclass(frozen=True)
class WorkCoverage:
    work_id: str
    benchmark: Coverage
    ideas: Coverage
    promotions: Coverage


@dataclass(frozen=True)
class EvidenceRow:
    row_id: str
    work_id: str


@dataclass(frozen=True)
class BenchmarkRow(EvidenceRow):
    bank: str | None = None
    product_type: str | None = None
    problems: tuple[str, ...] = ()
    causes: tuple[str, ...] = ()


@dataclass(frozen=True)
class IdeaRow(EvidenceRow):
    product_type: str | None = None
    age_bands: tuple[str, ...] = ()
    mechanisms: tuple[str, ...] = ()


@dataclass(frozen=True)
class PromotionRow(EvidenceRow):
    triggers: tuple[str, ...] = ()
    benefits: tuple[str, ...] = ()
    channels: tuple[str, ...] = ()
    goals: tuple[str, ...] = ()


def _rank(rows: Sequence[EvidenceRow], labels: Iterable[Iterable[str]], *,
          top: int | None = None, fixed: Sequence[str] = ()) -> dict:
    evidence: dict[str, list[str]] = {label: [] for label in fixed}
    unresolved = []
    for row, assigned in zip(rows, labels, strict=True):
        unique = set(assigned)
        if not unique:
            unresolved.append(row.row_id)
        for label in unique:
            evidence.setdefault(label, []).append(row.row_id)

    ranked = []
    previous_count, rank = None, 0
    for position, (label, row_ids) in enumerate(
        sorted(evidence.items(), key=lambda item: (-len(item[1]), item[0])), start=1
    ):
        count = len(row_ids)
        if count != previous_count:
            rank = position
            previous_count = count
        ranked.append({"id": label, "rank": rank, "count": count,
                       "share_pct": round(100 * count / len(rows), 2) if rows else None,
                       "row_ids": row_ids})
    return {"denominator": len(rows), "unresolved_row_ids": unresolved, "ranking": ranked,
            "top": [entry for entry in ranked if entry["rank"] <= top] if top else None}


def _product_labels(value: str | None) -> tuple[str, ...]:
    return (value,) if value else ()


def _cause_breakdown(rows: Sequence[BenchmarkRow], *, by_product: bool) -> dict:
    groups: dict[str, list[BenchmarkRow]] = defaultdict(list)
    for row in rows:
        labels = _product_labels(row.product_type) if by_product else row.problems
        for label in set(labels):
            groups[label].append(row)
    return {label: _rank(group, (row.causes for row in group), top=5)
            for label, group in sorted(groups.items())}


def _coverage(works: Mapping[str, WorkCoverage], table: str) -> dict:
    statuses = ("complete", "partial", "missing", "unreadable", "invalid", "not_reviewed")
    by_status: dict[str, list[str]] = {status: [] for status in statuses}
    for work_id, work in sorted(works.items()):
        by_status[getattr(work, table)].append(work_id)
    return {"denominator": len(works), "work_ids_by_status": by_status}


def row_match_coverage(
    table_metrics: Mapping[str, dict], *, works_total: int | None = None,
    evidence_links: Sequence[dict] = (),
) -> dict | None:
    """Count rows and, when all links are available, works with any primary match."""
    primary = {
        "benchmark": ("product_types", "problems", "causes"),
        "ideas": ("product_types", "mechanisms"),
        "promotions": ("triggers", "benefits", "channels", "goals"),
    }

    def counts(total: int, unmatched: int) -> dict:
        return {"rows": total, "matched": total - unmatched, "unmatched": unmatched}

    tables = {}
    by_bank = {}
    matched_rows = set()
    for group, keys in primary.items():
        metrics = [table_metrics.get(group, {}).get(key, {}) for key in keys]
        if any("unresolved_row_ids" not in metric or "denominator" not in metric for metric in metrics):
            return None
        total = metrics[0]["denominator"]
        if any(metric["denominator"] != total for metric in metrics):
            return None
        unmatched = set.intersection(*(set(metric["unresolved_row_ids"]) for metric in metrics))
        tables[group] = counts(total, len(unmatched))
        if works_total is not None:
            matched_rows.update(row_id for metric in metrics for entry in metric["ranking"]
                                for row_id in entry.get("row_ids", ()))
        if group == "benchmark":
            for bank, item in table_metrics[group].get("by_bank", {}).items():
                problems = item["problems"]
                rows = set(problems["unresolved_row_ids"])
                rows.update(row_id for category in problems["ranking"] for row_id in category.get("row_ids", ()))
                if len(rows) == problems["denominator"]:
                    by_bank[bank] = counts(len(rows), len(unmatched & rows))
    overall = counts(sum(item["rows"] for item in tables.values()), sum(item["unmatched"] for item in tables.values()))
    result = {
        "overall": overall,
        "tables": tables,
        "by_bank": by_bank,
    }
    if works_total is not None and len(matched_rows) == overall["matched"]:
        links = {link["row_id"]: link["team_id"] for link in evidence_links if link.get("team_id") is not None}
        if matched_rows <= links.keys():
            matched_works = len({links[row_id] for row_id in matched_rows})
            if matched_works <= works_total:
                result["works"] = {"total": works_total, "matched": matched_works, "unmatched": works_total - matched_works}
    return result


def calculate_table_metrics(
    works: Sequence[WorkCoverage], benchmark: Sequence[BenchmarkRow],
    ideas: Sequence[IdeaRow], promotions: Sequence[PromotionRow],
) -> dict:
    """Calculate draft metrics using all eligible rows as each group's denominator.

    A category counts once per row. Shares may exceed 100% when added together.
    Competition ranks include all ties at the top-N cutoff.
    """
    work_index = {work.work_id: work for work in works}
    if len(work_index) != len(works):
        raise ValueError("Duplicate report work ID")

    seen_rows = set()
    for table, rows in (("benchmark", benchmark), ("ideas", ideas), ("promotions", promotions)):
        for row in rows:
            if row.row_id in seen_rows:
                raise ValueError(f"Duplicate report row ID: {row.row_id}")
            seen_rows.add(row.row_id)
            work = work_index.get(row.work_id)
            if work is None or getattr(work, table) not in {"complete", "partial"}:
                raise ValueError(f"Row {row.row_id} has no eligible work for {table}")

    for row in benchmark:
        if row.bank is not None and row.bank not in BANKS:
            raise ValueError(f"Invalid bank in row {row.row_id}")
    for row in ideas:
        if set(row.age_bands).difference(AGE_BANDS):
            raise ValueError(f"Invalid age band in row {row.row_id}")
    for row in promotions:
        if set(row.goals).difference(PROMOTION_GOALS):
            raise ValueError(f"Invalid promotion goal in row {row.row_id}")

    benchmark = sorted(benchmark, key=lambda row: row.row_id)
    ideas = sorted(ideas, key=lambda row: row.row_id)
    promotions = sorted(promotions, key=lambda row: row.row_id)
    unknown_bank_rows = [row for row in benchmark if row.bank is None]
    problem_banks: dict[str, set[str | None]] = defaultdict(set)
    for row in benchmark:
        for problem in row.problems:
            problem_banks[problem].add(row.bank)

    by_bank = {}
    for bank in BANKS:
        rows = [row for row in benchmark if row.bank == bank]
        problems = _rank(rows, (row.problems for row in rows), top=15)
        product_types = sorted({row.product_type for row in rows if row.product_type})
        by_bank[bank] = {
            "row_count": len(rows),
            "work_ids": sorted({row.work_id for row in rows}),
            "product_type_count": len(product_types),
            "product_types": product_types,
            "problems": problems,
            "causes": _rank(rows, (row.causes for row in rows), top=5),
            # Report observed exclusivity only. The recurrence threshold needs approval.
            "exclusive_problem_ids": sorted(entry["id"] for entry in problems["ranking"]
                                            if problem_banks[entry["id"]] == {bank}),
        }

    by_age = {}
    for band in AGE_BANDS:
        rows = [row for row in ideas if band in row.age_bands]
        by_age[band] = _rank(rows, (_product_labels(row.product_type) for row in rows))

    return {
        "benchmark": {
            "coverage": _coverage(work_index, "benchmark"),
            "by_bank": by_bank,
            "unresolved_bank_row_ids": [row.row_id for row in unknown_bank_rows],
            "product_types": _rank(benchmark, (_product_labels(row.product_type) for row in benchmark), top=5),
            "problems": _rank(benchmark, (row.problems for row in benchmark), top=15),
            "causes": _rank(benchmark, (row.causes for row in benchmark), top=15),
            "causes_by_problem": _cause_breakdown(benchmark, by_product=False),
            "causes_by_product": _cause_breakdown(benchmark, by_product=True),
        },
        "ideas": {
            "coverage": _coverage(work_index, "ideas"),
            "product_types": _rank(ideas, (_product_labels(row.product_type) for row in ideas)),
            "product_types_by_age": by_age,
            "unresolved_age_row_ids": [row.row_id for row in ideas if not row.age_bands],
            "mechanisms": _rank(ideas, (row.mechanisms for row in ideas)),
        },
        "promotions": {
            "coverage": _coverage(work_index, "promotions"),
            "triggers": _rank(promotions, (row.triggers for row in promotions), top=15),
            "benefits": _rank(promotions, (row.benefits for row in promotions), top=15),
            "channels": _rank(promotions, (row.channels for row in promotions), top=15),
            "goals": _rank(promotions, (row.goals for row in promotions), fixed=PROMOTION_GOALS),
        },
    }
