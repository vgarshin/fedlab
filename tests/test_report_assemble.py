from core.db import ReportRecovery, ReportTableScanWork
from core.report.assemble import assemble_draft


def test_draft_prefers_complete_grid_and_uses_recovery_for_incomplete_scope():
    fields = {"bank": "ВТБ", "product_type": "Дебетовая карта", "problem": "Нет лимита", "cause": "Правила тарифа"}
    row = {"row_id": "grid", "table": 1, "slide": 1, "all_fields_from_cells": True, "fields": fields}
    items = [ReportTableScanWork(team_id=1, outcome="done", evidence={"rows": [
        row, {**row, "row_id": "fragment", "slide": 2, "all_fields_from_cells": False},
    ]})]
    recoveries = [
        ReportRecovery(id=f"recovery-{slide}", team_id=1, table_number=1, slide=slide, status="complete",
                       result={"rows": [{"table": 1, "fields": {
                           field: {"text": text, "slide": slide} for field, text in fields.items()
                       }}]})
        for slide in (1, 2)
    ]
    manifest = {"source_run_id": 12, "fingerprint": "pinned", "works": [
        {"team_id": 1, "team_name": "Team", "eligibility": "eligible"},
        {"team_id": 2, "team_name": "Unreadable", "eligibility": "unreadable"},
    ]}
    snapshot = assemble_draft(manifest, "scan", items, recoveries, b"Group,Email address\nTeam,a@example.test\n")
    assert snapshot["participation"]["works"] == 2
    assert snapshot["participation"]["coverage"]["distinct_linked_students"] == 1
    assert snapshot["source"]["participation_basis"] == "worksheet_only"
    assert snapshot["source"]["evidence_rows"] == 2
    assert [link["row_id"] for link in snapshot["evidence_links"]] == ["grid", "recovery-2-1"]
    metrics = snapshot["table_metrics"]["benchmark"]
    assert metrics["product_types"]["ranking"][0]["id"] == "debit_card"
    assert metrics["product_types"]["denominator"] == 2
    assert metrics["problems"]["unresolved_row_ids"] == ["grid", "recovery-2-1"]
    assert metrics["coverage"]["work_ids_by_status"]["unreadable"] == ["2"]


def test_attached_roster_uses_worksheet_membership_and_office_region():
    from functools import partial

    from core.db import ReportRoster
    from core.report.glossary import GlossaryData, OfficeMapping, UniversityMapping
    from core.report.participants import Participant, ParticipantSource
    from core.report.roster import collect_roster, roster_key, roster_source

    manifest = {"source_run_id": 12, "fingerprint": "pinned", "works": [
        {"team_id": 1, "team_name": "Moodle team", "eligibility": "eligible"},
    ]}
    source = ParticipantSource("questionnaire", "source", (
        Participant("a@example.test", "Wrong team", "Горно-Алтайский государственный университет", "", ""),
        Participant("outside@example.test", "Moodle team", "Другой вуз", "", ""),
    ))
    payload = collect_roster([source], "fixture-key", 12)
    assert "a@example.test" not in repr(payload)
    assert roster_key("fixture-key", 12, "a@example.test") != roster_key("fixture-key", 13, "a@example.test")
    roster = roster_source(ReportRoster(id="roster-version", payload=payload))
    office = "РОО «Барнаульский»"
    glossary = GlossaryData(
        universities=[UniversityMapping(alias=source.participants[0].university,
                                        university=source.participants[0].university, office=office)],
        offices=[OfficeMapping(office=office, city="Барнаул", region="Алтайский край")],
    )
    worksheet = b"Group,Email address\nMoodle team,A@EXAMPLE.TEST\n"
    snapshot = assemble_draft(manifest, "scan", [], [], worksheet, glossary=glossary, glossary_id="glossary",
                              attached_roster=roster, join_key=partial(roster_key, "fixture-key", 12))
    assert snapshot["source"]["roster_version"] == "roster-version"
    assert snapshot["source"]["participation_basis"] == "worksheet_roster"
    assert snapshot["participation"]["coverage"]["distinct_linked_students"] == 1
    assert snapshot["participation"]["university_labels"][0]["label"] == source.participants[0].university
    assert snapshot["participation"]["regions"] == [
        {"region": "Алтайский край", "teams": 1, "works": 1, "universities": 1, "students": 1},
    ]
    assert "a@example.test" not in repr(snapshot)
