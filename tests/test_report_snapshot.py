from core.report.extraction import CitedValue, ExtractedRow
from core.report.metrics import WorkCoverage
from core.report.snapshot import WorkRow, build_draft_snapshot
from core.report.taxonomy import Category, Classification, Taxonomy, build_corpus


def test_snapshot_pins_rankings_and_marks_unreviewed_tables():
    row = ExtractedRow(table=1, fields={
        "bank": CitedValue(text="ВТБ", slide=1),
        "product_type": None,
        "problem": CitedValue(text="Нет лимитов", slide=1),
        "cause": None,
    })
    corpus = build_corpus({"row": row})
    label = Category(id="limits", aspect="problem", name="Limits", definition="Missing limits",
                     example_ids=(corpus[0].evidence_id,))
    options = {
        "taxonomy": Taxonomy(categories=(label,)),
        "work_rows": {"row": WorkRow("work", row)},
        "works": [WorkCoverage("work", "partial", "not_reviewed", "not_reviewed")],
        "classifications": [Classification(evidence_id=corpus[0].evidence_id, category_ids=("limits",),
                                           unresolved=False)],
        "participation": {"teams": 2}, "source": {"run_id": 12},
    }
    snapshot = build_draft_snapshot(**options)
    assert snapshot["status"] == "draft"
    assert snapshot["snapshot_id"] == build_draft_snapshot(**options)["snapshot_id"]
    assert snapshot["table_metrics"]["benchmark"]["problems"]["ranking"][0]["row_ids"] == ["row"]
    assert snapshot["table_metrics"]["ideas"]["coverage"]["work_ids_by_status"]["not_reviewed"] == ["work"]
    assert snapshot["participation"]["teams"] == 2


def test_snapshot_recognizes_short_promotion_goal_without_matching_substrings():
    values = {
        "explicit": "Повышение частоты использования.",
        "other": "Повышение частоты использования или рост продаж",
    }
    snapshot = build_draft_snapshot(
        taxonomy=Taxonomy(categories=()), classifications=[], participation={},
        works=[WorkCoverage("work", "not_reviewed", "not_reviewed", "partial")],
        work_rows={key: WorkRow("work", ExtractedRow(
            table=3, fields={"goal": CitedValue(text=value, slide=2)},
        )) for key, value in values.items()},
        source={"run_id": 12},
    )
    goals = snapshot["table_metrics"]["promotions"]["goals"]
    assert goals["ranking"][0]["id"] == "increase_frequency"
    assert goals["ranking"][0]["row_ids"] == ["explicit"]
    assert goals["unresolved_row_ids"] == ["other"]


def test_primary_mechanisms_count_products_and_distinct_works():
    from core.report.taxonomy import MECHANISM_POLICY
    from core.report.unresolved import topic_cases

    with_function = ExtractedRow(table=2, fields={
        "product_type": CitedValue(text="Карта", slide=2),
        "uniqueness": CitedValue(text="Календарь предупреждает о списании", slide=2),
    })
    title_only = ExtractedRow(table=2, fields={
        "product_type": CitedValue(text="Карта с календарём", slide=2),
    })
    rows = {
        "one": WorkRow("team-a", with_function),
        "two": WorkRow("team-a", with_function),
        "three": WorkRow("team-b", with_function),
        "four": WorkRow("team-b", title_only),
    }
    mechanism, = [item for item in build_corpus(
        {key: value.evidence for key, value in rows.items()}, primary_mechanisms=True,
    ) if item.aspect == "mechanism"]
    assert mechanism.text == "Календарь предупреждает о списании"
    category = Category(id="subscriptions", aspect="mechanism", name="Контроль подписок",
                        definition="Клиент видит предстоящие платежи.", example_ids=(mechanism.evidence_id,))
    snapshot = build_draft_snapshot(
        taxonomy=Taxonomy(categories=(category,)), work_rows=rows,
        works=[WorkCoverage(key, "not_reviewed", "partial", "not_reviewed") for key in ("team-a", "team-b")],
        classifications=[Classification(evidence_id=mechanism.evidence_id, category_ids=(category.id,),
                                        unresolved=False, mechanisms=("Календарь списаний",))],
        participation={}, source={"mechanism_policy": MECHANISM_POLICY},
    )
    metric = snapshot["table_metrics"]["ideas"]["mechanisms"]
    entry, = metric["ranking"]
    assert entry["count"] == 3
    assert entry["work_count"] == 2
    assert entry["share_pct"] == 75
    assert entry["mechanisms"] == ["Календарь списаний"]
    assert len(entry["examples"]) == 1
    assert metric["unresolved_row_ids"] == ["four"]
    case, = [case for case in topic_cases(snapshot["table_metrics"], rows, primary_mechanisms=True)
             if case.metric == "mechanisms"]
    assert case.fields == {}


