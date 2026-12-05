import json

import pytest

from core.report.extraction import validate_extraction


PAGES = {1: "ВТБ\nДебетовая карта\nНет лимитов\nПравила тарифа", 2: "Сбер"}


def response(**overrides):
    fields = {
        "bank": {"text": "ВТБ", "slide": 1},
        "product_type": {"text": "Дебетовая карта", "slide": 1},
        "problem": {"text": "Нет лимитов", "slide": 1},
        "cause": None,
    }
    fields.update(overrides)
    return json.dumps({"rows": [{"table": 1, "fields": fields}]})


def test_accepts_grounded_row_with_explicit_unknown():
    rows = validate_extraction(response(), PAGES).rows
    assert rows[0].fields["bank"].slide == 1
    assert rows[0].fields["cause"] is None


def test_rejects_grounded_quote_from_wrong_table_scope():
    with pytest.raises(ValueError, match="outside its table scope"):
        validate_extraction(response(), PAGES, table_by_slide={1: 2, 2: 1})


def test_rejects_redaction_marker_as_evidence():
    with pytest.raises(ValueError, match="Ungrounded field bank"):
        validate_extraction(response(bank={"text": "[скрыто]", "slide": 2}), {**PAGES, 2: "[скрыто]"})


@pytest.mark.parametrize("overrides,error", [
    ({"bank": {"text": "Сбер", "slide": 1}}, "Ungrounded field bank"),
    ({"cause": {"text": "Правила тарифа", "slide": 3}}, "Ungrounded field cause"),
    ({"problem": {"text": " ", "slide": 1}}, "Ungrounded field problem"),
    ({"extra": None}, "Incorrect field set"),
    (dict.fromkeys(["bank", "product_type", "problem", "cause"]), "Empty row"),
])
def test_rejects_invalid_extraction(overrides, error):
    with pytest.raises(ValueError, match=error):
        validate_extraction(response(**overrides), PAGES)
