import json
import logging

from fastapi import APIRouter, BackgroundTasks, Depends, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db, AsyncSessionLocal
from app.models.assessment import Assessment
from app.models.household import Household
from app.models.recommendation import Recommendation
from app.models.score import CategoryScore
from app.schemas.assessment import CategoryScoreResult
from app.schemas.households import HouseholdSchema
from app.schemas.recommendations import RecommendationItem, RetailerLink
from app.services.recommendations import filter_by_budget, generate_recommendations

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/results", tags=["results"])
templates = Jinja2Templates(directory="app/templates")

# Track in-progress generation per assessment_id
_generation_status: dict[int, str] = {}


def _db_recs_to_items(recs: list[Recommendation]) -> list[RecommendationItem]:
    items = []
    for r in recs:
        links = []
        if r.retailer_links:
            try:
                raw_links = json.loads(r.retailer_links)
                links = [RetailerLink(**lnk) for lnk in raw_links]
            except (json.JSONDecodeError, TypeError):
                pass
        items.append(
            RecommendationItem(
                category=r.category,
                product_name=r.product_name,
                description=r.description,
                estimated_price_low=r.estimated_price_low,
                estimated_price_high=r.estimated_price_high,
                impact_score_delta=r.impact_score_delta,
                priority=r.priority,
                retailer_links=links,
            )
        )
    return sorted(items, key=lambda x: x.priority)


async def _run_generation(
    assessment_id: int,
    household: HouseholdSchema,
    category_scores: list[CategoryScoreResult],
) -> None:
    """Background task wrapper for generate_recommendations."""
    _generation_status[assessment_id] = "pending"
    try:
        async with AsyncSessionLocal() as db:
            await generate_recommendations(assessment_id, household, category_scores, db)
            await db.commit()
        _generation_status[assessment_id] = "ready"
    except Exception as exc:
        logger.error("Background recommendation generation failed: %s", exc)
        _generation_status[assessment_id] = "error"


@router.get("/{assessment_id}", response_class=HTMLResponse)
async def results_page(
    assessment_id: int,
    request: Request,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
):
    household_id = request.session.get("household_id")
    if not household_id:
        return RedirectResponse("/households/", status_code=303)

    a_result = await db.execute(
        select(Assessment).where(
            Assessment.id == assessment_id,
            Assessment.household_id == household_id,
        )
    )
    assessment = a_result.scalar_one_or_none()
    if assessment is None or assessment.status != "complete":
        return RedirectResponse("/dashboard/", status_code=303)

    h_result = await db.execute(select(Household).where(Household.id == household_id))
    household = h_result.scalar_one_or_none()

    s_result = await db.execute(
        select(CategoryScore).where(CategoryScore.assessment_id == assessment_id)
    )
    scores = s_result.scalars().all()

    # Check if recommendations already exist
    r_result = await db.execute(
        select(Recommendation).where(Recommendation.assessment_id == assessment_id).limit(1)
    )
    has_recs = r_result.scalar_one_or_none() is not None

    if not has_recs and assessment_id not in _generation_status:
        household_schema = HouseholdSchema.model_validate(household)
        category_scores = [
            CategoryScoreResult(
                category=s.category,
                score=s.score,
                severity=s.severity,  # type: ignore[arg-type]
                gap_summary=s.gap_summary,
            )
            for s in scores
        ]
        background_tasks.add_task(_run_generation, assessment_id, household_schema, category_scores)
        _generation_status[assessment_id] = "pending"

    return templates.TemplateResponse(
        request,
        "results/index.html",
        {
            "assessment": assessment,
            "household": household,
            "scores": scores,
            "has_recs": has_recs,
            "rec_status": _generation_status.get(assessment_id, "ready" if has_recs else "pending"),
        },
    )


@router.get("/{assessment_id}/recommendations", response_class=HTMLResponse)
async def get_recommendations(
    assessment_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    household_id = request.session.get("household_id")
    if not household_id:
        return RedirectResponse("/households/", status_code=303)

    r_result = await db.execute(
        select(Recommendation).where(Recommendation.assessment_id == assessment_id)
    )
    recs = r_result.scalars().all()
    items = _db_recs_to_items(recs)

    llm_warning = _generation_status.get(assessment_id) == "error"

    return templates.TemplateResponse(
        request,
        "results/recommendations.html",
        {
            "recommendations": items,
            "budget": None,
            "llm_warning": llm_warning,
            "tavily_notice": False,
        },
    )


@router.post("/{assessment_id}/recommendations/filter", response_class=HTMLResponse)
async def filter_recommendations(
    assessment_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
    budget: float = Form(...),
):
    household_id = request.session.get("household_id")
    if not household_id:
        return RedirectResponse("/households/", status_code=303)

    r_result = await db.execute(
        select(Recommendation).where(Recommendation.assessment_id == assessment_id)
    )
    recs = r_result.scalars().all()
    items = _db_recs_to_items(recs)
    filtered = filter_by_budget(items, budget)

    return templates.TemplateResponse(
        request,
        "results/recommendations.html",
        {
            "recommendations": filtered,
            "budget": budget,
            "llm_warning": False,
            "tavily_notice": False,
        },
    )


@router.get("/{assessment_id}/recommendations/status")
async def recommendation_status(assessment_id: int, db: AsyncSession = Depends(get_db)):
    status = _generation_status.get(assessment_id)
    if status is None:
        # Check DB
        r_result = await db.execute(
            select(Recommendation).where(Recommendation.assessment_id == assessment_id).limit(1)
        )
        status = "ready" if r_result.scalar_one_or_none() else "pending"
    return JSONResponse({"status": status})
