import json
import logging

from fastapi import APIRouter, BackgroundTasks, Depends, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.assessment_config.questions import CATEGORIES
from app.database import AsyncSessionLocal, get_db
from app.models.assessment import Assessment
from app.models.household import Household
from app.models.recommendation import Recommendation
from app.models.score import CategoryScore
from app.schemas.assessment import CategoryScoreResult
from app.schemas.households import HouseholdSchema
from app.schemas.recommendations import RecommendationItem, RetailerLink
from app.services.endurance import Endurance, estimate_endurance
from app.services.recommendations import (
    RecommendationGenerationError,
    add_score_impact,
    fallback_recommendations,
    filter_by_budget,
    generate_recommendations,
    overall_with,
)
from app.templating import templates

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/results", tags=["results"])

# In-memory generation state per assessment_id: "pending" | "ready" | "error".
# Lost on restart, which is fine: with no cached rows, generation is simply re-triggered.
_generation_status: dict[int, str] = {}
_generation_errors: dict[int, str] = {}
# Bumped whenever answers change, so an in-flight generation for old answers is discarded.
_generation_epoch: dict[int, int] = {}


def _db_recs_to_items(recs: list[Recommendation]) -> list[RecommendationItem]:
    items = []
    for r in recs:
        links = []
        if r.retailer_links:
            try:
                links = [RetailerLink(**lnk) for lnk in json.loads(r.retailer_links)]
            except (json.JSONDecodeError, TypeError, ValueError):
                links = []
        items.append(
            RecommendationItem(
                category=r.category,
                product_name=r.product_name,
                description=r.description,
                estimated_price_low=r.estimated_price_low,
                estimated_price_high=r.estimated_price_high,
                impact_score_delta=r.impact_score_delta,
                priority=r.priority,
                rank=r.rank_in_category or 1,
                option_label=r.option_label,
                why_choose=r.why_choose,
                hours_added=r.hours_added or 0,
                retailer_links=links,
            )
        )
    return sorted(items, key=lambda x: x.priority)


async def invalidate_recommendations(assessment_id: int, db: AsyncSession) -> None:
    """
    The household's gaps changed. Keep the recommendations they already paid for, but mark
    them out of date; new ones are only generated when the user asks (AI calls cost money).
    """
    await db.execute(
        update(Recommendation)
        .where(Recommendation.assessment_id == assessment_id)
        .values(outdated=True)
    )
    await db.flush()
    _generation_status.pop(assessment_id, None)
    _generation_errors.pop(assessment_id, None)
    _generation_epoch[assessment_id] = _generation_epoch.get(assessment_id, 0) + 1


async def _run_generation(
    assessment_id: int,
    household: HouseholdSchema,
    category_scores: list[CategoryScoreResult],
) -> None:
    """Background task wrapper for generate_recommendations."""
    _generation_status[assessment_id] = "pending"
    _generation_errors.pop(assessment_id, None)
    epoch = _generation_epoch.get(assessment_id, 0)
    try:
        async with AsyncSessionLocal() as db:
            from app.routers.assessment import _answers

            answers = await _answers(assessment_id, db)
            await generate_recommendations(
                assessment_id, household, category_scores, db, answers=answers
            )
            if _generation_epoch.get(assessment_id, 0) != epoch:
                await db.rollback()  # answers were edited mid-generation; results are stale
                logger.info("Discarded stale recommendations for assessment %d", assessment_id)
                return
            # The household may have been deleted while the model was working; saving then
            # would attach orphan rows to whichever new assessment reuses the id.
            if await db.get(Assessment, assessment_id) is None:
                await db.rollback()
                _generation_status.pop(assessment_id, None)
                logger.info(
                    "Assessment %d was deleted; discarded its recommendations", assessment_id
                )
                return
            await db.commit()
        _generation_status[assessment_id] = "ready"
    except RecommendationGenerationError as exc:
        if _generation_epoch.get(assessment_id, 0) != epoch:
            return
        logger.warning("Recommendation generation failed for %d: %s", assessment_id, exc)
        _generation_errors[assessment_id] = str(exc)
        _generation_status[assessment_id] = "error"
    except Exception as exc:  # background task: never let it die silently
        if _generation_epoch.get(assessment_id, 0) != epoch:
            return
        logger.exception("Unexpected error generating recommendations for %d", assessment_id)
        _generation_errors[assessment_id] = str(exc)
        _generation_status[assessment_id] = "error"


