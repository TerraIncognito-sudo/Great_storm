import logging

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.assessment import Assessment
from app.models.household import Household
from app.models.score import CategoryScore

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/dashboard", tags=["dashboard"])
templates = Jinja2Templates(directory="app/templates")


@router.get("/", response_class=HTMLResponse)
async def dashboard_home(request: Request, db: AsyncSession = Depends(get_db)):
    household_id = request.session.get("household_id")
    if not household_id:
        return RedirectResponse("/households/", status_code=303)

    h_result = await db.execute(select(Household).where(Household.id == household_id))
    household = h_result.scalar_one_or_none()
    if household is None:
        request.session.clear()
        return RedirectResponse("/households/", status_code=303)

    # Latest assessment
    a_result = await db.execute(
        select(Assessment)
        .where(Assessment.household_id == household_id)
        .order_by(Assessment.created_at.desc())
        .limit(1)
    )
    latest_assessment = a_result.scalar_one_or_none()

    latest_scores = []
    if latest_assessment:
        s_result = await db.execute(
            select(CategoryScore).where(CategoryScore.assessment_id == latest_assessment.id)
        )
        latest_scores = s_result.scalars().all()

    return templates.TemplateResponse(
        request,
        "dashboard/index.html",
        {
            "household": household,
            "latest_assessment": latest_assessment,
            "latest_scores": latest_scores,
        },
    )
