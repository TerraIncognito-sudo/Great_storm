"""Integration tests for assessment wizard routes."""
import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.assessment import Assessment, AssessmentAnswer
from app.models.household import Household
from app.models.score import CategoryScore


async def _create_and_select_household(client: AsyncClient, db_session: AsyncSession) -> Household:
    data = {"display_name": "Wizard Test", "city_region": "Ottawa, Ontario", "adults": "2", "children": "0", "pets": "0"}
    await client.post("/households/", data=data)
    result = await db_session.execute(select(Household).where(Household.display_name == "Wizard Test"))
    hh = result.scalars().first()
    await client.post(f"/households/{hh.id}/select")
    return hh


STEP_ANSWERS = {
    1: {"water_litres_stored": "100", "water_filtration_method": "boiling"},
    2: {"food_days_stored": "10", "food_manual_cooking": "on"},
    3: {"power_battery_wh": "500", "power_generator_watts": "0"},
    4: {"heat_grid_independent": "on", "heat_spare_blankets": "on", "heat_cold_weather_clothing": "on"},
    5: {"comm_battery_radio": "on", "comm_phone_power_bank": "on", "comm_phone_days": "3"},
    6: {"first_aid_kit_present": "on", "first_aid_cpr_trained": "on", "first_aid_restock_date": "2024-01-01"},
    7: {"medications_required": "", "medications_days_supply": "0"},
    8: {"misc_pet_food_days": "0", "misc_vehicle_fuel_pct": "75", "misc_cash_on_hand": "200", "misc_documents_backed_up": "on"},
}


@pytest.mark.anyio
async def test_start_creates_assessment(client: AsyncClient, db_session: AsyncSession):
    await _create_and_select_household(client, db_session)
    response = await client.post("/assessment/start", follow_redirects=False)
    assert response.status_code == 303

    result = await db_session.execute(select(Assessment))
    assessments = result.scalars().all()
    assert len(assessments) == 1
    assert assessments[0].status == "in_progress"


@pytest.mark.anyio
async def test_get_step_1_renders_water(client: AsyncClient, db_session: AsyncSession):
    await _create_and_select_household(client, db_session)
    await client.post("/assessment/start")
    response = await client.get("/assessment/step/1")
    assert response.status_code == 200
    assert "Water" in response.text


@pytest.mark.anyio
async def test_post_step_saves_answers(client: AsyncClient, db_session: AsyncSession):
    await _create_and_select_household(client, db_session)
    await client.post("/assessment/start")
    await client.post("/assessment/step/1", data=STEP_ANSWERS[1])

    result = await db_session.execute(select(AssessmentAnswer))
    answers = result.scalars().all()
    keys = {a.question_key for a in answers}
    assert "water_litres_stored" in keys


@pytest.mark.anyio
async def test_post_step_htmx_returns_partial(client: AsyncClient, db_session: AsyncSession):
    await _create_and_select_household(client, db_session)
    await client.post("/assessment/start")
    response = await client.post(
        "/assessment/step/1",
        data=STEP_ANSWERS[1],
        headers={"HX-Request": "true"},
    )
    assert response.status_code == 200
    # Should show step 2 content
    assert "Food" in response.text or "step" in response.text.lower()


@pytest.mark.anyio
async def test_post_step_validates_negative_number(client: AsyncClient, db_session: AsyncSession):
    await _create_and_select_household(client, db_session)
    await client.post("/assessment/start")
    response = await client.post("/assessment/step/1", data={"water_litres_stored": "-5"})
    assert response.status_code == 422
    assert "least" in response.text.lower() or "0" in response.text


@pytest.mark.anyio
async def test_full_wizard_completes_assessment(client: AsyncClient, db_session: AsyncSession):
    await _create_and_select_household(client, db_session)
    await client.post("/assessment/start")
    for step in range(1, 9):
        await client.post(f"/assessment/step/{step}", data=STEP_ANSWERS[step])

    result = await db_session.execute(select(Assessment))
    assessment = result.scalars().first()
    assert assessment.status == "complete"
    assert assessment.overall_score is not None


@pytest.mark.anyio
async def test_full_wizard_creates_category_scores(client: AsyncClient, db_session: AsyncSession):
    await _create_and_select_household(client, db_session)
    await client.post("/assessment/start")
    for step in range(1, 9):
        await client.post(f"/assessment/step/{step}", data=STEP_ANSWERS[step])

    result = await db_session.execute(select(CategoryScore))
    scores = result.scalars().all()
    assert len(scores) == 8


@pytest.mark.anyio
async def test_full_wizard_redirects_to_results(client: AsyncClient, db_session: AsyncSession):
    await _create_and_select_household(client, db_session)
    await client.post("/assessment/start")
    for step in range(1, 8):
        await client.post(f"/assessment/step/{step}", data=STEP_ANSWERS[step])
    response = await client.post(
        "/assessment/step/8",
        data=STEP_ANSWERS[8],
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert "/results/" in response.headers["location"]


@pytest.mark.anyio
async def test_resume_redirects_to_first_incomplete_step(client: AsyncClient, db_session: AsyncSession):
    await _create_and_select_household(client, db_session)
    await client.post("/assessment/start")
    # Complete steps 1-3
    for step in range(1, 4):
        await client.post(f"/assessment/step/{step}", data=STEP_ANSWERS[step])

    response = await client.get("/assessment/resume", follow_redirects=False)
    assert response.status_code == 303
    assert "/assessment/step/4" in response.headers["location"]


@pytest.mark.anyio
async def test_assessment_requires_session(client: AsyncClient):
    response = await client.get("/assessment/step/1", follow_redirects=False)
    assert response.status_code == 303
    assert "/households/" in response.headers["location"]
