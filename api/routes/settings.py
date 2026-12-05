"""Admin-editable defaults (models/prompts for NEW runs) and export wording/format."""
from __future__ import annotations

import asyncio
from datetime import timezone
from typing import Annotated, Literal

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import defer

from api.deps import Admin, CurrentUser, Db, SessionAdmin, State
from core import appsettings
from core.db import AppSetting, AuditLog, ModelEntry, PromptVersion, ReportGlossary, ReportRoster, Run
from core.manifest import hash_obj
from core.report.glossary import ACTIVE_KEY, GlossaryData, glossary_from_workbook
from core.report.participants import MAX_UPLOAD_BYTES, InvalidParticipantSource, parse_participant_source
from core.report.roster import collect_roster, roster_counts, roster_key, roster_pointer

router = APIRouter(prefix="/api/settings", tags=["settings"])


class DefaultsPatch(BaseModel):
    grade_model: str | None = None
    detect_model: str | None = None
    grade_prompt: str | None = None
    detect_prompt: str | None = None


class ExportPatch(BaseModel):
    csv_mode: Literal["auto", "comma", "tab", "both"] | None = None
    score_line: str | None = Field(None, min_length=3, max_length=200)
    feedback_header: str | None = Field(None, min_length=1, max_length=200)


class StagesPatch(BaseModel):
    detect_enabled: bool | None = None


class BudgetPatch(BaseModel):
    run_cap_rub: float | None = Field(None, gt=0, le=1_000_000)


class OcrPatch(BaseModel):
    max_pages: int | None = Field(None, ge=1, le=500)


class SettingsPatch(BaseModel):
    ocr: OcrPatch | None = None
    budget: BudgetPatch | None = None
    stages: StagesPatch | None = None
    defaults: DefaultsPatch | None = None
    export: ExportPatch | None = None


@router.get("")
async def get_settings_view(state: State, _: Admin, db: Db) -> dict:
    eff = await appsettings.load(state.sessions, state.settings)
    names = sorted({p.name for p in (await db.execute(select(PromptVersion).where(PromptVersion.status == "published"))).scalars()})
    return {"defaults": eff.defaults.model_dump(), "export": eff.export.model_dump(), "stages": {"detect_enabled": eff.detect_enabled}, "budget": {"run_cap_rub": eff.budget_cap_rub},
            "ocr": {"max_pages": eff.ocr_max_pages, "price_per_page_rub": state.settings.ocr.price_per_page_rub},
            "processing": {"max_upload_mb": state.settings.processing.max_upload_mb},
            "prompt_names": names}


@router.put("")
async def put_settings(body: SettingsPatch, state: State, admin: Admin, db: Db) -> dict:
    if body.defaults:
        vals = body.defaults.model_dump(exclude_none=True)
        for k in ("grade_model", "detect_model"):
            if k in vals:
                m = await db.get(ModelEntry, vals[k])
                if m is None or not m.enabled:
                    raise HTTPException(400, f"{vals[k]} is not an enabled model")
        for k in ("grade_prompt", "detect_prompt"):
            if k in vals and (await db.execute(select(PromptVersion).where(PromptVersion.name == vals[k],
                                                                           PromptVersion.kind != "analytics",
                                                                           PromptVersion.status == "published").limit(1))).scalar_one_or_none() is None:
                raise HTTPException(400, f"no published prompt named {vals[k]}")
        await appsettings.save(db, "defaults", vals, admin.id)
    if body.ocr:
        await appsettings.save(db, "ocr", body.ocr.model_dump(exclude_none=True), admin.id)
    if body.budget:
        await appsettings.save(db, "budget", body.budget.model_dump(exclude_none=True), admin.id)
    if body.stages:
        await appsettings.save(db, "stages", body.stages.model_dump(exclude_none=True), admin.id)
    if body.export:
        await appsettings.save(db, "export", body.export.model_dump(exclude_none=True), admin.id)
    db.add(AuditLog(user_id=admin.id, action="settings", details=body.model_dump(exclude_none=True)))
    await db.commit()
    return await get_settings_view(state, admin, db)


