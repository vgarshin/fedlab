import pytest

from core.report.metrics import BenchmarkRow, IdeaRow, PromotionRow, WorkCoverage, calculate_table_metrics, row_match_coverage


def test_report_metrics_preserve_evidence_and_denominators():
    works = [
        WorkCoverage("first", "complete", "partial", "complete"),
        WorkCoverage("second", "complete", "missing", "unreadable"),
    ]
    benchmark = [
        BenchmarkRow("b1", "first", "vtb", "card", ("fees", "fees"), ("limits",)),
        BenchmarkRow("b2", "second", "sber", "card", ("fees",), ("rules",)),
        BenchmarkRow("b3", "first", "vtb", "account", ("access",), ()),
        BenchmarkRow("b4", "second", None, None, ("access",), ("rules",)),
        BenchmarkRow("b5", "first", "vtb", "account", ("design",), ("navigation",)),
    ]
    ideas = [
        IdeaRow("i1", "first", "card", ("14–17", "18–22"), ("learning", "rewards")),
        IdeaRow("i2", "first", "account"),
    ]
    promotions = [
        PromotionRow("p1", "first", ("invite",), ("cash",), ("social",), ("acquire", "acquire")),
        PromotionRow("p2", "first", ("buy",), (), ("in_app",), ("retain",)),
    ]
    result = calculate_table_metrics(works, benchmark, ideas, promotions)
    assert result == calculate_table_metrics(works[::-1], benchmark[::-1], ideas[::-1], promotions[::-1])

    banks = result["benchmark"]
    assert banks["by_bank"]["vtb"]["product_types"] == ["account", "card"]
    assert banks["by_bank"]["vtb"]["exclusive_problem_ids"] == ["design"]
    assert banks["by_bank"]["ozon"]["row_count"] == 0
    assert banks["unresolved_bank_row_ids"] == ["b4"]
    assert banks["problems"]["ranking"][1] == {
        "id": "fees", "rank": 1, "count": 2, "share_pct": 40.0, "row_ids": ["b1", "b2"],
    }
    assert banks["causes_by_problem"]["fees"]["ranking"][0]["row_ids"] == ["b1"]
    assert banks["causes_by_problem"]["access"]["unresolved_row_ids"] == ["b3"]
    assert banks["causes_by_product"]["account"]["ranking"][0]["row_ids"] == ["b5"]

    products = result["ideas"]
    assert products["coverage"]["work_ids_by_status"]["missing"] == ["second"]
    assert products["unresolved_age_row_ids"] == ["i2"]
    assert products["product_types_by_age"]["14–17"] == products["product_types_by_age"]["18–22"]
    assert products["product_types_by_age"]["23–25"]["denominator"] == 0
    assert [entry["share_pct"] for entry in products["mechanisms"]["ranking"]] == [50, 50]

    offers = result["promotions"]
    assert offers["coverage"]["work_ids_by_status"]["unreadable"] == ["second"]
    assert offers["benefits"]["unresolved_row_ids"] == ["p2"]
    assert offers["triggers"]["unresolved_row_ids"] == []
    assert [entry["count"] for entry in offers["goals"]["ranking"]] == [1, 1, 0]


def test_top_five_includes_all_ties_at_cutoff():
    work = WorkCoverage("work", "complete", "missing", "missing")
    rows = [BenchmarkRow(str(i), "work", "vtb", f"product-{i}") for i in range(6)]
    metrics = calculate_table_metrics([work], rows, [], [])
    assert len(metrics["benchmark"]["product_types"]["top"]) == 6


def test_empty_cohort_has_unknown_goal_shares():
    metrics = calculate_table_metrics([], [], [], [])
    assert metrics["promotions"]["goals"]["denominator"] == 0
    assert [entry["share_pct"] for entry in metrics["promotions"]["goals"]["ranking"]] == [None] * 3


def test_row_match_coverage_counts_each_row_once_on_any_primary_metric():
    work = WorkCoverage("work", "partial", "partial", "partial")
    benchmark = [
        BenchmarkRow("product-only", "work", "vtb", "card"),
        BenchmarkRow("multi", "work", "vtb", "card", ("fees", "access"), ("limits",)),
        BenchmarkRow("bank-only", "work", "vtb"),
        BenchmarkRow("cause-only", "work", None, causes=("limits",)),
    ]
    ideas = [IdeaRow("age-only", "work", age_bands=("14–17",)), IdeaRow("idea", "work", mechanisms=("saving",))]
    promotions = [PromotionRow("goal-only", "work", goals=("retain",)), PromotionRow("unmatched", "work")]
    metrics = calculate_table_metrics([work], benchmark, ideas, promotions)
    links = [{"row_id": row.row_id, "team_id": 45} for row in [*benchmark, *ideas, *promotions]]
    matches = row_match_coverage(metrics, works_total=2, evidence_links=links)
    assert matches["overall"] == {"rows": 8, "matched": 5, "unmatched": 3}
    assert matches["tables"]["benchmark"] == {"rows": 4, "matched": 3, "unmatched": 1}
    assert matches["by_bank"]["vtb"] == {"rows": 3, "matched": 2, "unmatched": 1}
    assert matches["works"] == {"total": 2, "matched": 1, "unmatched": 1}
    assert "works" not in row_match_coverage(metrics, works_total=2, evidence_links=links[1:])


def test_report_metrics_reject_unusable_evidence():
    work = WorkCoverage("work", "complete", "missing", "complete")
    benchmark = BenchmarkRow("row", "work")
    with pytest.raises(ValueError, match="Duplicate report work"):
        calculate_table_metrics([work, work], [], [], [])
    with pytest.raises(ValueError, match="Duplicate report row"):
        calculate_table_metrics([work], [benchmark], [], [PromotionRow("row", "work")])
    with pytest.raises(ValueError, match="no eligible work"):
        calculate_table_metrics([work], [], [IdeaRow("idea", "work")], [])
    with pytest.raises(ValueError, match="Invalid promotion goal"):
        calculate_table_metrics([work], [], [], [PromotionRow("promo", "work", goals=("unknown",))])
