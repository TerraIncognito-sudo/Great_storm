import logging

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.assessment_config.questions import CATEGORIES
from app.database import get_db
from app.models.score import CategoryScore
from app.routers.assessment import (
    _answered_steps,
    _answers,
    _current_household,
    _in_progress,
    _latest_complete,
)
from app.services.endurance import estimate_endurance
from app.templating import templates

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("/", response_class=HTMLResponse)
async def dashboard_home(request: Request, db: AsyncSession = Depends(get_db)):
    household = await _current_household(request, db)
    if household is None:
        return RedirectResponse("/households/", status_code=303)

    latest = await _latest_complete(household.id, db)
    in_progress = await _in_progress(household.id, db)

    scores: list[CategoryScore] = []
    latest_answers: dict = {}
    if latest:
        result = await db.execute(
            select(CategoryScore).where(CategoryScore.assessment_id == latest.id)
        )
        order = {c: i for i, c in enumerate(CATEGORIES)}
        scores = sorted(result.scalars().all(), key=lambda s: order.get(s.category, 99))
        latest_answers = await _answers(latest.id, db)

    progress_steps = 0
    if in_progress:
        progress_steps = len(_answered_steps(await _answers(in_progress.id, db)))

    return templates.TemplateResponse(
        request,
        "dashboard/index.html",
        {
            "household": household,
            "latest_assessment": latest,
            "latest_scores": scores,
            "endurance": estimate_endurance(latest_answers, household) if latest else None,
            "in_progress": in_progress,
            "progress_steps": progress_steps,
            "total_steps": len(CATEGORIES),
            "tool_people": household.adults + household.children,
            "tool_battery": int(float(latest_answers.get("power_battery_wh", 0) or 0)) or 1000,
        },
    )
