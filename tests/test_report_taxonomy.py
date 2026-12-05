import json

import pytest

from core.report.extraction import CitedValue, ExtractedRow
from core.report.taxonomy import build_corpus, classification_batches, validate_classification, validate_taxonomy

CORPUS = {"p1": "problem", "p2": "problem", "c1": "cause"}
CATEGORY = {"id": "budget", "aspect": "problem", "name": "Бюджет", "definition": "Планирование трат",
            "example_ids": ["p1"]}


def test_taxonomy_requires_examples_with_matching_aspect():
    good = validate_taxonomy(json.dumps({"categories": [CATEGORY]}), CORPUS)
    assert good.fingerprint() == validate_taxonomy(json.dumps({"categories": [CATEGORY]}), CORPUS).fingerprint()
    with pytest.raises(ValueError, match="mismatched example"):
        validate_taxonomy(json.dumps({"categories": [{**CATEGORY, "example_ids": ["c1"]}]}), CORPUS)


def test_classification_requires_complete_batch_and_valid_labels():
    taxonomy = validate_taxonomy(json.dumps({"categories": [CATEGORY]}), CORPUS)
    assignments = [
        {"evidence_id": "p1", "category_ids": ["budget"], "unresolved": False},
        {"evidence_id": "p2", "category_ids": [], "unresolved": True},
    ]
    batch = {"p1": "problem", "p2": "problem"}
    assert len(validate_classification(json.dumps({"assignments": assignments}), taxonomy, batch)) == 2
    with pytest.raises(ValueError, match="missing evidence"):
        validate_classification(json.dumps({"assignments": assignments[:1]}), taxonomy, batch)
    with pytest.raises(ValueError, match="mismatched category"):
        validate_classification(json.dumps({"assignments": assignments}), taxonomy, {**batch, "p1": "cause"})


def test_batches_scope_categories_to_one_aspect_and_respect_limit():
    cause = {**CATEGORY, "id": "cause_budget", "aspect": "cause", "example_ids": ["c1"]}
    taxonomy = validate_taxonomy(json.dumps({"categories": [CATEGORY, cause]}), CORPUS)
    batches = classification_batches(taxonomy, CORPUS, max_records=1)
    assert [(batch, [category.id for category in categories]) for batch, categories in batches] == [
        ({"c1": "cause"}, ["cause_budget"]),
        ({"p1": "problem"}, ["budget"]),
        ({"p2": "problem"}, ["budget"]),
    ]


def test_mechanism_corpus_keeps_same_row_context_and_deduplicates_sources():
    row = ExtractedRow(table=2, fields={
        "product_type": CitedValue(text="Дебетовая карта", slide=2),
        "age": CitedValue(text="14–17", slide=2),
        "uniqueness": CitedValue(text="Расходы по целям", slide=2),
    })
    corpus = build_corpus({"row2": row, "row1": row})
    mechanism = next(record for record in corpus if record.aspect == "mechanism")
    assert mechanism.text == "Дебетовая карта\nРасходы по целям"
    assert mechanism.row_ids == ("row1", "row2")
    assert len(corpus) == 2

def test_context_keeps_identical_causes_separate_and_omits_redacted_fields():
    from core.report.extraction import CitedValue, ExtractedRow
    from core.report.taxonomy import build_corpus

    def row(problem, product):
        return ExtractedRow(table=1, fields={
            "cause": CitedValue(text="Нет регулярных платежей", slide=1),
            "problem": CitedValue(text=problem, slide=1),
            "product_type": CitedValue(text=product, slide=1),
        })

    rows = {"one": row("Нет общего бюджета", "Переводы"),
            "two": row("Просрочка взносов", "[скрыто]")}
    assert len([r for r in build_corpus(rows) if r.aspect == "cause"]) == 1
    contextual = {r.row_ids[0]: dict(r.context) for r in build_corpus(rows, contextual=True) if r.aspect == "cause"}
    assert contextual == {
        "one": {"product_type": "Переводы", "problem": "Нет общего бюджета"},
        "two": {"problem": "Просрочка взносов"},
    }

def test_discovery_sample_covers_more_than_four_distinct_works():
    from core.report.extraction import CitedValue, ExtractedRow
    from core.report.snapshot import WorkRow
    from core.report.taxonomy_job import taxonomy_sample

    rows = {
        str(index): WorkRow(str(index), ExtractedRow(table=1, fields={
            "problem": CitedValue(text=f"Разная проблема {index}", slide=2),
        }))
        for index in range(10)
    }
    sample = taxonomy_sample(rows, set(), None)
    assert len(sample) == 8
    assert len({record["text"] for record in sample}) == 8

def test_discovery_keeps_grounded_categories_from_mixed_reply():
    import json
    from core.report.taxonomy_job import validated_proposal

    item = {"id": "limits", "aspect": "problem", "name": "Лимит", "definition": "Действует лимит",
            "example_ids": ["e1"]}
    accepted, rejected = validated_proposal(json.dumps({"categories": [
        item,
        {**item, "id": "wrong_aspect", "aspect": "cause"},
        {**item, "id": "invented", "example_ids": ["e9"]},
        item,
    ]}), {"e1": "problem"}, {"e1": "source"}, [], review=False)
    assert accepted == [{**item, "example_ids": ["source"]}]
    assert rejected == 3
