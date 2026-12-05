import fitz

from core.report.evidence import invalid_evidence_fields
from core.report.pdf_layout import prepare_slide, prepare_table_cells


def test_prepare_slide_preserves_positions_and_clips_unrelated_text():
    with fitz.open() as doc:
        page = doc.new_page(width=400, height=300)
        page.insert_text((25, 30), "Outside table")
        page.insert_text((25, 80), "First cell\ncontinued")
        page.insert_text((200, 80), "Second cell")
        prepared = prepare_slide(page, clip=(15, 50, 350, 160))
        blocks = prepared.model_input()["blocks"]

    assert len(blocks) == 2
    line_positions = {block[0]["text"]: block[0]["box"][0] for block in blocks}
    assert line_positions == {"First cell": 25.0, "Second cell": 200.0}
    pages = {1: prepared.citation_text()}
    assert invalid_evidence_fields({"value": "First cell continued"}, [1], pages) == ()
    assert invalid_evidence_fields({"value": "continued Second cell"}, [1], pages) == ("value",)
    assert invalid_evidence_fields({"value": "Outside table"}, [1], pages) == ("value",)


def test_prepare_slide_applies_redaction_before_serialization():
    with fitz.open() as doc:
        page = doc.new_page()
        page.insert_text((25, 80), "Sensitive data")
        prepared = prepare_slide(page, redact=lambda text: text.replace("Sensitive", "[hidden]"))
    assert "Sensitive" not in str(prepared.model_input())
    assert "[hidden] data" in prepared.citation_text()


def test_prepare_cells_joins_pdf_blocks_inside_cell_without_joining_columns():
    with fitz.open() as doc:
        page = doc.new_page(width=400, height=300)
        page.insert_text((25, 80), "First line")
        page.insert_text((200, 90), "Other column")
        page.insert_text((25, 115), "Second line")
        prepared = prepare_table_cells(page, [(20, 50, 180, 160), (190, 50, 350, 160)])

    assert prepared.model_input()["cells"][0]["box"] == (20, 50, 180, 160)
    pages = {1: prepared.citation_text()}
    assert invalid_evidence_fields({"value": "First line Second line"}, [1], pages) == ()
    assert invalid_evidence_fields({"value": "Second line Other column"}, [1], pages) == ("value",)