async def _load_assessment(request: Request, assessment_id: int, db: AsyncSession):
    household_id = request.session.get("household_id")
    if not household_id:
        return None, None
    assessment = (
        await db.execute(
            select(Assessment).where(
                Assessment.id == assessment_id, Assessment.household_id == household_id
            )
        )
    ).scalar_one_or_none()
    if assessment is None or assessment.status != "complete":
        return None, None
    household = await db.get(Household, household_id)
    return assessment, household


async def _scores(assessment_id: int, db: AsyncSession) -> list[CategoryScore]:
    result = await db.execute(
        select(CategoryScore).where(CategoryScore.assessment_id == assessment_id)
    )
    order = {c: i for i, c in enumerate(CATEGORIES)}
    return sorted(result.scalars().all(), key=lambda s: order.get(s.category, 99))


def _score_results(scores: list[CategoryScore]) -> list[CategoryScoreResult]:
    return [
        CategoryScoreResult(
            category=s.category,
            score=s.score,
            severity=s.severity,  # type: ignore[arg-type]
            gap_summary=s.gap_summary,
        )
        for s in scores
    ]


async def _recs(assessment_id: int, db: AsyncSession) -> list[Recommendation]:
    result = await db.execute(
        select(Recommendation).where(Recommendation.assessment_id == assessment_id)
    )
    return list(result.scalars().all())


def _ensure_generation(
    assessment_id: int,
    household: Household,
    scores: list[CategoryScore],
    has_recs: bool,
    background_tasks: BackgroundTasks,
) -> None:
    if has_recs or assessment_id in _generation_status:
        return
    if not any(s.severity in ("critical", "warning") for s in scores):
        _generation_status[assessment_id] = "ready"
        return
    _generation_status[assessment_id] = "pending"
    background_tasks.add_task(
        _run_generation,
        assessment_id,
        HouseholdSchema.model_validate(household),
        _score_results(scores),
    )


def _parse_budget(raw: object) -> float | None:
    text = str(raw or "").replace("$", "").replace(",", "").strip()
    if not text:
        return None
    try:
        value = float(text)
    except ValueError:
        return None
    return max(0.0, value)


async def endurance_for(assessment: Assessment, db: AsyncSession) -> Endurance:
    from app.routers.assessment import _answers

    household = await db.get(Household, assessment.household_id)
    return estimate_endurance(await _answers(assessment.id, db), household)


async def _rec_context(assessment_id: int, db: AsyncSession, budget: float | None) -> dict:
    scores = await _scores(assessment_id, db)
    assessment = await db.get(Assessment, assessment_id)
    endurance = await endurance_for(assessment, db) if assessment else None
    recs = await _recs(assessment_id, db)
    has_gaps = any(s.severity in ("critical", "warning") for s in scores)
    status = _generation_status.get(assessment_id)

    items: list[RecommendationItem] = []
    if status == "pending":
        mode = "pending"
    elif recs:
        mode = "ai"
        items = _db_recs_to_items(recs)
    elif not has_gaps:
        mode = "no_gaps"
    else:
        # Nothing generated yet (or the last attempt failed): show the free standard checklist
        # and let the user choose to spend an AI call on a personalised one.
        mode = "fallback"
        items = fallback_recommendations(_score_results(scores))

    items = filter_by_budget(items, budget if budget is not None else float("inf"))
    score_results = _score_results(scores)
    items = add_score_impact(items, score_results)

    # One section per gap category, most urgent first, options ranked within it.
    score_by_cat = {s.category: s for s in scores}
    groups: list[dict] = []
    for item in items:
        if not groups or groups[-1]["category"] != item.category:
            groups.append(
                {"category": item.category, "score": score_by_cat.get(item.category), "options": []}
            )
        groups[-1]["options"].append(item)

    plan = [i for i in items if i.in_plan]
    return {
        "assessment_id": assessment_id,
        "mode": mode,
        "recommendations": items,
        "groups": groups,
        "budget": budget,
        "llm_warning": mode == "fallback" and status == "error",
        "offer_ai": mode == "fallback" and status != "error",
        "outdated": mode == "ai" and any(r.outdated for r in recs),
        "llm_error": _generation_errors.get(assessment_id),
        "endurance": endurance,
        "factor_by_cat": {f.key: f for f in endurance.factors} if endurance else {},
        "plan_count": len(plan),
        "plan_cost": sum(i.estimated_price_low for i in plan),
        "overall_now": overall_with(score_results, {}) if score_results else None,
        "plan_overall_after": overall_with(
            score_results,
            {i.category: i.score_after for i in plan if i.score_after is not None},
        )
        if score_results
        else None,
    }


