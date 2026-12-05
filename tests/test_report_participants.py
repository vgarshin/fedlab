import csv
import io

import pytest
from openpyxl import Workbook

from core.report import participants
from tests.test_api import H, login, seeded_client


def questionnaire(*rows):
    stream = io.StringIO()
    writer = csv.writer(stream)
    writer.writerow((*participants.QUESTIONNAIRE_FIELDS, "Private field"))
    writer.writerows(rows)
    return stream.getvalue().encode("utf-8-sig")


def championship(*, formula_in_lookup=False):
    workbook = Workbook()
    responses = workbook.active
    responses.title = "Ответы"
    responses.append((*participants.CHAMPIONSHIP_FIELDS, "РОО"))
    responses.append(("one@example.com", "One, Two", "University A", None, None, "=1+1"))
    responses.append(("two@example.com", "Two", "University B"))
    responses.append((None, "Three", "University C"))
    universities = workbook.create_sheet("data_roo")
    universities.append(("Название вуза", "РОО/БГ", "Город или БГ"))
    universities.append(("UNIVERSITY A", "A", "=1+1" if formula_in_lookup else "City A"))
    universities.append(("University B", "B", "City B"))
    universities.append(("university  b", "C", "City C"))
    cities = workbook.create_sheet("РОО_Город")
    cities.append(("РОО", "Город"))
    cities.append(("A", "City A"))
    cities.append(("A", "City B"))
    cities.append(("B",))
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def test_questionnaire_preview_preserves_group_and_counts_duplicate_emails():
    data = questionnaire(
        (" Person@Example.com ", "One, Two", "University A", "", "", "ignored"),
        ("person@example.com", "", "University A", "", "Alternative", ""),
        ("", "", "", "", "", "ignored"),
    )
    source = participants.parse_participant_source("questionnaire", data)
    preview = source.preview()
    assert source.participants[0].groups == "One, Two"
    assert source.participants[1].alternate_team == "Alternative"
    assert preview["participant_rows"] == 3
    assert preview["duplicate_email_keys"] == 1
    assert preview["missing_email_rows"] == 1
    assert preview["sha256"] == participants.parse_participant_source("questionnaire", data).sha256
    assert "person@example.com" not in str(preview)


def test_championship_uses_literal_lookups_and_reports_conflicts():
    preview = participants.parse_participant_source("championship", championship()).preview()
    assert preview["participant_rows"] == 3
    assert preview["university_lookup_coverage"] == {
        "matched_rows": 1, "ambiguous_rows": 1, "unmatched_rows": 1,
    }
    assert preview["roo_city_conflict_keys"] == 1
    assert preview["roo_city_lookup_rows"] == 3
    with pytest.raises(participants.InvalidParticipantSource, match="Expected literal values"):
        participants.parse_participant_source("championship", championship(formula_in_lookup=True))


def test_reject_invalid_headers_and_expanded_workbook(monkeypatch):
    with pytest.raises(participants.InvalidParticipantSource, match="required column"):
        participants.parse_participant_source("questionnaire", b"email,university\na@example.com,X")
    blob = championship()
    monkeypatch.setattr(participants, "MAX_EXPANDED_BYTES", 1)
    with pytest.raises(participants.InvalidParticipantSource, match="expanded size"):
        participants.parse_participant_source("championship", blob)


async def test_preview_requires_admin_and_returns_only_summary(tmp_path):
    client, queue = await seeded_client(tmp_path)
    url = "/api/reports/participant-sources/questionnaire/preview"
    files = {"file": ("questionnaire.csv", questionnaire(("a@example.com", "A", "X", "", "", "")))}
    async with client:
        assert (await client.post(url, files=files, headers=H)).status_code == 401
        await login(client)
        response = await client.post(url, files=files, headers=H)
        assert response.status_code == 200
        assert response.json()["participant_rows"] == 1
        assert "a@example.com" not in response.text
        assert queue.jobs == []
        invalid = await client.post(url, files={"file": ("bad.csv", b"bad")}, headers=H)
        assert invalid.status_code == 422
        assert (await client.post("/api/users", json={"email": "viewer@example.com", "role": "viewer"},
                                  headers=H)).status_code == 201
        client.cookies.clear()
        await login(client, "viewer@example.com")
        assert (await client.post(url, files=files, headers=H)).status_code == 403


async def test_participation_preview_only_counts_included_run_works(tmp_path):
    from core.db import Team

    client, queue = await seeded_client(tmp_path)
    async with client:
        await login(client)
        run_id = (await client.post("/api/runs", json={"name": "Report pilot"}, headers=H)).json()["id"]
        sessions = client._transport.app.state.fedlab.sessions
        async with sessions() as db:
            db.add_all([
                Team(run_id=run_id, slug="two", name="Two", file_key="synthetic.pdf"),
                Team(run_id=run_id, slug="comma", name="One, Two", file_key="literal.pdf"),
                Team(run_id=run_id, slug="three", name="Three"),
            ])
            await db.commit()

        files = {
            "questionnaire": ("q.csv", questionnaire(
                ("two@example.com", "Two", "university b", "", "", ""),
                ("conflict@example.com", "Two", "University A", "", "", ""),
                ("conflict@example.com", "One, Two", "University A", "", "", ""),
                ("fallback@example.com", "", "University A", "", "Two", ""),
            )),
            "championship": ("c.xlsx", championship()),
        }
        response = await client.post(f"/api/reports/runs/{run_id}/participation-preview", files=files, headers=H)
        assert response.status_code == 200
        preview = response.json()
        assert preview["teams"] == preview["works"] == 2
        assert preview["coverage"]["distinct_linked_students"] == 3
        assert preview["coverage"]["linkage"]["ambiguous_group"] == 1
        assert preview["coverage"]["linkage"]["team_answer"] == 1
        assert preview["coverage"]["ambiguous_university_lookup_students"] == 1
        assert preview["university_labels"][0] == {"label": "University A", "students": 2, "teams": 2}
        assert "example.com" not in response.text
        assert queue.jobs == []


