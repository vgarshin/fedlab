"""Parse Report participant sources and summarize import quality without storing them."""

from __future__ import annotations

import csv
import hashlib
import io
from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import Literal
from zipfile import BadZipFile, ZipFile

from defusedxml.common import DefusedXmlException
from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

from core.moodle import parse_worksheet

Source = Literal["questionnaire", "championship"]
MAX_UPLOAD_BYTES = 5 * 1024 * 1024
MAX_EXPANDED_BYTES = 30 * 1024 * 1024
MAX_ROWS = 20_000
MAX_COLUMNS = 128
TEAM_QUESTION = "(Название команды) Введите название своей команды. Напоминаем, что вы можете участвовать в составе команды от 1 до 4 человек"
RESPONSE_FIELDS = ("Выберите ваш вуз", TEAM_QUESTION, "Введите название вашей команды")
QUESTIONNAIRE_FIELDS = ("Email address", "Groups", *RESPONSE_FIELDS)
CHAMPIONSHIP_FIELDS = ("Адрес электронной почты", "Группы", *RESPONSE_FIELDS)


class InvalidParticipantSource(ValueError):
    pass


def label_key(value: str) -> str:
    return " ".join(value.casefold().split())


@dataclass(frozen=True)
class Participant:
    email: str
    groups: str
    university: str
    team: str
    alternate_team: str


@dataclass(frozen=True)
class UniversityLookup:
    university: str
    roo_bg: str
    city_group: str


@dataclass(frozen=True)
class ParticipantSource:
    source: Source
    sha256: str
    participants: tuple[Participant, ...]
    universities: tuple[UniversityLookup, ...] = ()
    roo_cities: tuple[tuple[str, str], ...] = ()

    def preview(self) -> dict:
        emails = Counter(row.email for row in self.participants if row.email)
        universities: dict[str, set[tuple[str, str]]] = defaultdict(set)
        for row in self.universities:
            universities[label_key(row.university)].add((label_key(row.roo_bg), label_key(row.city_group)))
        cities: dict[str, set[str]] = defaultdict(set)
        for code, city in self.roo_cities:
            cities[label_key(code)].add(label_key(city))

        return {
            "source": self.source,
            "sha256": self.sha256,
            "participant_rows": len(self.participants),
            "distinct_emails": len(emails),
            "missing_email_rows": sum(not row.email for row in self.participants),
            "duplicate_email_keys": sum(count > 1 for count in emails.values()),
            "missing_group_rows": sum(not row.groups for row in self.participants),
            "missing_university_rows": sum(not row.university for row in self.participants),
            "university_lookup_rows": len(self.universities),
            "university_conflict_keys": sum(len(values) > 1 for values in universities.values()),
            "roo_city_lookup_rows": len(self.roo_cities),
            "roo_city_conflict_keys": sum(len(values) > 1 for values in cities.values()),
            "university_lookup_coverage": {
                "matched_rows": sum(len(universities.get(label_key(row.university), ())) == 1 for row in self.participants),
                "ambiguous_rows": sum(len(universities.get(label_key(row.university), ())) > 1 for row in self.participants),
                "unmatched_rows": sum(bool(row.university) and label_key(row.university) not in universities
                                      for row in self.participants),
            } if self.source == "championship" else None,
        }


def _columns(headers: tuple[object, ...], required: tuple[str, ...], section: str) -> list[int]:
    if any(headers.count(name) != 1 for name in required):
        raise InvalidParticipantSource(f"Missing or duplicate required column in {section}")
    return [headers.index(name) for name in required]


def _participant(fields: tuple[str, ...]) -> Participant:
    email, groups, university, team, alternate_team = fields
    return Participant(email.casefold(), groups, university, team, alternate_team)


def _questionnaire(raw: bytes) -> tuple[Participant, ...]:
    try:
        rows = csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
        headers = tuple(next(rows, ()))
        columns = _columns(headers, QUESTIONNAIRE_FIELDS, "questionnaire")
        result = []
        for number, row in enumerate(rows, start=1):
            if number > MAX_ROWS:
                raise InvalidParticipantSource("Questionnaire has too many rows")
            if not any(value.strip() for value in row):
                continue
            if len(row) != len(headers):
                raise InvalidParticipantSource("Questionnaire row has an unexpected number of columns")
            result.append(_participant(tuple(row[i].strip() for i in columns)))
        return tuple(result)
    except (UnicodeError, csv.Error):
        raise InvalidParticipantSource("Invalid UTF-8 questionnaire CSV") from None


