"""Validate and fingerprint Report taxonomy proposals and classification decisions."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from core.manifest import hash_obj
from core.report.extraction import ExtractedRow

MECHANISM_POLICY = "primary_function_v1"
GROUNDED_MECHANISM_POLICY = "primary_function_v2"
PRIMARY_MECHANISM_POLICIES = {MECHANISM_POLICY, GROUNDED_MECHANISM_POLICY}
MECHANISM_EVIDENCE_INSTRUCTIONS = """
Для mechanism добавь объект "diagnostic". Для совпадения: {"reason":"matched","quote":"точная
цитата из text с основной функцией"}. Сохраняй исходное написание и не склеивай разные фразы.
При отсутствии категории верни {"reason":"category_gap","quote":"точная цитата заявленной функции"}.
При неоднозначной функции верни reason "ambiguous" с точной цитатой.
Если конкретная функция отсутствует, верни {"reason":"insufficient_evidence"}.
Для других аспектов diagnostic не заполняй.
"""

MECHANISM_TAXONOMY_INSTRUCTIONS = """
Для mechanism анализируй только text из поля «Уникальность продукта». Группируй по задаче клиента:
что делает функция, для кого и какую задачу решает. Определи одну основную функцию каждой идеи.
Способы решения одной задачи оставляй внутри одной категории. Назови категорию по назначению
(2–3 слова по-русски) и дай определение в 1–2 предложениях. Добавляй категорию для обоснованной
новой задачи. Лимит четырёх укрупнённых категорий не применяется к mechanism.
"""
MECHANISM_CLASSIFY_INSTRUCTIONS = """
Для mechanism text содержит только поле «Уникальность продукта». Выбирай ровно одну категорию
по ключевой заявленной функции, обычно явно выделенной или первой. Сопоставляй по действию,
пользователю и его задаче. Если функции или подходящей категории нет, верни unresolved.
Для сопоставленной записи mechanism добавь поле "mechanisms": ["краткое описание функции"].
Каждый элемент — 2–5 слов по-русски. Перечисляй только способы реализации основной функции,
до пяти, без повторов, используя одинаковые формулировки для одинаковых способов.
Для остальных записей поле mechanisms не заполняй.
"""

Aspect = Literal["product_type", "problem", "cause", "mechanism", "trigger", "benefit", "channel"]

_ASPECT_FIELDS: dict[int, dict[Aspect, tuple[str, ...]]] = {
    1: {"product_type": ("product_type",), "problem": ("problem",), "cause": ("cause",)},
    2: {"product_type": ("product_type",), "mechanism": ("product_type", "uniqueness")},
    3: {"trigger": ("promotion",), "benefit": ("promotion",), "channel": ("channel",)},
}


_CONTEXT_FIELDS: dict[Aspect, tuple[str, ...]] = {
    "problem": ("product_type",),
    "cause": ("product_type", "problem"),
}


@dataclass(frozen=True)
class CorpusRecord:
    evidence_id: str
    aspect: Aspect
    text: str
    row_ids: tuple[str, ...]
    context: tuple[tuple[str, str], ...] = ()


def build_corpus(rows: Mapping[str, ExtractedRow], *, contextual: bool = False,
                 primary_mechanisms: bool = False) -> list[CorpusRecord]:
    """Deduplicate equivalent records and retain all contributing row IDs."""
    variants = {}
    contributors = defaultdict(list)
    for row_id, row in sorted(rows.items()):
        text = {key: " ".join(value.text.split()) for key, value in row.fields.items() if value}
        for aspect, fields in _ASPECT_FIELDS[row.table].items():
            values = tuple(text.get(field, "") for field in fields)
            target = text.get("uniqueness", "") if primary_mechanisms and aspect == "mechanism" else "\n".join(filter(None, values))
            if not target:
                continue
            context = tuple((field, value) for field in _CONTEXT_FIELDS.get(aspect, ())
                            if (value := text.get(field)) and "[скрыто]" not in value) if contextual else ()
            key = (aspect, tuple(value.casefold() for value in values))
            if context:
                key += (tuple((field, value.casefold()) for field, value in context),)
            variants.setdefault(key, (target, context))
            contributors[key].append(row_id)
    return [
        CorpusRecord(hash_obj(key), key[0], text, tuple(contributors[key]), context)
        for key, (text, context) in sorted(variants.items())
    ]


class Category(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    id: str = Field(pattern=r"^[a-z][a-z0-9_]{0,63}$")
    aspect: Aspect
    name: str = Field(min_length=1)
    definition: str = Field(min_length=1)
    example_ids: tuple[str, ...]


class Taxonomy(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    categories: tuple[Category, ...]

    def fingerprint(self) -> str:
        return hash_obj({
            "schema_version": 1,
            "categories": [category.model_dump(mode="json") for category in
                           sorted(self.categories, key=lambda category: category.id)],
        })


def validate_taxonomy(response_json: str, corpus: Mapping[str, Aspect]) -> Taxonomy:
    proposal = Taxonomy.model_validate_json(response_json)
    ids = set()
    for category in proposal.categories:
        if category.id in ids:
            raise ValueError("Duplicate category ID")
        ids.add(category.id)
        if not category.name.strip() or not category.definition.strip():
            raise ValueError("Empty category name or definition")
        if not category.example_ids or len(set(category.example_ids)) != len(category.example_ids):
            raise ValueError("Missing or duplicate category examples")
        if any(corpus.get(example) != category.aspect for example in category.example_ids):
            raise ValueError("Category includes an unknown or mismatched example")
    return proposal


class MechanismDiagnostic(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    reason: Literal["matched", "category_gap", "ambiguous", "insufficient_evidence"]
    quote: str | None = Field(default=None, min_length=1, max_length=360)


class Classification(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    evidence_id: str
    category_ids: tuple[str, ...]
    unresolved: bool
    mechanisms: tuple[str, ...] | None = Field(default=None, max_length=5)
    diagnostic: MechanismDiagnostic | None = None


class ClassificationResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    assignments: list[Classification]


def classification_batches(
    taxonomy: Taxonomy, records: Mapping[str, Aspect], *, max_records: int,
) -> list[tuple[dict[str, Aspect], tuple[Category, ...]]]:
    """Plan bounded batches with categories scoped to the same aspect."""
    if max_records < 1:
        raise ValueError("Classification batch size must be positive")
    evidence: dict[Aspect, list[str]] = defaultdict(list)
    for evidence_id, aspect in sorted(records.items()):
        evidence[aspect].append(evidence_id)
    batches = []
    for aspect, evidence_ids in sorted(evidence.items()):
        categories = tuple(category for category in taxonomy.categories if category.aspect == aspect)
        for start in range(0, len(evidence_ids), max_records):
            batch = dict.fromkeys(evidence_ids[start:start + max_records], aspect)
            batches.append((batch, categories))
    return batches


def validate_classification(response_json: str, taxonomy: Taxonomy,
                            batch: Mapping[str, Aspect], *, primary_mechanisms: bool = False,
                            mechanism_texts: Mapping[str, str] | None = None) -> list[Classification]:
    response = ClassificationResponse.model_validate_json(response_json)
    category_aspects = {category.id: category.aspect for category in taxonomy.categories}
    seen = set()
    for assignment in response.assignments:
        evidence_id = assignment.evidence_id
        if evidence_id not in batch or evidence_id in seen:
            raise ValueError("Unknown or duplicate evidence ID")
        seen.add(evidence_id)
        ids = assignment.category_ids
        if assignment.unresolved == bool(ids) or len(set(ids)) != len(ids):
            raise ValueError("Inconsistent classification decision")
        if primary_mechanisms:
            descriptions = assignment.mechanisms or ()
            if batch[evidence_id] == "mechanism" and ids:
                normalized = {" ".join(value.casefold().split()) for value in descriptions}
                if (len(ids) != 1 or not descriptions or len(normalized) != len(descriptions)
                        or any(not 2 <= len(value.split()) <= 5 for value in descriptions)):
                    raise ValueError("Invalid primary mechanism decision")
            elif descriptions:
                raise ValueError("Unexpected mechanism descriptions")
        if mechanism_texts is not None:
            diagnostic = assignment.diagnostic
            if batch[evidence_id] == "mechanism":
                if diagnostic is None or bool(ids) != (diagnostic.reason == "matched"):
                    raise ValueError("Missing or inconsistent mechanism diagnostic")
                quote = " ".join((diagnostic.quote or "").split())
                if (diagnostic.reason != "insufficient_evidence" and not quote
                        or quote and (quote not in mechanism_texts[evidence_id] or "[скрыто]" in quote)):
                    raise ValueError("Mechanism diagnostic quotation is ungrounded")
            elif diagnostic is not None:
                raise ValueError("Unexpected mechanism diagnostic")
        if any(category_aspects.get(category_id) != batch[evidence_id] for category_id in ids):
            raise ValueError("Unknown or mismatched category assignment")
    if seen != batch.keys():
        raise ValueError("Classification result is missing evidence")
    return response.assignments
