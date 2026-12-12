"""Assemble internal Report metrics from a pinned classification and evidence scope."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from core.manifest import hash_obj
from core.report.extraction import ExtractedRow
from core.report.metrics import AGE_BANDS, BenchmarkRow, IdeaRow, PromotionRow, WorkCoverage, calculate_table_metrics
from core.report.taxonomy import (
    GROUNDED_MECHANISM_POLICY, PRIMARY_MECHANISM_POLICIES, Aspect, Classification, Taxonomy, build_corpus,
)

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


_AUDIENCE_MODIFIER = r"(?:молодежн|студенческ|детск|подростков)\w* "
_CARD_TYPES = {
    name: re.compile(rf"\b(?:{_AUDIENCE_MODIFIER})?{stem}\w* (?:платежн\w* |{_AUDIENCE_MODIFIER}){{0,2}}карт\w*\b")
    for name, stem in (("дебетовая карта", "дебетов"), ("кредитная карта", "кредитн"))
}
_CARD_AUDIENCES = {"молодежная карта", "студенческая карта", "детская карта"}


def _product_type(text: str, bank: str | None, assigned: tuple[str, ...],
                  names: Mapping[str, str], by_name: Mapping[str, str]) -> str | None:
    explicit = {name for name, pattern in _CARD_TYPES.items() if pattern.search(text)}
    if len(explicit) > 1:
        return None
    if explicit:
        name, = explicit
        if (_CARD_TYPES[name].match(text.lstrip('«"')) and name in by_name
                and all(names[label] == name or names[label] in _CARD_AUDIENCES for label in assigned)):
            return by_name[name]
    # The bank's product page identifies this exact branded product as debit.
    # https://alfabank.ru/everyday/debit-cards/alfacard/
    if bank == "alfa" and re.fullmatch(r"[«\"]?альфа[-‐‑– ]карта[»\"]?\.?", text):
        debit = by_name.get("дебетовая карта")
        if debit and all(names[label] == "дебетовая карта" or names[label] in _CARD_AUDIENCES for label in assigned):
            return debit
    return assigned[0] if len(assigned) == 1 else None


@dataclass(frozen=True)
class WorkRow:
    work_id: str
    evidence: ExtractedRow


def build_draft_snapshot(
    *, taxonomy: Taxonomy, work_rows: Mapping[str, WorkRow], works: Sequence[WorkCoverage],
    classifications: Sequence[Classification], participation: dict, source: dict, contextual: bool = False,
) -> dict:
    """Compute a reproducible snapshot without publishing it."""
    policy = source.get("mechanism_policy")
    primary_mechanisms = policy in PRIMARY_MECHANISM_POLICIES
    corpus = {entry.evidence_id: entry for entry in build_corpus(
        {row_id: row.evidence for row_id, row in work_rows.items()}, contextual=contextual, primary_mechanisms=primary_mechanisms
    )}
    if len({a.evidence_id for a in classifications}) != len(classifications):
        raise ValueError("Duplicate classification")
    category_aspects = {category.id: category.aspect for category in taxonomy.categories}
    product_names = {category.id: " ".join(category.name.casefold().replace("ё", "е").split())
                     for category in taxonomy.categories if category.aspect == "product_type"}
    product_ids = {name: key for key, name in product_names.items()}
    labels: dict[tuple[str, Aspect], tuple[str, ...]] = {}
    mechanism_descriptions: dict[str, dict[str, str]] = {}
    mechanism_diagnostics = {}
    row_mechanisms = {}
    for assignment in classifications:
        record = corpus.get(assignment.evidence_id)
        if record is None or any(category_aspects.get(c) != record.aspect for c in assignment.category_ids):
            raise ValueError("Classification does not match snapshot evidence and taxonomy")
        if assignment.unresolved == bool(assignment.category_ids):
            raise ValueError("Inconsistent snapshot classification")
        if primary_mechanisms and record.aspect == "mechanism" and assignment.category_ids:
            if len(assignment.category_ids) != 1 or not assignment.mechanisms:
                raise ValueError("Missing or ambiguous primary mechanism")
            descriptions = mechanism_descriptions.setdefault(assignment.category_ids[0], {})
            for value in assignment.mechanisms:
                normalized = " ".join(value.split())
                descriptions.setdefault(normalized.casefold().replace("ё", "е"), normalized)
        for row_id in record.row_ids:
            labels[row_id, record.aspect] = tuple(sorted(set(assignment.category_ids)))
            if policy == GROUNDED_MECHANISM_POLICY and record.aspect == "mechanism" and assignment.diagnostic:
                diagnostic = assignment.diagnostic
                mechanism_diagnostics[row_id] = (diagnostic.reason, diagnostic.quote)
                row_mechanisms[row_id] = {phrase.casefold().replace("ё", "е") for phrase in (assignment.mechanisms or ())}

    benchmarks, ideas, promotions = [], [], []
    for row_id, row in sorted(work_rows.items()):
        def value(field: str) -> str:
            cited = row.evidence.fields.get(field)
            return " ".join(cited.text.casefold().replace("ё", "е").split()) if cited else ""

        types = labels.get((row_id, "product_type"), ())
        bank = _BANKS.get(value("bank")) if row.evidence.table == 1 else None
        if source.get("classification_mode") == "semantic":
            product = _product_type(value("product_type"), bank, types, product_names, product_ids)
        else:
            product = types[0] if len(types) == 1 else None
        if row.evidence.table == 1:
            benchmarks.append(BenchmarkRow(
                row_id, row.work_id, bank, product,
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
    if policy == GROUNDED_MECHANISM_POLICY:
        decisions = []
        for idea in ideas:
            cited = work_rows[idea.row_id].evidence.fields.get("uniqueness")
            text = " ".join(cited.text.split()) if cited else ""
            reason, quote = mechanism_diagnostics.get(idea.row_id, (
                "missing_source" if not text else "protected_source" if "[скрыто]" in text else "not_processed", None,
            ))
            if quote:
                match = re.search(re.escape(" ".join(quote.split())), text, re.IGNORECASE)
                if match is None or "[скрыто]" in text:
                    raise ValueError("Mechanism diagnostic quotation does not match the row")
                quote = match.group()
            decisions.append({"row_id": idea.row_id, "reason": reason, "quote": quote,
                              "slide": cited.slide if cited else None,
                              "category_id": idea.mechanisms[0] if idea.mechanisms else None})
        snapshot["mechanism_decisions"] = decisions
    if primary_mechanisms:
        for entry in snapshot["table_metrics"]["ideas"]["mechanisms"]["ranking"]:
            row_ids = entry["row_ids"]
            entry["work_count"] = len({work_rows[row_id].work_id for row_id in row_ids})
            entry["mechanisms"] = list(mechanism_descriptions[entry["id"]].values())
            candidates = {}
            for row_id in row_ids:
                cited = work_rows[row_id].evidence.fields["uniqueness"]
                excerpt = " ".join(cited.text.split())
                candidates[row_id] = excerpt
            source_order = {row_id: index for index, row_id in enumerate(candidates)}
            examples = []
            text_seen, works_seen, functions_seen = set(), set(), set()
            while candidates and len(examples) < 10:
                selected = max(
                    candidates,
                    key=lambda key: (
                        work_rows[key].work_id not in works_seen,
                        len(row_mechanisms.get(key, set()) - functions_seen),
                        min(len(mechanism_diagnostics.get(key, ("", None))[1] or ""), 140),
                        -source_order[key],
                    ),
                )
                excerpt = candidates.pop(selected)
                identity = excerpt.casefold()
                if policy == GROUNDED_MECHANISM_POLICY:
                    identity = identity.replace("ё", "е")
                if identity in text_seen:
                    continue
                examples.append({"row_id": selected, "text": excerpt})
                text_seen.add(identity)
                works_seen.add(work_rows[selected].work_id)
                functions_seen.update(row_mechanisms.get(selected, ()))
            entry["examples"] = examples
    return {**snapshot, "snapshot_id": hash_obj(snapshot)}
