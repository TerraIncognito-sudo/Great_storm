import json
import logging
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.assessment_config.questions import CATEGORIES, QUESTIONS
from app.database import get_db
from app.models.assessment import Assessment, AssessmentAnswer
from app.models.household import Household
from app.models.score import CategoryScore
from app.schemas.households import HouseholdSchema
from app.services.scoring import calculate_category_score, calculate_overall_score

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/assessment", tags=["assessment"])
templates = Jinja2Templates(directory="app/templates")


async def _get_active_assessment(household_id: int, db: AsyncSession) -> Assessment | None:
    result = await db.execute(
        select(Assessment)
        .where(
            Assessment.household_id == household_id,
            Assessment.status == "in_progress",
        )
        .order_by(Assessment.created_at.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def _get_household(household_id: int, db: AsyncSession) -> Household | None:
    result = await db.execute(select(Household).where(Household.id == household_id))
    return result.scalar_one_or_none()


async def _load_answers(assessment_id: int, db: AsyncSession) -> dict[str, str]:
    result = await db.execute(
        select(AssessmentAnswer).where(AssessmentAnswer.assessment_id == assessment_id)
    )
    return {row.question_key: row.answer_value for row in result.scalars().all()}


@router.post("/start")
async def start_assessment(request: Request, db: AsyncSession = Depends(get_db)):
    household_id = request.session.get("household_id")
    if not household_id:
        return RedirectResponse("/households/", status_code=303)

    assessment = Assessment(household_id=household_id, status="in_progress")
    db.add(assessment)
    await db.flush()
    request.session["assessment_id"] = assessment.id
    return RedirectResponse(f"/assessment/step/1", status_code=303)


@router.get("/resume")
async def resume_assessment(request: Request, db: AsyncSession = Depends(get_db)):
    household_id = request.session.get("household_id")
    if not household_id:
        return RedirectResponse("/households/", status_code=303)

    assessment = await _get_active_assessment(household_id, db)
    if assessment is None:
        return RedirectResponse("/dashboard/", status_code=303)

    request.session["assessment_id"] = assessment.id
    answers = await _load_answers(assessment.id, db)

    # Find the first step that has no answers yet
    for i, category in enumerate(CATEGORIES, start=1):
        category_questions = QUESTIONS[category]
        has_any_answer = any(q["key"] in answers for q in category_questions)
        if not has_any_answer:
            return RedirectResponse(f"/assessment/step/{i}", status_code=303)

    # All steps answered — go to last step
    return RedirectResponse(f"/assessment/step/{len(CATEGORIES)}", status_code=303)


@router.get("/step/{step_number}", response_class=HTMLResponse)
async def get_step(
    step_number: int, request: Request, db: AsyncSession = Depends(get_db)
):
    household_id = request.session.get("household_id")
    if not household_id:
        return RedirectResponse("/households/", status_code=303)

    if step_number < 1 or step_number > len(CATEGORIES):
        return RedirectResponse("/assessment/step/1", status_code=303)

    assessment_id = request.session.get("assessment_id")
    existing_answers: dict[str, str] = {}
    if assessment_id:
        existing_answers = await _load_answers(assessment_id, db)

    category = CATEGORIES[step_number - 1]
    questions = QUESTIONS[category]

    return templates.TemplateResponse(
        request,
        "assessment/step.html",
        {
            "step_number": step_number,
            "total_steps": len(CATEGORIES),
            "category": category,
            "questions": questions,
            "existing_answers": existing_answers,
            "errors": {},
        },
    )


@router.post("/step/{step_number}", response_class=HTMLResponse)
async def post_step(
    step_number: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    household_id = request.session.get("household_id")
    if not household_id:
        return RedirectResponse("/households/", status_code=303)

    household = await _get_household(household_id, db)
    if household is None:
        request.session.clear()
        return RedirectResponse("/households/", status_code=303)

    if step_number < 1 or step_number > len(CATEGORIES):
        return RedirectResponse("/assessment/step/1", status_code=303)

    assessment_id = request.session.get("assessment_id")
    if not assessment_id:
        # Auto-create if missing
        assessment = Assessment(household_id=household_id, status="in_progress")
        db.add(assessment)
        await db.flush()
        assessment_id = assessment.id
        request.session["assessment_id"] = assessment_id
    else:
        a_result = await db.execute(
            select(Assessment).where(Assessment.id == assessment_id)
        )
        assessment = a_result.scalar_one_or_none()
        if assessment is None:
            assessment = Assessment(household_id=household_id, status="in_progress")
            db.add(assessment)
            await db.flush()
            assessment_id = assessment.id
            request.session["assessment_id"] = assessment_id

    category = CATEGORIES[step_number - 1]
    questions = QUESTIONS[category]

    form_data = await request.form()
    errors: dict[str, str] = {}
    parsed: dict[str, Any] = {}

    for q in questions:
        key = q["key"]
        raw = form_data.get(key, "")
        if q["input_type"] == "checkbox":
            # Checkboxes only appear in form data when checked
            parsed[key] = key in form_data
        elif q["input_type"] == "number":
            try:
                val = float(raw) if raw else 0.0
                min_val = q.get("min", 0)
                max_val = q.get("max", float("inf"))
                if val < min_val:
                    errors[key] = f"Must be at least {min_val}"
                elif val > max_val:
                    errors[key] = f"Must be at most {max_val}"
                else:
                    parsed[key] = val
            except ValueError:
                errors[key] = "Must be a number"
        else:
            parsed[key] = str(raw)

    if errors:
        existing_answers = await _load_answers(assessment_id, db)
        return templates.TemplateResponse(
            request,
            "assessment/step.html",
            {
                "step_number": step_number,
                "total_steps": len(CATEGORIES),
                "category": category,
                "questions": questions,
                "existing_answers": existing_answers,
                "errors": errors,
            },
            status_code=422,
        )

    # Upsert answers
    for key, value in parsed.items():
        serialised = json.dumps(value)
        existing = await db.execute(
            select(AssessmentAnswer).where(
                AssessmentAnswer.assessment_id == assessment_id,
                AssessmentAnswer.question_key == key,
            )
        )
        answer_row = existing.scalar_one_or_none()
        if answer_row:
            answer_row.answer_value = serialised
        else:
            db.add(
                AssessmentAnswer(
                    assessment_id=assessment_id,
                    category=category,
                    question_key=key,
                    answer_value=serialised,
                )
            )
    await db.flush()

    is_htmx = request.headers.get("HX-Request") == "true"

    if step_number == len(CATEGORIES):
        # Final step — calculate scores, mark complete
        all_answers_raw = await _load_answers(assessment_id, db)
        all_answers: dict[str, Any] = {}
        for k, v in all_answers_raw.items():
            try:
                all_answers[k] = json.loads(v)
            except (json.JSONDecodeError, ValueError):
                all_answers[k] = v

        household_schema = HouseholdSchema.model_validate(household)
        category_scores = []
        for cat in CATEGORIES:
            cs = calculate_category_score(cat, all_answers, household_schema)
            category_scores.append(cs)

            # Upsert CategoryScore
            existing_score = await db.execute(
                select(CategoryScore).where(
                    CategoryScore.assessment_id == assessment_id,
                    CategoryScore.category == cat,
                )
            )
            score_row = existing_score.scalar_one_or_none()
            if score_row:
                score_row.score = cs.score
                score_row.severity = cs.severity
                score_row.gap_summary = cs.gap_summary
            else:
                db.add(
                    CategoryScore(
                        assessment_id=assessment_id,
                        category=cat,
                        score=cs.score,
                        severity=cs.severity,
                        gap_summary=cs.gap_summary,
                    )
                )

        overall = calculate_overall_score(category_scores)
        assessment.overall_score = overall
        assessment.status = "complete"
        assessment.completed_at = datetime.now(UTC)
        await db.flush()
        return RedirectResponse(f"/results/{assessment_id}", status_code=303)

    # Not final step
    next_step = step_number + 1
    next_category = CATEGORIES[next_step - 1]
    next_questions = QUESTIONS[next_category]
    all_existing = await _load_answers(assessment_id, db)

    if is_htmx:
        return templates.TemplateResponse(
            request,
            "assessment/step.html",
            {
                "step_number": next_step,
                "total_steps": len(CATEGORIES),
                "category": next_category,
                "questions": next_questions,
                "existing_answers": all_existing,
                "errors": {},
            },
        )
    return RedirectResponse(f"/assessment/step/{next_step}", status_code=303)


# Fix missing import
from typing import Any  # noqa: E402
