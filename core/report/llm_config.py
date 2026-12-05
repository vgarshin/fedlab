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


async def model_id(db: AsyncSession, stage: str) -> str:
    setting = await db.get(AppSetting, f"report.model.{stage}")
    return setting.value if setting and isinstance(setting.value, str) else DEFAULT_MODEL


async def resolve(db: AsyncSession, stage: str) -> tuple[dict, PromptVersion]:
    model = await db.get(ModelEntry, await model_id(db, stage))
    if model is None or not model.enabled or model.provider != "yandex":
        raise ValueError("Report model is unavailable")
    prompt = await db.scalar(select(PromptVersion).where(
        PromptVersion.name == stage, PromptVersion.kind == "analytics", PromptVersion.status == "published",
    ).order_by(PromptVersion.version.desc()).limit(1))
    if prompt is None:
        raise ValueError("Report prompt is unavailable")
    return {key: getattr(model, key) for key in MODEL_KEYS}, prompt
