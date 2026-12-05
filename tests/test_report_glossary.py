import io

from openpyxl import Workbook

from core.report.assemble import assemble_draft
from core.report.glossary import GlossaryData, glossary_from_workbook
from tests.test_api import H, login, seeded_client


def reference_workbook() -> bytes:
    book = Workbook()
    responses = book.active
    responses.title = "Ответы"
    responses.append(["Email address", "Private field"])
    responses.append(["private@example.test", "=1+1"])
    universities = book.create_sheet("data_roo")
    universities.append(["Название вуза", "РОО/БГ", "Город или БГ"])
    universities.append(["University abbreviation", "РОО «Барнаульский»", "РОО «Барнаульский»"])
    offices = book.create_sheet("РОО_Город")
    offices.append(["РОО", "Город"])
    offices.append(["РОО «Барнаульский»", "РОО «Барнаульский»"])
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


async def test_settings_preview_save_and_activate_immutable_glossary_versions(tmp_path):
    client, _ = await seeded_client(tmp_path)
    async with client:
        await login(client)
        root = "/api/settings/report-glossaries"
        preview = await client.post(root + "/workbook-preview", headers=H,
                                    files={"file": ("sample.xlsx", reference_workbook())})
        assert preview.status_code == 200 and "private@example.test" not in preview.text
        mapped = preview.json()
        assert mapped["offices"][0]["region"] == "Алтайский край"
        assert (await client.get(root)).json() == {"active_id": None, "versions": []}
        first = (await client.post(root, headers=H, json={"name": "First", "glossary": mapped})).json()
        assert (await client.get(root)).json()["active_id"] is None
        await client.put(f"{root}/{first['id']}/activate", headers=H)
        assert (await client.get(root)).json()["active_id"] == first["id"]
        mapped["universities"][0]["university"] = "Canonical University"
        second = (await client.post(root, headers=H, json={"name": "Second", "glossary": mapped})).json()
        assert second["id"] != first["id"]
        assert (await client.get(f"{root}/{first['id']}")).json()["glossary"]["universities"][0]["university"] == "University abbreviation"
        assert (await client.get(root)).json()["active_id"] == first["id"]
        await client.put(f"{root}/{second['id']}/activate", headers=H)
        assert (await client.get(root)).json()["active_id"] == second["id"]


def test_new_report_uses_active_glossary_office_region_and_pins_version():
    glossary = glossary_from_workbook(reference_workbook())
    data = glossary.model_dump()
    data["universities"][0]["university"] = "Canonical University"
    data["offices"][0].update(region="Reviewed region", district="Reviewed district")
    updated = GlossaryData.model_validate(data)
    manifest = {"source_run_id": 12, "fingerprint": "versioned", "works": [
        {"team_id": 1, "team_name": "Team", "eligibility": "eligible"},
    ]}
    worksheet = b"Group,Email address,University\nTeam,member@example.test,University abbreviation\n"
    report = assemble_draft(manifest, "scan", [], [], worksheet,
                            glossary=updated, glossary_id=updated.fingerprint())
    assert report["source"]["glossary_version"] == updated.fingerprint()
    assert report["participation"]["university_labels"] == [{"label": "Canonical University", "teams": 1, "students": 1}]
    assert report["participation"]["regions"][0]["region"] == "Reviewed region"
    assert report["participation"]["federal_districts"][0]["district"] == "Reviewed district"