def test_grounded_primary_mechanisms_preserve_reasons_and_source_quotes():
    import io
    import json
    import pytest
    from openpyxl import load_workbook
    from core.report.export import export_xlsx
    from core.report.taxonomy import GROUNDED_MECHANISM_POLICY, validate_classification

    source = "Бот напоминает о подписке за два дня."
    evidence = ExtractedRow(table=2, fields={"uniqueness": CitedValue(text=source, slide=4)})
    rows = {
        "match": WorkRow("work", evidence),
        "missing": WorkRow("work", ExtractedRow(table=2, fields={"uniqueness": None})),
        "protected": WorkRow("work", ExtractedRow(
            table=2, fields={"uniqueness": CitedValue(text="Бот [скрыто] напоминает", slide=4)},
        )),
    }
    record, = build_corpus({"match": evidence}, primary_mechanisms=True)
    label = Category(id="subscriptions", aspect="mechanism", name="Контроль подписок",
                     definition="Клиент видит предстоящие платежи.", example_ids=(record.evidence_id,))
    taxonomy = Taxonomy(categories=(label,))
    raw = {"evidence_id": record.evidence_id, "category_ids": [label.id], "unresolved": False,
           "mechanisms": ["Напоминание о подписке"],
           "diagnostic": {"reason": "matched", "quote": "напоминает о подписке за два дня"}}

    def validate(payload):
        return validate_classification(json.dumps({"assignments": [payload]}), taxonomy,
                                       {record.evidence_id: "mechanism"}, primary_mechanisms=True,
                                       mechanism_texts={record.evidence_id: source})

    assignments = validate(raw)
    with pytest.raises(ValueError, match="ungrounded"):
        validate({**raw, "diagnostic": {"reason": "matched", "quote": "отключает подписку"}})
    with pytest.raises(ValueError, match="inconsistent"):
        validate({**raw, "diagnostic": {"reason": "category_gap", "quote": source}})

    snapshot = build_draft_snapshot(
        taxonomy=taxonomy, work_rows=rows,
        works=[WorkCoverage("work", "not_reviewed", "partial", "not_reviewed")],
        classifications=assignments,
        participation={"teams": 1, "works": 1, "university_labels": [], "regions": [], "federal_districts": [],
                       "coverage": {"distinct_linked_students": 0, "students_with_office_region": 0}},
        source={"run_id": 12, "evidence_works": 1, "evidence_rows": 3, "mechanism_policy": GROUNDED_MECHANISM_POLICY},
    )
    decisions = {row["row_id"]: row for row in snapshot["mechanism_decisions"]}
    assert decisions["match"] == {
        "row_id": "match", "reason": "matched", "slide": 4,
        "quote": "напоминает о подписке за два дня", "category_id": "subscriptions",
    }
    assert decisions["missing"]["reason"] == "missing_source"
    assert decisions["protected"]["reason"] == "protected_source"

    out = io.BytesIO()
    export_xlsx(snapshot, out)
    workbook = load_workbook(out, read_only=True)
    by_row = {row[0]: row for row in list(workbook["Основания по механикам"].values)[1:]}
    assert by_row["match"][5] == "напоминает о подписке за два дня"
    assert by_row["protected"][4] == "Текст скрыт"
    assert list(workbook["Примеры механик"].values)[1][2] == "Да"


def test_semantic_product_type_prefers_explicit_card_type_to_audience():
    categories = (
        Category(id="debit", aspect="product_type", name="Дебетовая карта", definition="Расчётная карта", example_ids=()),
        Category(id="credit", aspect="product_type", name="Кредитная карта", definition="Карта с кредитом", example_ids=()),
        Category(id="youth", aspect="product_type", name="Молодёжная карта", definition="Карта для молодёжи", example_ids=()),
    )
    cases = {
        "explicit": ("Сбер", 'Дебетовая карта «Молодёжная карта»', ("debit", "youth")),
        "audience_prefix": ("Сбер", "Молодёжная кредитная карта", ("youth",)),
        "audience_middle": ("ВТБ", "Дебетовая молодёжная карта", ("youth",)),
        "brand": ("Альфа-Банк", "Альфа‑Карта", ()),
        "different_bank": ("Сбер", "Альфа-Карта", ()),
        "genuine_conflict": ("Альфа-Банк", "Дебетовая карта или кредитная карта", ("debit", "credit")),
        "related_product": ("Альфа-Банк", "Сервис для держателей дебетовых карт", ()),
    }
    rows = {
        key: WorkRow("work", ExtractedRow(table=1, fields={
            "bank": CitedValue(text=bank, slide=2),
            "product_type": CitedValue(text=text, slide=2),
        }))
        for key, (bank, text, _) in cases.items()
    }
    corpus = build_corpus({key: row.evidence for key, row in rows.items()})
    assignments = [
        Classification(evidence_id=record.evidence_id, category_ids=cases[record.row_ids[0]][2],
                       unresolved=not cases[record.row_ids[0]][2])
        for record in corpus
    ]
    snapshot = build_draft_snapshot(
        taxonomy=Taxonomy(categories=categories), work_rows=rows,
        works=[WorkCoverage("work", "partial", "not_reviewed", "not_reviewed")],
        classifications=assignments, participation={}, source={"classification_mode": "semantic"},
    )
    metric = snapshot["table_metrics"]["benchmark"]["product_types"]
    assert [(entry["id"], entry["row_ids"]) for entry in metric["ranking"]] == [
        ("debit", ["audience_middle", "brand", "explicit"]),
        ("credit", ["audience_prefix"]),
    ]
    assert set(metric["unresolved_row_ids"]) == {"genuine_conflict", "different_bank", "related_product"}