# ---------- cache (LLM answers and OCR pages stored in the data bucket under _cache/)
CACHE_KINDS = {"llm": "_cache/llm/", "ocr": "_cache/ocr/"}


@router.get("/cache")
async def cache_info(state: State, _: Admin) -> dict:
    out = {}
    for kind, prefix in CACHE_KINDS.items():
        metas = await state.stores.data.list_meta(prefix)
        out[kind] = {"objects": len(metas), "bytes": sum(b for _, b in metas)}
    return out


class CacheClear(BaseModel):
    llm: bool = False
    ocr: bool = False
    confirm: str = ""


@router.post("/cache/clear")
async def cache_clear(body: CacheClear, state: State, admin: Admin, db: Db) -> dict:
    """Delete cached LLM answers and/or OCR pages. Stored results of runs are NOT touched."""
    if body.confirm != "CLEAR":
        raise HTTPException(400, "Type CLEAR to confirm")
    if not (body.llm or body.ocr):
        raise HTTPException(400, "Choose what to clear")
    removed = {}
    for kind in ("llm", "ocr"):
        if getattr(body, kind):
            keys_ = await state.stores.data.list(CACHE_KINDS[kind])
            for k in keys_:
                await state.stores.data.delete(k)
            removed[kind] = len(keys_)
    db.add(AuditLog(user_id=admin.id, action="cache_clear", details=removed))
    await db.commit()
    return {"removed": removed}


class SavedGlossaryInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=160)
    glossary: GlossaryData


def _glossary_summary(version: ReportGlossary) -> dict:
    return {"id": version.id, "name": version.name, "created_at": version.created_at}


@router.get("/report-glossaries")
async def report_glossaries(_: SessionAdmin, db: Db) -> dict:
    pointer = await db.get(AppSetting, ACTIVE_KEY)
    versions = await db.scalars(select(ReportGlossary).options(defer(ReportGlossary.payload))
                                .order_by(ReportGlossary.created_at.desc(), ReportGlossary.id))
    return {"active_id": pointer.value if pointer else None,
            "versions": [_glossary_summary(version) for version in versions]}


@router.post("/report-glossaries/workbook-preview")
async def report_glossary_preview(_: SessionAdmin, file: Annotated[UploadFile, File()]) -> dict:
    raw = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(raw) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "The workbook exceeds the 5 MB limit.")
    try:
        glossary = await asyncio.to_thread(glossary_from_workbook, raw)
    except ValidationError as exc:
        raise HTTPException(422, exc.errors(include_input=False, include_context=False)[0]["msg"]) from None
    except InvalidParticipantSource as exc:
        raise HTTPException(422, str(exc)) from exc
    return glossary.versioned_payload()


@router.get("/report-glossaries/{version_id}")
async def get_report_glossary(version_id: str, _: SessionAdmin, db: Db) -> dict:
    version = await db.get(ReportGlossary, version_id)
    if version is None:
        raise HTTPException(404, "Glossary version not found.")
    return {**_glossary_summary(version), "glossary": version.payload}


@router.post("/report-glossaries", status_code=201)
async def save_report_glossary(body: SavedGlossaryInput, admin: SessionAdmin, db: Db) -> dict:
    fingerprint = body.glossary.fingerprint()
    if existing := await db.get(ReportGlossary, fingerprint):
        return _glossary_summary(existing)
    version = ReportGlossary(id=fingerprint, name=body.name, payload=body.glossary.versioned_payload(),
                             created_by=admin.id)
    db.add(version)
    db.add(AuditLog(user_id=admin.id, action="report_glossary_saved", details={"version_id": fingerprint}))
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        version = await db.get(ReportGlossary, fingerprint)
        if version is None:
            raise
    return _glossary_summary(version)


@router.put("/report-glossaries/{version_id}/activate")
async def activate_report_glossary(version_id: str, admin: SessionAdmin, db: Db) -> dict:
    if await db.get(ReportGlossary, version_id) is None:
        raise HTTPException(404, "Glossary version not found.")
    pointer = await db.get(AppSetting, ACTIVE_KEY, with_for_update=True)
    if pointer is None or pointer.value != version_id:
        await appsettings.save(db, "report", {"glossary": version_id}, admin.id)
        db.add(AuditLog(user_id=admin.id, action="report_glossary_activated", details={"version_id": version_id}))
        try:
            await db.commit()
        except IntegrityError:
            await db.rollback()
            raise HTTPException(409, "The active glossary changed. Retry activation.") from None
    return {"active_id": version_id}


