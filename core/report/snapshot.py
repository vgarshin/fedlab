"""Assemble internal Report metrics from a pinned classification and evidence scope."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from core.manifest import hash_obj
from core.report.extraction import ExtractedRow
from core.report.metrics import AGE_BANDS, BenchmarkRow, IdeaRow, PromotionRow, WorkCoverage, calculate_table_metrics
from core.report.taxonomy import Aspect, Classification, Taxonomy, build_corpus

_BANKS = {
    "втб": "vtb", "сбер": "sber", "сбербанк": "sber", "альфа": "alfa", "альфа-банк": "alfa",
    "альфабанк": "alfa", "озон": "ozon", "озон банк": "ozon", "яндекс": "yandex", "яндекс банк": "yandex",
}
_GOALS = {
    "привлечение новых клиентов": "acquire",
    "удержание существующих клиентов": "retain",
    "удержать существующих клиентов": "retain",
    "повышение частоты использования": "increase_frequency",
    "повышение частоты использования продукта": "increase_frequency",
    "повышение частоты использования продукта клиентом": "increase_frequency",
}
_AGE_RANGE = re.compile(r"(?<!\d)(\d{2})\s*[-–—]\s*(\d{2})(?!\d)")


@dataclass(frozen=True)
class WorkRow:
    work_id: str
    evidence: ExtractedRow


def build_draft_snapshot(
    *, taxonomy: Taxonomy, work_rows: Mapping[str, WorkRow], works: Sequence[WorkCoverage],
    classifications: Sequence[Classification], participation: dict, source: dict, contextual: bool = False,
) -> dict:
    """Compute a reproducible snapshot without publishing it."""
    corpus = {entry.evidence_id: entry for entry in build_corpus(
        {row_id: row.evidence for row_id, row in work_rows.items()}, contextual=contextual
    )}
    if len({a.evidence_id for a in classifications}) != len(classifications):
        raise ValueError("Duplicate classification")
    category_aspects = {category.id: category.aspect for category in taxonomy.categories}
    labels: dict[tuple[str, Aspect], tuple[str, ...]] = {}
    for assignment in classifications:
        record = corpus.get(assignment.evidence_id)
        if record is None or any(category_aspects.get(c) != record.aspect for c in assignment.category_ids):
            raise ValueError("Classification does not match snapshot evidence and taxonomy")
        if assignment.unresolved == bool(assignment.category_ids):
            raise ValueError("Inconsistent snapshot classification")
        for row_id in record.row_ids:
            labels[row_id, record.aspect] = tuple(sorted(set(assignment.category_ids)))

    benchmarks, ideas, promotions = [], [], []
    for row_id, row in sorted(work_rows.items()):
        def value(field: str) -> str:
            cited = row.evidence.fields.get(field)
            return " ".join(cited.text.casefold().replace("ё", "е").split()) if cited else ""

        types = labels.get((row_id, "product_type"), ())
        product = types[0] if len(types) == 1 else None
        if row.evidence.table == 1:
            benchmarks.append(BenchmarkRow(
                row_id, row.work_id, _BANKS.get(value("bank")), product,
                labels.get((row_id, "problem"), ()), labels.get((row_id, "cause"), ()),
            ))
        elif row.evidence.table == 2:
            raw_age = value("age")
            ranges = {f"{start}–{end}" for start, end in _AGE_RANGE.findall(raw_age)}
            bands = tuple(band for band in AGE_BANDS if band in ranges)
            ideas.append(IdeaRow(row_id, row.work_id, product, bands, labels.get((row_id, "mechanism"), ())))
        else:
            goal = _GOALS.get(value("goal").rstrip("."))
            promotions.append(PromotionRow(
                row_id, row.work_id, labels.get((row_id, "trigger"), ()),
                labels.get((row_id, "benefit"), ()), labels.get((row_id, "channel"), ()),
                (goal,) if goal else (),
            ))

    snapshot = {
        "status": "draft",
        "schema_version": 1,
        "source": source,
        "taxonomy": {"fingerprint": taxonomy.fingerprint(), "categories": [
            c.model_dump(mode="json") for c in sorted(taxonomy.categories, key=lambda category: category.id)
        ]},
        "participation": participation,
        "classification": {
            "expected": len(corpus), "returned": len(classifications),
            "unresolved": sum(assignment.unresolved for assignment in classifications),
        },
        "table_metrics": calculate_table_metrics(works, benchmarks, ideas, promotions),
    }
    return {**snapshot, "snapshot_id": hash_obj(snapshot)}
