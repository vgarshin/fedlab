"""Read-only source cohort rules for Report."""

from collections import Counter, defaultdict
from collections.abc import Sequence

from core.moodle import norm_team, parse_worksheet
from core.report.participation import SubmittedWork


def table_eligibility(is_pdf: bool, precheck_code: str | None, grade_status: str | None) -> str:
    if precheck_code == "NOT_MACHINE_READABLE":
        return "unreadable"
    if not is_pdf:
        return "non_pdf"
    if grade_status == "EVALUATED":
        return "eligible"
    if grade_status == "DISQUALIFIED":
        return "disqualified"
    return "not_evaluated"


def worksheet_team_memberships(raw: bytes, works: Sequence[SubmittedWork]) -> dict[str, set[int]] | None:
    rows = parse_worksheet(raw)
    if not rows:
        return None
    columns = {key.strip().casefold(): key for key in rows[0] if key}
    email_key = columns.get("email address") or columns.get("email")
    group_key = columns.get("group")
    if not email_key or not group_key:
        return None

    teams: dict[str, set[int]] = defaultdict(set)
    for work in works:
        teams[norm_team(work.team_name)].add(work.team_id)

    memberships: dict[str, set[int]] = defaultdict(set)
    for row in rows:
        email = (row.get(email_key) or "").strip().casefold()
        group = norm_team(row.get(group_key) or "")
        if email and group and group in teams:
            memberships[email].update(teams[group])
    return dict(memberships)


def eligibility_counts(outcomes: Sequence[str]) -> dict[str, int]:
    counts = Counter(outcomes)
    return {key: counts[key] for key in ("eligible", "unreadable", "non_pdf", "disqualified", "not_evaluated")}
