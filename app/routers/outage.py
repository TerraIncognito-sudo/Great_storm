"""Outage mode (a live clock for when the power is out) and the local weather-warning banner."""

import logging
from pathlib import Path

from fastapi import APIRouter, Depends, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.assessment_config.questions import CATEGORIES, LIFE_SAFETY_CATEGORIES
from app.database import get_db
from app.models.score import CategoryScore
from app.routers.assessment import _answers, _current_household, _latest_complete
from app.services.endurance import estimate_endurance
from app.services.scoring import (
    COOKING_NAMES,
    HEAT_NAMES,
    _parse_bool,
    _parse_float,
    cooking_fuel_days,
    cooking_type,
    generator_fuel,
    heat_fuel_days,
    heat_source_type,
)
from app.services.weather import get_local_weather
from app.templating import templates

logger = logging.getLogger(__name__)
router = APIRouter(tags=["outage"])


def outage_profile(answers: dict, household) -> dict:
    """Everything the outage-mode page's script needs, taken from the latest assessment."""
    return {
        "people": household.adults + household.children,
        "pets": household.pets,
        "water_litres": _parse_float(answers.get("water_litres_stored")),
        "well": _parse_bool(answers.get("water_well")),
        "well_backup": _parse_bool(answers.get("water_well_backup")),
        "food_days": _parse_float(answers.get("food_days_stored")),
        "cooking": COOKING_NAMES.get(cooking_type(answers) or "", None),
        # null = unlimited (gas stove top on the gas line)
        "cooking_fuel_days": (
            None if cooking_fuel_days(answers) == float("inf") else cooking_fuel_days(answers)
        ),
        "heat_independent": HEAT_NAMES.get(heat_source_type(answers) or "", None),
        # null = unlimited (gas fireplace on the gas line)
        "heat_fuel_days": (
            None if heat_fuel_days(answers) == float("inf") else heat_fuel_days(answers)
        ),
        "heat_powered": _parse_bool(answers.get("heat_powered_source")),
        "battery_wh": _parse_float(answers.get("power_battery_wh")),
        "solar": _parse_bool(answers.get("power_solar_panels")),
        "generator_w": _parse_float(answers.get("power_generator_watts")),
        "generator_fuel": generator_fuel(answers),
        "fuel_litres": _parse_float(answers.get("power_fuel_litres")),
        "propane_tanks": _parse_float(answers.get("power_propane_tanks")),
        "medical_device": _parse_bool(answers.get("medications_power_device")),
        "radio": _parse_bool(answers.get("comm_battery_radio")),
        "assessed": bool(answers),
    }


@router.get("/outage/", response_class=HTMLResponse)
async def outage_mode(request: Request, db: AsyncSession = Depends(get_db)):
    household = await _current_household(request, db)
    if household is None:
        return RedirectResponse("/households/", status_code=303)
    latest = await _latest_complete(household.id, db)
    answers = await _answers(latest.id, db) if latest else {}
    weather = await get_local_weather(household.city_region)
    return templates.TemplateResponse(
        request,
        "outage/index.html",
        {
            "household": household,
            "latest_assessment": latest,
            "profile": outage_profile(answers, household),
            "weather": weather,
            "endurance": estimate_endurance(answers, household) if latest else None,
        },
    )


@router.get("/weather/banner", response_class=HTMLResponse)
async def weather_banner(request: Request, db: AsyncSession = Depends(get_db)):
    """Lazy-loaded so a slow weather service never holds up the page."""
    household = await _current_household(request, db)
    if household is None:
        return HTMLResponse("")
    weather = await get_local_weather(household.city_region)

    gaps: list[CategoryScore] = []
    endurance = None
    latest = await _latest_complete(household.id, db)
    if latest:
        rows = (
            (
                await db.execute(
                    select(CategoryScore).where(CategoryScore.assessment_id == latest.id)
                )
            )
            .scalars()
            .all()
        )
        rank = {"critical": 0, "warning": 1}
        order = {c: i for i, c in enumerate(CATEGORIES)}
        gaps = sorted(
            (s for s in rows if s.severity in rank),
            # Life-safety gaps (water, heat, medical) first, then the lowest scores.
            key=lambda s: (
                rank[s.severity],
                s.category not in LIFE_SAFETY_CATEGORIES,
                s.score,
                order.get(s.category, 99),
            ),
        )[:3]
        endurance = estimate_endurance(await _answers(latest.id, db), household)

    return templates.TemplateResponse(
        request,
        "partials/weather_banner.html",
        {
            "household": household,
            "weather": weather,
            "warning": weather.top_warning if weather else None,
            "latest_assessment": latest,
            "gaps": gaps,
            "endurance": endurance,
        },
    )


@router.get("/sw.js", include_in_schema=False)
async def service_worker():
    # Served from the root so the worker controls every page, not just /static/.
    path = Path(__file__).resolve().parent.parent / "static" / "sw.js"
    return FileResponse(path, media_type="text/javascript", headers={"Cache-Control": "no-cache"})


@router.get("/offline", response_class=HTMLResponse, include_in_schema=False)
async def offline_page(request: Request):
    return templates.TemplateResponse(request, "offline.html", {})
