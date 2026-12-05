from core.report.evidence import compare_reference_rows, invalid_evidence_fields


def test_grounded_quotation_handles_line_breaks_and_requires_cited_slide():
    pages = {1: "Молодёжная\nкарта", 2: "Фактическая причина"}
    assert invalid_evidence_fields({"product": "Молодёжная карта", "notes": None}, [1], pages) == ()
    assert invalid_evidence_fields({"cause": "Фактическая причина"}, [1], pages) == ("cause",)
    assert invalid_evidence_fields({"cause": "Придуманная причина"}, [1, 2], pages) == ("cause",)


def test_grounding_rejects_missing_slides_and_cross_slide_quotes():
    pages = {1: "Тип", 2: "продукта"}
    assert invalid_evidence_fields({"quote": "Тип продукта"}, [1, 2], pages) == ("quote",)
    assert invalid_evidence_fields({"quote": "Тип"}, [1, 3], pages) == ("slide_numbers",)
    assert invalid_evidence_fields({"quote": "Тип"}, [], pages) == ("slide_numbers",)


def test_reference_comparison_counts_duplicate_and_split_rows():
    complete = {"bank": "ВТБ", "product": "Молодёжная карта"}
    split = {"bank": "Сбер", "product": "Накопительный счёт"}
    assert compare_reference_rows(
        [complete, split],
        [complete, {"bank": "ВТБ", "product": "Молодёжная\nкарта"}, {"bank": "Сбер"}],
        ("bank", "product"),
    ) == {"matched_rows": 1, "missed_rows": 1, "extra_rows": 2}