def test_same_office_places_both_altai_universities_in_altai_krai():
    from core.report.participation import SubmittedWork, calculate_participation_preview

    names = ("Алтайский государственный университет", "Горно-Алтайский государственный университет")
    office = 'РОО «Барнаульский»'
    workbook = participants.ParticipantSource(
        "championship", "sample",
        tuple(participants.Participant(f"{i}@example.com", "Team", name, "", "")
              for i, name in enumerate(names)),
        tuple(participants.UniversityLookup(name, office, office) for name in names),
        ((office, office),),
    )
    preview = calculate_participation_preview([SubmittedWork(1, "Team", "work")], [workbook])
    assert preview["region_basis"] == "roo_bg_office"
    assert preview["regions"] == [
        {"region": "Алтайский край", "teams": 1, "works": 1, "universities": 2, "students": 2}
    ]
    assert preview["coverage"]["students_without_office_region"] == 0


def test_roo_mapping_works_without_workbook_city_and_bg_requires_city():
    from core.report.office_geography import office_location

    assert office_location('РОО «Чебоксарский»', {}) == ("Чебоксары", "Чувашская Республика")
    assert office_location('РОО «Череповецкий»', {}) == ("Череповец", "Вологодская область")
    assert office_location('БГ «Ленинградская»', {}) is None
    assert office_location("нет ЗП договора", {}) is None


def test_district_rollup_deduplicates_teams_and_works_across_regions():
    from core.report.participation import SubmittedWork, calculate_participation_preview

    offices = ('РОО «Барнаульский»', 'РОО «Томский»')
    workbook = participants.ParticipantSource(
        "championship", "sample",
        tuple(participants.Participant(f"{i}@example.com", "Team", name, "", "")
              for i, name in enumerate(("A", "B"))),
        tuple(participants.UniversityLookup(name, office, office)
              for name, office in zip(("A", "B"), offices, strict=True)),
    )
    preview = calculate_participation_preview(
        [SubmittedWork(1, "Team", "first"), SubmittedWork(1, "Team", "second"), SubmittedWork(2, "Unlinked", "third")],
        [workbook],
    )
    assert len(preview["regions"]) == 2
    assert preview["federal_districts"] == [
        {"district": "Сибирский федеральный округ", "teams": 1, "works": 2, "universities": 2, "students": 2}
    ]
    assert preview["coverage"]["teams_with_office_region"] == 1
    assert preview["coverage"]["works_with_federal_district"] == 2
    assert preview["works"] == 3


async def test_worksheet_membership_and_eligibility_preview(tmp_path):
    from core.db import Run, Team

    client, _ = await seeded_client(tmp_path)
    async with client:
        await login(client)
        run_id = (await client.post("/api/runs", json={"name": "Report pilot"}, headers=H)).json()["id"]
        state = client._transport.app.state.fedlab
        async with state.sessions() as db:
            run = await db.get(Run, run_id)
            run.source = {"worksheet_key": "worksheet.csv"}
            db.add_all([
                Team(run_id=run_id, slug="two", name="Two", file_key="scored.pdf", grade_status="EVALUATED",
                     review_flags=["PARTIALLY_READABLE"]),
                Team(run_id=run_id, slug="three", name="Three", file_key="unreadable.pdf",
                     precheck_code="NOT_MACHINE_READABLE", grade_status="DISQUALIFIED"),
            ])
            await db.commit()
        await state.stores.data.put("worksheet.csv", b"Group,Email address\nTwo,two@example.com\nThree,unknown@example.com\n")
        files = {
            "questionnaire": ("q.csv", questionnaire(
                ("roster-only@example.com", "Two", "University A", "", "", ""),
            )),
            "championship": ("c.xlsx", championship()),
        }
        response = await client.post(f"/api/reports/runs/{run_id}/participation-preview", files=files, headers=H)
        assert response.status_code == 200
        counts = response.json()
        assert counts["membership_source"] == "worksheet"
        assert counts["works"] == 2
        assert counts["table_analysis_eligibility"]["eligible"] == 1
        assert counts["table_analysis_eligibility"]["unreadable"] == 1
        assert counts["coverage"]["linkage"]["worksheet"] == 2
        assert counts["coverage"]["missing_university_students"] == 1
        assert counts["university_labels"] == [{"label": "University B", "students": 1, "teams": 1}]
