"""Versioned university names and office-based geography for Report."""

from __future__ import annotations

from collections import defaultdict

from pydantic import BaseModel, ConfigDict, Field, model_validator

from core.db import AppSetting, ReportGlossary
from core.manifest import hash_obj
from core.moodle import norm_team
from core.report.office_geography import DISTRICT_BY_REGION, office_location
from core.report.participants import label_key, parse_university_sheets

ACTIVE_KEY = "report.glossary"


class UniversityMapping(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    alias: str = Field(min_length=1, max_length=400)
    university: str = Field(min_length=1, max_length=400)
    office: str = Field(default="", max_length=200)


class OfficeMapping(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    office: str = Field(min_length=1, max_length=200)
    city: str = Field(default="", max_length=200)
    region: str = Field(default="", max_length=200)
    district: str = Field(default="", max_length=200)

    @model_validator(mode="after")
    def check_district(self):
        if self.district and not self.region:
            raise ValueError(f"Office '{self.office}' needs a region before assigning a district.")
        return self


class GlossaryData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    universities: list[UniversityMapping] = Field(max_length=5_000)
    offices: list[OfficeMapping] = Field(max_length=2_000)

    @model_validator(mode="after")
    def check_mappings(self):
        aliases = set()
        offices = set()
        regions = {}
        for row in self.universities:
            key = label_key(row.alias)
            if key in aliases:
                raise ValueError(f"Duplicate university alias: {row.alias}")
            aliases.add(key)
        for row in self.offices:
            key = norm_team(row.office)
            if key in offices:
                raise ValueError(f"Duplicate office: {row.office}")
            offices.add(key)
            if row.region:
                region_key = label_key(row.region)
                if region_key in regions and regions[region_key] != (row.region, row.district):
                    raise ValueError(f"Region and district must be consistent across offices: {row.region}")
                regions[region_key] = (row.region, row.district)
        if any(row.office and norm_team(row.office) not in offices for row in self.universities):
            raise ValueError("A university references an office that is missing from the glossary.")
        return self

    def versioned_payload(self) -> dict:
        return {
            "universities": [row.model_dump() for row in sorted(self.universities, key=lambda row: label_key(row.alias))],
            "offices": [row.model_dump() for row in sorted(self.offices, key=lambda row: norm_team(row.office))],
        }

    def fingerprint(self) -> str:
        return hash_obj(self.versioned_payload())


def glossary_from_workbook(raw: bytes) -> GlossaryData:
    universities, cities = parse_university_sheets(raw)
    hints: dict[str, set[str]] = defaultdict(set)
    office_names = {}
    for office, city in cities:
        key = norm_team(office)
        office_names.setdefault(key, office)
        hints[key].add(label_key(city))
    for row in universities:
        if row.roo_bg:
            office_names.setdefault(norm_team(row.roo_bg), row.roo_bg)
    locations = []
    for key, office in sorted(office_names.items()):
        location = office_location(key, hints)
        city, region = location or ("", "")
        locations.append(OfficeMapping(office=office, city=city, region=region, district=DISTRICT_BY_REGION.get(region, "")))
    return GlossaryData(universities=[
        UniversityMapping(alias=row.university, university=row.university, office=row.roo_bg) for row in universities
    ], offices=locations)


async def active_glossary(db) -> tuple[str | None, GlossaryData | None]:
    setting = await db.get(AppSetting, ACTIVE_KEY)
    row = await db.get(ReportGlossary, setting.value) if setting and isinstance(setting.value, str) else None
    return (row.id, GlossaryData.model_validate(row.payload)) if row else (None, None)
