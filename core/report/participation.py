"""Provisional participation counts for an explicitly included submission cohort."""

from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from core.moodle import norm_team
from core.report.glossary import GlossaryData
from core.report.office_geography import DISTRICT_BY_REGION, office_location
from core.report.participants import Participant, ParticipantSource, label_key

@dataclass(frozen=True)
class SubmittedWork:
    team_id: int
    team_name: str
    work_id: str


def _unique_team(rows: list[Participant], teams: dict[str, set[int]]) -> tuple[int | None, str]:
    groups = {norm_team(row.groups) for row in rows if row.groups}
    group_matches = {team for name in groups for team in teams.get(name, ())}
    if len(group_matches) == 1 and not any("," in name for name in groups if name not in teams):
        return next(iter(group_matches)), "group"
    if group_matches or any("," in name for name in groups):
        return None, "ambiguous_group"

    answers = {norm_team(value) for row in rows for value in (row.team, row.alternate_team) if value}
    answer_matches = {team for name in answers for team in teams.get(name, ())}
    if len(answer_matches) == 1:
        return next(iter(answer_matches)), "team_answer"
    return None, "ambiguous_answer" if answer_matches else "no_team"


def calculate_participation_preview(
    works: Sequence[SubmittedWork], sources: Sequence[ParticipantSource],
    *, worksheet_teams: Mapping[str, set[int]] | None = None,
    glossary: GlossaryData | None = None,
) -> dict:
    """Use exact included-team matches and attribute regions by bank office."""
    teams: dict[str, set[int]] = defaultdict(set)
    works_by_team: dict[int, set[str]] = defaultdict(set)
    for work in works:
        if name := norm_team(work.team_name):
            teams[name].add(work.team_id)
        works_by_team[work.team_id].add(work.work_id)

    by_email: dict[str, list[Participant]] = defaultdict(list)
    missing_email_rows = 0
    for source in sources:
        for row in source.participants:
            if row.email:
                by_email[row.email].append(row)
            else:
                missing_email_rows += 1

    linkage: Counter[str] = Counter()
    linked_teams = set()
    university_labels: dict[str, set[str]] = defaultdict(set)
    university_teams: dict[str, set[int]] = defaultdict(set)
    university_students: Counter[str] = Counter()
    university_gaps: Counter[str] = Counter()
    university_lookup: dict[str, set[tuple[str, str]]] = defaultdict(set)
    office_cities: dict[str, set[str]] = defaultdict(set)
    region_teams: dict[str, set[int]] = defaultdict(set)
    region_universities: dict[str, set[str]] = defaultdict(set)
    region_students: Counter[str] = Counter()
    aliases = {label_key(row.alias): row for row in glossary.universities} if glossary is not None else {}
    glossary_offices = {norm_team(row.office): row for row in glossary.offices} if glossary is not None else {}
    for source in sources:
        for entry in source.universities:
            university_lookup[label_key(entry.university)].add((label_key(entry.roo_bg), label_key(entry.city_group)))
        for office, city in source.roo_cities:
            office_cities[norm_team(office)].add(label_key(city))
    worksheet_keys = set(worksheet_teams or ())
    for email in sorted(by_email.keys() | worksheet_keys):
        rows = by_email.get(email, [])
        if worksheet_teams is None:
            team, method = _unique_team(rows, teams)
        else:
            matches = worksheet_teams.get(email, set())
            team = next(iter(matches)) if len(matches) == 1 else None
            method = "worksheet" if team is not None else "ambiguous_group" if matches else "no_team"
        linkage[method] += 1
        if team is None:
            continue
        linked_teams.add(team)
        raw_labels = {row.university for row in rows if row.university}
        aliases_found = [aliases[label_key(label)] for label in raw_labels if label_key(label) in aliases]
        labels = {aliases[label_key(label)].university if label_key(label) in aliases else label for label in raw_labels}
        keys = {label_key(label) for label in labels}
        if len(keys) != 1:
            university_gaps["conflicting" if keys else "missing"] += 1
            continue
        key = next(iter(keys))
        university_labels[key].update(labels)
        university_teams[key].add(team)
        university_students[key] += 1
        candidates = len(university_lookup[key])
        offices = {norm_team(office) for office, _ in university_lookup[key]}
        if glossary is not None:
            offices = {norm_team(row.office) for row in aliases_found}
            candidates = len(offices) if aliases_found else 0
        if candidates != 1:
            university_gaps["ambiguous_lookup" if candidates else "unmatched_lookup"] += 1

        if len(offices) != 1 or "" in offices:
            continue
        office_key = next(iter(offices))
        if glossary is not None:
            entry = glossary_offices.get(office_key)
            region = entry.region if entry else ""
        else:
            location = office_location(office_key, office_cities)
            region = location[1] if location else ""
        if region:
            region_teams[region].add(team)
            region_universities[region].add(key)
            region_students[region] += 1

    district_teams: dict[str, set[int]] = defaultdict(set)
    district_universities: dict[str, set[str]] = defaultdict(set)
    district_students: Counter[str] = Counter()
    districts = ({row.region: row.district for row in glossary.offices if row.region}
                 if glossary is not None else DISTRICT_BY_REGION)
    for region, teams_in_region in region_teams.items():
        if district := districts.get(region):
            district_teams[district].update(teams_in_region)
            district_universities[district].update(region_universities[region])
            district_students[district] += region_students[region]

    def work_count(team_ids: set[int]) -> int:
        return len({work for team in team_ids for work in works_by_team[team]})

    linked_students = linkage["worksheet"] + linkage["group"] + linkage["team_answer"]
    teams_with_region = set().union(*region_teams.values())
    teams_with_district = set().union(*district_teams.values())
    return {
        "teams": len(works_by_team),
        "works": len({work.work_id for work in works}),
        "region_basis": "roo_bg_office",
        "regions": [
            {"region": region, "teams": len(team_ids),
             "works": work_count(team_ids),
             "universities": len(region_universities[region]), "students": region_students[region]}
            for region, team_ids in sorted(region_teams.items())
        ],
        "federal_districts": [
            {"district": district, "teams": len(team_ids), "works": work_count(team_ids),
             "universities": len(district_universities[district]), "students": district_students[district]}
            for district, team_ids in sorted(district_teams.items())
        ],
        "coverage": {
            "distinct_roster_emails": len(by_email),
            "missing_email_rows": missing_email_rows,
            "linked_teams": len(linked_teams),
            "linked_works": work_count(linked_teams),
            "teams_with_office_region": len(teams_with_region),
            "works_with_office_region": work_count(teams_with_region),
            "teams_with_federal_district": len(teams_with_district),
            "works_with_federal_district": work_count(teams_with_district),
            "students_with_federal_district": district_students.total(),
            "distinct_linked_students": linked_students,
            "students_with_office_region": region_students.total(),
            "students_without_office_region": linked_students - region_students.total(),
            "linkage": {key: linkage[key] for key in
                        ("worksheet", "group", "team_answer", "ambiguous_group", "ambiguous_answer", "no_team")},
            "missing_university_students": university_gaps["missing"],
            "conflicting_university_students": university_gaps["conflicting"],
            "unmatched_university_lookup_students": university_gaps["unmatched_lookup"],
            "ambiguous_university_lookup_students": university_gaps["ambiguous_lookup"],
        },
        "university_labels": [
            {"label": min(university_labels[key]), "teams": len(university_teams[key]),
             "students": university_students[key]}
            for key in sorted(university_labels)
        ],
    }
