"""Analytics model and prompt selections independent of grading defaults."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.db import AppSetting, ModelEntry, PromptVersion

DEFAULT_MODEL = "yandex-deepseek-v4-1-flash"
STAGES = {
    "report_extract": "Table recovery",
    "report_taxonomy": "Taxonomy discovery",
    "report_taxonomy_review": "Taxonomy review",
    "report_classify": "Semantic classification",
    "report_unresolved_topics": "Unmatched topics",
}
MODEL_KEYS = ("id", "provider", "model", "reasoning_effort", "price_in_per_1m",
              "price_out_per_1m", "price_cached_per_1m")


async def model_id(db: AsyncSession) -> str:
    setting = await db.get(AppSetting, "report.model.shared")
    if setting is None:
        # Keep the existing primary classification choice when upgrading.
        setting = await db.get(AppSetting, "report.model.report_classify")
    return setting.value if setting and isinstance(setting.value, str) else DEFAULT_MODEL


async def model_config(db: AsyncSession, selected_id: str | None = None) -> dict:
    model = await db.get(ModelEntry, selected_id or await model_id(db))
    if model is None or not model.enabled or model.provider != "yandex":
        raise ValueError("Report model is unavailable")
    return {key: getattr(model, key) for key in MODEL_KEYS}


async def resolve_prompt(db: AsyncSession, stage: str) -> PromptVersion:
    prompt = await db.scalar(select(PromptVersion).where(
        PromptVersion.name == stage, PromptVersion.kind == "analytics", PromptVersion.status == "published",
    ).order_by(PromptVersion.version.desc()).limit(1))
    if prompt is None:
        raise ValueError("Report prompt is unavailable")
    return prompt
