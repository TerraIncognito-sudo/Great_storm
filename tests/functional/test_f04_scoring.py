"""Functional tests for F-04: Readiness Scoring Engine."""
import pytest
from app.schemas.assessment import CategoryScoreResult
from app.schemas.households import HouseholdSchema
from app.services.scoring import calculate_category_score, calculate_overall_score
from datetime import datetime


def _household():
    return HouseholdSchema(
        id=1, display_name="Test", city_region="Ottawa", adults=2, children=0, pets=0,
        created_at=datetime(2024, 1, 1), updated_at=datetime(2024, 1, 1),
    )


@pytest.mark.anyio
async def test_ac04_1_score_is_pure():
    """Calling the scorer twice with same inputs returns same output."""
    hh = _household()
    answers = {"water_litres_stored": 50}
    result1 = calculate_category_score("water", answers, hh)
    result2 = calculate_category_score("water", answers, hh)
    assert result1.score == result2.score
    assert result1.severity == result2.severity


def test_ac04_2_severity_bands():
    hh = _household()
    score_critical = calculate_category_score("water", {"water_litres_stored": 0}, hh)
    assert score_critical.severity == "critical"

    # 2 adults × 4 L/day × 18 days = 144 L for 100%. 72 L = 50% = warning band (40-69)
    score_warning = calculate_category_score("water", {"water_litres_stored": 72}, hh)
    assert score_warning.severity == "warning"

    score_good = calculate_category_score("water", {"water_litres_stored": 999}, hh)
    assert score_good.severity == "good"


def test_ac04_3_overall_score_weighted():
    """Life-safety (water, heat, medications) categories get double weight."""
    scores = [
        CategoryScoreResult(category="water", score=0, severity="critical"),
        CategoryScoreResult(category="food", score=100, severity="good"),
        CategoryScoreResult(category="power", score=100, severity="good"),
        CategoryScoreResult(category="heat", score=0, severity="critical"),
        CategoryScoreResult(category="communication", score=100, severity="good"),
        CategoryScoreResult(category="first_aid", score=100, severity="good"),
        CategoryScoreResult(category="medications", score=0, severity="critical"),
        CategoryScoreResult(category="misc", score=100, severity="good"),
    ]
    overall = calculate_overall_score(scores)
    # 5 non-life-safety at 100 (weight 1 each = 500 weighted pts)
    # 3 life-safety at 0 (weight 2 each = 0 weighted pts)
    # Total weight = 5*1 + 3*2 = 11, Total weighted = 500
    # Expected = round(500/11) = round(45.45) = 45
    assert overall == 45


@pytest.mark.anyio
async def test_ac04_4_scores_persisted_on_wizard_completion(
    client, db_session, sample_household_data
):
    from sqlalchemy import select
    from app.models.score import CategoryScore

    await client.post("/households/", data=sample_household_data)
    from app.models.household import Household
    result = await db_session.execute(select(Household))
    hh = result.scalars().first()
    await client.post(f"/households/{hh.id}/select")
    await client.post("/assessment/start")

    step_answers = {
        1: {"water_litres_stored": "100", "water_filtration_method": "boiling"},
        2: {"food_days_stored": "10", "food_manual_cooking": "on"},
        3: {"power_battery_wh": "500", "power_generator_watts": "0"},
        4: {"heat_grid_independent": "on", "heat_spare_blankets": "on", "heat_cold_weather_clothing": "on"},
        5: {"comm_battery_radio": "on", "comm_phone_power_bank": "on", "comm_phone_days": "3"},
        6: {"first_aid_kit_present": "on", "first_aid_cpr_trained": "on", "first_aid_restock_date": "2024-01-01"},
        7: {"medications_required": "", "medications_days_supply": "0"},
        8: {"misc_pet_food_days": "0", "misc_vehicle_fuel_pct": "75", "misc_cash_on_hand": "200", "misc_documents_backed_up": "on"},
    }
    for step in range(1, 9):
        await client.post(f"/assessment/step/{step}", data=step_answers[step])

    result = await db_session.execute(select(CategoryScore))
    scores = result.scalars().all()
    assert len(scores) == 8
