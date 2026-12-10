import json
import logging
from datetime import UTC, date, datetime
from typing import Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.assessment_config.questions import CATEGORIES, QUESTIONS
from app.database import get_db
from app.models.assessment import Assessment, AssessmentAnswer
from app.models.household import Household
from app.models.score import CategoryScore
from app.schemas.households import HouseholdSchema
from app.services.scoring import calculate_category_score, calculate_overall_score
from app.templating import templates

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/assessment", tags=["assessment"])

TOTAL_STEPS = len(CATEGORIES)


# ── helpers ──────────────────────────────────────────────────────────────────


async def _current_household(request: Request, db: AsyncSession) -> Household | None:
    household_id = request.session.get("household_id")
    if not household_id:
        return None
    household = await db.get(Household, household_id)
    if household is None:
        request.session.clear()
    return household


async def _in_progress(household_id: int, db: AsyncSession) -> Assessment | None:
    result = await db.execute(
        select(Assessment)
        .where(Assessment.household_id == household_id, Assessment.status == "in_progress")
        .order_by(Assessment.created_at.desc(), Assessment.id.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def _latest_complete(household_id: int, db: AsyncSession) -> Assessment | None:
    result = await db.execute(
        select(Assessment)
        .where(Assessment.household_id == household_id, Assessment.status == "complete")
        .order_by(Assessment.completed_at.desc(), Assessment.id.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def _answers(assessment_id: int | None, db: AsyncSession) -> dict[str, Any]:
    """Decoded answers for an assessment ({} when none)."""
    if assessment_id is None:
        return {}
    result = await db.execute(
        select(AssessmentAnswer).where(AssessmentAnswer.assessment_id == assessment_id)
    )
    decoded: dict[str, Any] = {}
    for row in result.scalars().all():
        try:
            decoded[row.question_key] = json.loads(row.answer_value)
        except (json.JSONDecodeError, ValueError):
            decoded[row.question_key] = row.answer_value
    return decoded


def _answered_steps(answers: dict[str, Any]) -> set[int]:
    return {
        i
        for i, cat in enumerate(CATEGORIES, start=1)
        if any(q["key"] in answers for q in QUESTIONS[cat])
    }


def _visible_questions(category: str, household: Household) -> list[dict]:
    return [q for q in QUESTIONS[category] if not (q.get("requires_pets") and household.pets == 0)]


def _parse_step(questions: list[dict], form) -> tuple[dict[str, Any], dict[str, str]]:
    parsed: dict[str, Any] = {}
    errors: dict[str, str] = {}
    for q in questions:
        key = q["key"]
        raw = str(form.get(key, "")).strip()
        kind = q["input_type"]
        if kind == "checkbox":
            parsed[key] = key in form and raw.lower() not in ("", "false", "0", "off")
        elif kind == "number":
            try:
                val = float(raw) if raw else float(q.get("default", 0))
            except ValueError:
                errors[key] = "Enter a number"
                continue
            lo, hi = q.get("min", 0), q.get("max", float("inf"))
            if val < lo:
                errors[key] = f"Must be at least {lo}"
            elif val > hi:
                errors[key] = f"Must be at most {hi:g}"
            else:
                parsed[key] = val
        elif kind == "date":
            if raw:
                try:
                    d = date.fromisoformat(raw)
                except ValueError:
                    errors[key] = "Use the format YYYY-MM-DD"
                    continue
                if d > date.today():
                    errors[key] = "Date can't be in the future"
                    continue
            parsed[key] = raw
        elif kind == "select":
            options = q.get("options", [])
            parsed[key] = raw if raw in options else q.get("default", options[0] if options else "")
        else:
            parsed[key] = raw
    return parsed, errors


def _render_step(
    request: Request,
    household: Household,
    step_number: int,
    values: dict[str, Any],
    answered: set[int],
    errors: dict[str, str] | None = None,
    prefilled: bool = False,
    status_code: int = 200,
):
    category = CATEGORIES[step_number - 1]
    return templates.TemplateResponse(
        request,
        "assessment/step.html",
        {
            "household": household,
            "step_number": step_number,
            "total_steps": TOTAL_STEPS,
            "category": category,
            "questions": _visible_questions(category, household),
            "values": values,
            "answered_steps": answered,
            "errors": errors or {},
            "prefilled": prefilled,
        },
        status_code=status_code,
    )


# ── routes ───────────────────────────────────────────────────────────────────


@router.post("/start")
async def start_assessment(request: Request, db: AsyncSession = Depends(get_db)):
    household = await _current_household(request, db)
    if household is None:
        return RedirectResponse("/households/", status_code=303)

    # A fresh start discards any half-finished run so there is only ever one in progress.
    result = await db.execute(
        select(Assessment).where(
            Assessment.household_id == household.id, Assessment.status == "in_progress"
        )
    )
    for stale in result.scalars().all():
        await db.delete(stale)

    assessment = Assessment(household_id=household.id, status="in_progress")
    db.add(assessment)
    await db.flush()
    return RedirectResponse("/assessment/step/1", status_code=303)


@router.get("/resume")
async def resume_assessment(request: Request, db: AsyncSession = Depends(get_db)):
    household = await _current_household(request, db)
    if household is None:
        return RedirectResponse("/households/", status_code=303)

    assessment = await _in_progress(household.id, db)
    if assessment is None:
        return RedirectResponse("/assessment/step/1", status_code=303)

    answered = _answered_steps(await _answers(assessment.id, db))
    for i in range(1, TOTAL_STEPS + 1):
        if i not in answered:
            return RedirectResponse(f"/assessment/step/{i}", status_code=303)
    return RedirectResponse(f"/assessment/step/{TOTAL_STEPS}", status_code=303)


@router.get("/step/{step_number}", response_class=HTMLResponse)
async def get_step(step_number: int, request: Request, db: AsyncSession = Depends(get_db)):
    household = await _current_household(request, db)
    if household is None:
        return RedirectResponse("/households/", status_code=303)
    if step_number < 1 or step_number > TOTAL_STEPS:
        return RedirectResponse("/assessment/resume", status_code=303)

    active = await _in_progress(household.id, db)
    current = await _answers(active.id if active else None, db)
    answered = _answered_steps(current)

    # Don't let people skip ahead past unanswered steps.
    first_missing = next((i for i in range(1, TOTAL_STEPS + 1) if i not in answered), None)
    if first_missing is not None and step_number > first_missing:
        return RedirectResponse(f"/assessment/step/{first_missing}", status_code=303)

    # Pre-populate from the last completed run (AC-05-7) where this run has no answer yet.
    previous = await _latest_complete(household.id, db)
    previous_answers = await _answers(previous.id if previous else None, db)
    category = CATEGORIES[step_number - 1]
    keys = {q["key"] for q in QUESTIONS[category]}
    prefilled = step_number not in answered and any(k in previous_answers for k in keys)
    values = {**previous_answers, **current}

    return _render_step(request, household, step_number, values, answered, prefilled=prefilled)


@router.post("/step/{step_number}", response_class=HTMLResponse)
async def post_step(step_number: int, request: Request, db: AsyncSession = Depends(get_db)):
    household = await _current_household(request, db)
    if household is None:
        return RedirectResponse("/households/", status_code=303)
    if step_number < 1 or step_number > TOTAL_STEPS:
        return RedirectResponse("/assessment/resume", status_code=303)

    assessment = await _in_progress(household.id, db)
    if assessment is None:
        assessment = Assessment(household_id=household.id, status="in_progress")
        db.add(assessment)
        await db.flush()

    category = CATEGORIES[step_number - 1]
    form = await request.form()
    parsed, errors = _parse_step(_visible_questions(category, household), form)

    if errors:
        current = await _answers(assessment.id, db)
        submitted: dict[str, Any] = {k: form.get(k) for k in form.keys()}
        for q in QUESTIONS[category]:
            if q["input_type"] == "checkbox":
                submitted[q["key"]] = q["key"] in form
        return _render_step(
            request,
            household,
            step_number,
            {**current, **submitted},
            _answered_steps(current),
            errors=errors,
            status_code=422,
        )

    existing = {
        row.question_key: row
        for row in (
            await db.execute(
                select(AssessmentAnswer).where(AssessmentAnswer.assessment_id == assessment.id)
            )
        )
        .scalars()
        .all()
    }
    for key, value in parsed.items():
        serialised = json.dumps(value)
        if key in existing:
            existing[key].answer_value = serialised
        else:
            db.add(
                AssessmentAnswer(
                    assessment_id=assessment.id,
                    category=category,
                    question_key=key,
                    answer_value=serialised,
                )
            )
    await db.flush()

    if step_number < TOTAL_STEPS:
        return RedirectResponse(f"/assessment/step/{step_number + 1}", status_code=303)

    # Final step: every category must be answered before scoring.
    all_answers = await _answers(assessment.id, db)
    answered = _answered_steps(all_answers)
    missing = [i for i in range(1, TOTAL_STEPS + 1) if i not in answered]
    if missing:
        return RedirectResponse(f"/assessment/step/{missing[0]}", status_code=303)

    household_schema = HouseholdSchema.model_validate(household)
    results = [calculate_category_score(cat, all_answers, household_schema) for cat in CATEGORIES]
    existing_scores = {
        s.category: s
        for s in (
            await db.execute(
                select(CategoryScore).where(CategoryScore.assessment_id == assessment.id)
            )
        )
        .scalars()
        .all()
    }
    for cs in results:
        row = existing_scores.get(cs.category)
        if row:
            row.score, row.severity, row.gap_summary = cs.score, cs.severity, cs.gap_summary
        else:
            db.add(
                CategoryScore(
                    assessment_id=assessment.id,
                    category=cs.category,
                    score=cs.score,
                    severity=cs.severity,
                    gap_summary=cs.gap_summary,
                )
            )

    assessment.overall_score = calculate_overall_score(results)
    assessment.status = "complete"
    assessment.completed_at = datetime.now(UTC).replace(tzinfo=None)
    await db.flush()
    return RedirectResponse(f"/results/{assessment.id}", status_code=303)