def _sheet(workbook, name: str, fields: tuple[str, ...]) -> list[tuple[str, ...]]:
    if name not in {sheet.title for sheet in workbook.worksheets}:
        raise InvalidParticipantSource(f"Required sheet is missing: {name}")
    sheet = workbook[name]
    sheet.reset_dimensions()
    rows = sheet.iter_rows(max_col=MAX_COLUMNS)
    columns = _columns(tuple(cell.value for cell in next(rows, ())), fields, name)
    result = []
    for number, row in enumerate(rows, start=1):
        if number > MAX_ROWS:
            raise InvalidParticipantSource(f"Too many rows in {name}")
        if all(cell.value is None for cell in row):
            continue
        selected = [row[i] for i in columns]
        if any(cell.data_type in {"f", "e"} for cell in selected):
            raise InvalidParticipantSource(f"Expected literal values in {name}")
        result.append(tuple(str(cell.value).strip() if cell.value is not None else "" for cell in selected))
    return result


def _open_championship(raw: bytes):
    if len(raw) > MAX_UPLOAD_BYTES:
        raise InvalidParticipantSource("Participant file exceeds the upload size limit")
    with ZipFile(io.BytesIO(raw)) as archive:
        entries = archive.infolist()
        if len(entries) > 1000 or sum(entry.file_size for entry in entries) > MAX_EXPANDED_BYTES:
            raise InvalidParticipantSource("Workbook exceeds the expanded size limit")
    return load_workbook(io.BytesIO(raw), read_only=True, data_only=False, keep_links=False)


def _university_sheets(workbook) -> tuple[tuple[UniversityLookup, ...], tuple[tuple[str, str], ...]]:
    universities = tuple(UniversityLookup(*fields) for fields in
                         _sheet(workbook, "data_roo", ("Название вуза", "РОО/БГ", "Город или БГ"))
                         if fields[0])
    cities = tuple((code, city) for code, city in _sheet(workbook, "РОО_Город", ("РОО", "Город")) if code)
    return universities, cities


def parse_university_sheets(raw: bytes) -> tuple[tuple[UniversityLookup, ...], tuple[tuple[str, str], ...]]:
    """Read only the reference sheets, even when the workbook contains roster data."""
    try:
        workbook = _open_championship(raw)
        try:
            return _university_sheets(workbook)
        finally:
            workbook.close()
    except InvalidParticipantSource:
        raise
    except (BadZipFile, DefusedXmlException, InvalidFileException, OSError, ValueError,
            KeyError, TypeError, SyntaxError, IndexError):
        raise InvalidParticipantSource("Invalid championship XLSX workbook") from None


def _championship(raw: bytes, digest: str) -> ParticipantSource:
    workbook = _open_championship(raw)
    try:
        participants = tuple(_participant(fields) for fields in _sheet(workbook, "Ответы", CHAMPIONSHIP_FIELDS))
        universities, cities = _university_sheets(workbook)
        return ParticipantSource("championship", digest, participants, universities, cities)
    finally:
        workbook.close()


def parse_participant_source(source: Source, raw: bytes) -> ParticipantSource:
    if len(raw) > MAX_UPLOAD_BYTES:
        raise InvalidParticipantSource("Participant file exceeds the upload size limit")
    digest = hashlib.sha256(raw).hexdigest()
    if source == "questionnaire":
        return ParticipantSource(source, digest, _questionnaire(raw))
    if source == "championship":
        try:
            return _championship(raw, digest)
        except InvalidParticipantSource:
            raise
        except (BadZipFile, DefusedXmlException, InvalidFileException, OSError, ValueError,
                KeyError, TypeError, SyntaxError, IndexError):
            raise InvalidParticipantSource("Invalid championship XLSX workbook") from None
    raise InvalidParticipantSource("Unknown participant source")


def universities_from_worksheet(raw: bytes) -> ParticipantSource | None:
    """Use university names when explicitly present in the grading worksheet."""
    participants = []
    for row in parse_worksheet(raw):
        fields = {label_key(key): value.strip() for key, value in row.items()
                  if isinstance(key, str) and isinstance(value, str)}
        email = fields.get("email address") or fields.get("email")
        university = (fields.get("university") or fields.get("institution") or fields.get("вуз")
                      or fields.get("выберите ваш вуз"))
        if email and university:
            participants.append(Participant(email.casefold(), fields.get("group", ""), university, "", ""))
    return ParticipantSource("questionnaire", hashlib.sha256(raw).hexdigest(), tuple(participants)) if participants else None