def _roster_summary(version: ReportRoster) -> dict:
    created_at = version.created_at
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=timezone.utc)
    return {"id": version.id, "name": version.name, "created_at": created_at, **version.counts}


@router.get("/report-rosters/{run_id}")
async def report_rosters(run_id: int, _: SessionAdmin, db: Db) -> dict:
    if await db.get(Run, run_id) is None:
        raise HTTPException(404, "Run not found.")
    pointer = await db.get(AppSetting, roster_pointer(run_id))
    versions = await db.scalars(select(ReportRoster).options(defer(ReportRoster.payload))
                                .where(ReportRoster.run_id == run_id)
                                .order_by(ReportRoster.created_at.desc(), ReportRoster.id))
    return {"active_id": pointer.value if pointer else None,
            "versions": [_roster_summary(version) for version in versions]}


@router.post("/report-rosters/{run_id}")
async def import_report_roster(
    run_id: int, admin: SessionAdmin, db: Db, state: State,
    questionnaire: Annotated[UploadFile | None, File()] = None,
    championship: Annotated[UploadFile | None, File()] = None,
    name: Annotated[str | None, Form(max_length=160)] = None,
    preview: Annotated[Literal["true", "false"] | None, Form()] = None,
) -> dict:
    if await db.get(Run, run_id) is None:
        raise HTTPException(404, "Run not found.")
    sources = []
    for kind, upload in (("questionnaire", questionnaire), ("championship", championship)):
        if upload is None:
            continue
        raw = await upload.read(MAX_UPLOAD_BYTES + 1)
        if len(raw) > MAX_UPLOAD_BYTES:
            raise HTTPException(413, "Each participant file must be at most 5 MB.")
        try:
            sources.append(await asyncio.to_thread(parse_participant_source, kind, raw))
        except InvalidParticipantSource as exc:
            raise HTTPException(422, str(exc)) from exc
    payload = collect_roster(sources, state.secrets.require("app", "session_secret"), run_id)
    counts = roster_counts(payload)
    if not counts["with_university"]:
        raise HTTPException(422, "Provide at least one participant with an email and university.")
    if preview != "false":
        return counts
    name = (name or "").strip()
    if not name:
        raise HTTPException(422, "Enter a roster version name.")
    fingerprint = hash_obj(payload)
    if existing := await db.get(ReportRoster, fingerprint):
        return _roster_summary(existing)
    version = ReportRoster(id=fingerprint, run_id=run_id, name=name, counts=counts, payload=payload,
                           created_by=admin.id)
    db.add(version)
    db.add(AuditLog(user_id=admin.id, action="report_roster_saved",
                    details={"run_id": run_id, "version_id": fingerprint}))
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        version = await db.get(ReportRoster, fingerprint)
        if version is None:
            raise
    return _roster_summary(version)


@router.put("/report-rosters/{run_id}/{version_id}/activate")
async def activate_report_roster(run_id: int, version_id: str, admin: SessionAdmin, db: Db, state: State) -> dict:
    version = await db.get(ReportRoster, version_id)
    if version is None or version.run_id != run_id:
        raise HTTPException(404, "Roster version not found for this run.")
    if version.payload["key_id"] != roster_key(state.secrets.require("app", "session_secret"), run_id):
        raise HTTPException(409, "Reimport the roster using the current join key.")
    pointer = await db.get(AppSetting, roster_pointer(run_id), with_for_update=True)
    if pointer is None or pointer.value != version_id:
        await appsettings.save(db, "report.roster", {str(run_id): version_id}, admin.id)
        db.add(AuditLog(user_id=admin.id, action="report_roster_activated",
                        details={"run_id": run_id, "version_id": version_id}))
        try:
            await db.commit()
        except IntegrityError:
            await db.rollback()
            raise HTTPException(409, "The active roster changed. Retry activation.") from None
    return {"active_id": version_id}
