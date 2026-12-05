"""Model response contract for the Report extraction pilot."""

from collections.abc import Mapping
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from core.report.evidence import invalid_evidence_fields

TABLE_FIELDS = {
    1: ("bank", "product_type", "problem", "cause"),
    2: ("product_type", "age", "uniqueness"),
    3: ("promotion", "channel", "goal"),
}


class CitedValue(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    text: str = Field(min_length=1)
    slide: int = Field(ge=1)


class ExtractedRow(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    table: Literal[1, 2, 3]
    fields: dict[str, CitedValue | None]


class ExtractionResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    rows: list[ExtractedRow]


def validate_extraction(
    response_json: str, pages: Mapping[int, str], *,
    table_by_slide: Mapping[int, int] | None = None,
) -> ExtractionResponse:
    """Reject malformed or ungrounded responses before caching or benchmarking them."""
    result = ExtractionResponse.model_validate_json(response_json)
    for index, row in enumerate(result.rows, start=1):
        if row.fields.keys() != set(TABLE_FIELDS[row.table]):
            raise ValueError(f"Incorrect field set in row {index}")
        if all(value is None for value in row.fields.values()):
            raise ValueError(f"Empty row {index}")
        for field, value in row.fields.items():
            if value is None:
                continue
            if table_by_slide is not None and table_by_slide.get(value.slide) != row.table:
                raise ValueError(f"Field {field} cites a slide outside its table scope in row {index}")
            if (not value.text.strip() or "[скрыто]" in value.text
                    or invalid_evidence_fields({field: value.text}, [value.slide], pages)):
                raise ValueError(f"Ungrounded field {field} in row {index}")
    return result
