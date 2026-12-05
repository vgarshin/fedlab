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
