"""Version university affiliations using run-scoped pseudonymous join keys."""

import hmac
from collections import defaultdict
from collections.abc import Sequence

from sqlalchemy.ext.asyncio import AsyncSession

from core.db import AppSetting, ReportRoster
from core.report.participants import Participant, ParticipantSource


def roster_pointer(run_id: int) -> str:
    return f"report.roster.{run_id}"


def roster_key(secret: str, run_id: int, email: str = "") -> str:
    message = f"fedlab-report-roster-v1\0{run_id}\0{email.strip().casefold()}"
    return hmac.digest(secret.encode(), message.encode(), "sha256").hex()


def collect_roster(sources: Sequence[ParticipantSource], secret: str, run_id: int) -> dict:
    affiliations: dict[str, set[str]] = defaultdict(set)
    for source in sources:
        for row in source.participants:
            if row.email:
                labels = affiliations[roster_key(secret, run_id, row.email)]
                if row.university:
                    labels.add(row.university)
    return {
        "key_id": roster_key(secret, run_id),
        "affiliations": {key: sorted(labels) for key, labels in affiliations.items()},
    }


def roster_counts(payload: dict) -> dict:
    affiliations = payload["affiliations"]
    return {
        "participants": len(affiliations),
        "with_university": sum(bool(labels) for labels in affiliations.values()),
        "multiple_labels": sum(len(labels) > 1 for labels in affiliations.values()),
    }


def roster_source(version: ReportRoster) -> ParticipantSource:
    return ParticipantSource("questionnaire", version.id, tuple(
        Participant(key, "", label, "", "")
        for key, labels in version.payload["affiliations"].items()
        for label in labels or [""]
    ))


async def active_roster(db: AsyncSession, run_id: int) -> ReportRoster | None:
    pointer = await db.get(AppSetting, roster_pointer(run_id))
    version = await db.get(ReportRoster, pointer.value) if pointer and pointer.value else None
    return version if version and version.run_id == run_id else None