@router.get("/{assessment_id}", response_class=HTMLResponse)
async def results_page(
    assessment_id: int,
    request: Request,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
):
    if not request.session.get("household_id"):
        return RedirectResponse("/households/", status_code=303)
    assessment, household = await _load_assessment(request, assessment_id, db)
    if assessment is None:
        return RedirectResponse("/dashboard/", status_code=303)

    scores = await _scores(assessment_id, db)

    return templates.TemplateResponse(
        request,
        "results/index.html",
        {
            "assessment": assessment,
            "household": household,
            "scores": scores,
            "gap_count": sum(1 for s in scores if s.severity != "good"),
            "updated": request.query_params.get("updated"),
            **await _rec_context(assessment_id, db, None),
        },
    )


@router.get("/{assessment_id}/print", response_class=HTMLResponse)
async def printable_plan(assessment_id: int, request: Request, db: AsyncSession = Depends(get_db)):
    """One-page plan to print and stick on the fridge — useful when the phone is dead."""
    assessment, household = await _load_assessment(request, assessment_id, db)
    if assessment is None:
        return RedirectResponse("/dashboard/", status_code=303)
    context = await _rec_context(assessment_id, db, None)
    from app.routers.assessment import _answers
    from app.routers.outage import outage_profile

    return templates.TemplateResponse(
        request,
        "results/print.html",
        {
            "assessment": assessment,
            "household": household,
            "scores": await _scores(assessment_id, db),
            "plan": [i for i in context["recommendations"] if i.in_plan],
            "profile": outage_profile(await _answers(assessment_id, db), household),
            **context,
        },
    )


@router.get("/{assessment_id}/recommendations", response_class=HTMLResponse)
async def get_recommendations(
    assessment_id: int,
    request: Request,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
):
    if not request.session.get("household_id"):
        return RedirectResponse("/households/", status_code=303)
    budget = _parse_budget(request.query_params.get("budget"))
    return templates.TemplateResponse(
        request,
        "results/recommendations.html",
        await _rec_context(assessment_id, db, budget),
    )


@router.post("/{assessment_id}/recommendations/filter", response_class=HTMLResponse)
async def filter_recommendations(
    assessment_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    if not request.session.get("household_id"):
        return RedirectResponse("/households/", status_code=303)
    form = await request.form()
    budget = _parse_budget(form.get("budget"))
    return templates.TemplateResponse(
        request,
        "results/recommendations.html",
        await _rec_context(assessment_id, db, budget),
    )


@router.post("/{assessment_id}/recommendations/regenerate", response_class=HTMLResponse)
async def regenerate_recommendations(
    assessment_id: int,
    request: Request,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
):
    """The only place the LLM is called: the user clicked to (re)generate recommendations."""
    if not request.session.get("household_id"):
        return RedirectResponse("/households/", status_code=303)
    assessment, household = await _load_assessment(request, assessment_id, db)
    if assessment is None:
        return RedirectResponse("/dashboard/", status_code=303)
    if _generation_status.get(assessment_id) != "pending":
        await db.execute(
            delete(Recommendation).where(Recommendation.assessment_id == assessment_id)
        )
        await db.commit()  # release SQLite's write lock before the background task writes
        _generation_status.pop(assessment_id, None)
        _generation_errors.pop(assessment_id, None)
        _ensure_generation(
            assessment_id, household, await _scores(assessment_id, db), False, background_tasks
        )
    form = await request.form()
    return templates.TemplateResponse(
        request,
        "results/recommendations.html",
        await _rec_context(assessment_id, db, _parse_budget(form.get("budget"))),
    )


@router.get("/{assessment_id}/recommendations/status")
async def recommendation_status(assessment_id: int, db: AsyncSession = Depends(get_db)):
    status = _generation_status.get(assessment_id)
    if status is None:
        status = "ready" if await _recs(assessment_id, db) else "not_requested"
    return JSONResponse({"status": status})
