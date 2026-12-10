"""Integration tests for the results routes."""
import json
from unittest.mock import AsyncMock, patch

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.assessment import Assessment
from app.models.household import Household
from app.models.recommendation import Recommendation
from app.models.score import CategoryScore
from app.schemas.recommendations import LLMRecommendationResponse, RecommendationItem


MOCK_LLM_RESPONSE = LLMRecommendationResponse(
    recommendations=[
        RecommendationItem(
            category="water",
            product_name="Water Storage Container 20L",
            description="A durable water storage container.",
            estimated_price_low=15.0,
            estimated_price_high=25.0,
            impact_score_delta=15.0,
            priority=1,
        ),
        RecommendationItem(
            category="power",
            product_name="Portable Power Station 1000Wh",
            description="Backup power for essential devices.",
            estimated_price_low=299.0,
            estimated_price_high=499.0,
            impact_score_delta=20.0,
            priority=2,
        ),
    ]
)

STEP_ANSWERS = {
    1: {"water_litres_stored": "10", "water_filtration_method": "none"},
    2: {"food_days_stored": "3", "food_manual_cooking": ""},
    3: {"power_battery_wh": "0", "power_generator_watts": "0"},
    4: {"heat_grid_independent": "", "heat_spare_blankets": "", "heat_cold_weather_clothing": ""},
    5: {"comm_battery_radio": "", "comm_phone_power_bank": "", "comm_phone_days": "0"},
    6: {"first_aid_kit_present": "", "first_aid_cpr_trained": "", "first_aid_restock_date": ""},
    7: {"medications_required": "", "medications_days_supply": "0"},
    8: {"misc_pet_food_days": "0", "misc_vehicle_fuel_pct": "10", "misc_cash_on_hand": "0"},
}


async def _setup_complete_assessment(client: AsyncClient, db_session: AsyncSession) -> int:
    """Create household, select it, complete the full wizard. Returns assessment_id."""
    await client.post("/households/", data={
        "display_name": "Results Test", "city_region": "Ottawa, ON", "adults": "2", "children": "0", "pets": "0"
    })
    result = await db_session.execute(select(Household).where(Household.display_name == "Results Test"))
    hh = result.scalars().first()
    await client.post(f"/households/{hh.id}/select")
    await client.post("/assessment/start")
    for step in range(1, 9):
        await client.post(f"/assessment/step/{step}", data=STEP_ANSWERS[step])

    result2 = await db_session.execute(select(Assessment))
    assessment = result2.scalars().first()
    return assessment.id


@pytest.mark.anyio
async def test_results_page_loads(client: AsyncClient, db_session: AsyncSession):
    with patch("app.routers.results._run_generation", new_callable=AsyncMock):
        assessment_id = await _setup_complete_assessment(client, db_session)
        response = await client.get(f"/results/{assessment_id}")
    assert response.status_code == 200
    assert "Readiness Results" in response.text


@pytest.mark.anyio
async def test_results_page_shows_overall_score(client: AsyncClient, db_session: AsyncSession):
    with patch("app.routers.results._run_generation", new_callable=AsyncMock):
        assessment_id = await _setup_complete_assessment(client, db_session)
        response = await client.get(f"/results/{assessment_id}")
    assert response.status_code == 200
    # Overall score should be somewhere in the page
    assert "%" in response.text


@pytest.mark.anyio
async def test_get_recommendations_with_data(client: AsyncClient, db_session: AsyncSession):
    with patch("app.routers.results._run_generation", new_callable=AsyncMock):
        assessment_id = await _setup_complete_assessment(client, db_session)

    # Manually insert a recommendation
    rec = Recommendation(
        assessment_id=assessment_id,
        category="water",
        product_name="Big Water Tank",
        description="Stores lots of water.",
        estimated_price_low=50.0,
        estimated_price_high=80.0,
        impact_score_delta=20.0,
        priority=1,
        retailer_links=json.dumps([{"title": "Amazon", "url": "https://amazon.com"}]),
    )
    db_session.add(rec)
    await db_session.flush()

    response = await client.get(f"/results/{assessment_id}/recommendations")
    assert response.status_code == 200
    assert "Big Water Tank" in response.text


@pytest.mark.anyio
async def test_get_recommendations_empty(client: AsyncClient, db_session: AsyncSession):
    with patch("app.routers.results._run_generation", new_callable=AsyncMock):
        assessment_id = await _setup_complete_assessment(client, db_session)
    response = await client.get(f"/results/{assessment_id}/recommendations")
    assert response.status_code == 200
    # Either "no gaps" message or empty list
    assert response.status_code == 200


@pytest.mark.anyio
async def test_budget_filter_marks_over_budget(client: AsyncClient, db_session: AsyncSession):
    with patch("app.routers.results._run_generation", new_callable=AsyncMock):
        assessment_id = await _setup_complete_assessment(client, db_session)

    # Insert two recs — one cheap, one expensive
    for i, (name, price) in enumerate([("Cheap Item", 10.0), ("Expensive Item", 500.0)], start=1):
        db_session.add(Recommendation(
            assessment_id=assessment_id,
            category="water",
            product_name=name,
            description="desc",
            estimated_price_low=price,
            estimated_price_high=price * 1.5,
            impact_score_delta=10.0,
            priority=i,
        ))
    await db_session.flush()

    response = await client.post(
        f"/results/{assessment_id}/recommendations/filter",
        data={"budget": "50"},
    )
    assert response.status_code == 200
    assert "Cheap Item" in response.text
    assert "Expensive Item" in response.text
    # Expensive item should be dimmed
    assert "over budget" in response.text.lower() or "opacity" in response.text


@pytest.mark.anyio
async def test_recommendation_status_not_requested(client: AsyncClient, db_session: AsyncSession):
    assessment_id = await _setup_complete_assessment(client, db_session)
    response = await client.get(f"/results/{assessment_id}/recommendations/status")
    assert response.status_code == 200
    assert response.json()["status"] == "not_requested"


@pytest.mark.anyio
async def test_viewing_results_never_calls_the_ai(client: AsyncClient, db_session: AsyncSession):
    """AI calls cost credits: they only happen when the user clicks."""
    with patch("app.routers.results._run_generation", new_callable=AsyncMock) as run:
        assessment_id = await _setup_complete_assessment(client, db_session)
        page = await client.get(f"/results/{assessment_id}")
        partial = await client.get(f"/results/{assessment_id}/recommendations")
    run.assert_not_called()
    assert "Get personalised recommendations" in page.text
    assert "Get personalised recommendations" in partial.text
    assert "rec-card" in page.text  # the free standard checklist is shown meanwhile


@pytest.mark.anyio
async def test_clicking_generate_starts_the_ai(client: AsyncClient, db_session: AsyncSession):
    with patch("app.routers.results._run_generation", new_callable=AsyncMock) as run:
        assessment_id = await _setup_complete_assessment(client, db_session)
        response = await client.post(f"/results/{assessment_id}/recommendations/regenerate")
    run.assert_called_once()
    assert "Building your personalised shopping list" in response.text


@pytest.mark.anyio
async def test_recommendation_status_ready(client: AsyncClient, db_session: AsyncSession):
    with patch("app.routers.results._run_generation", new_callable=AsyncMock):
        assessment_id = await _setup_complete_assessment(client, db_session)

    # Insert a recommendation so status is "ready"
    db_session.add(Recommendation(
        assessment_id=assessment_id, category="water", product_name="Tank",
        description="desc", estimated_price_low=10.0, estimated_price_high=20.0,
        impact_score_delta=5.0, priority=1,
    ))
    await db_session.flush()

    from app.routers.results import _generation_status
    _generation_status[assessment_id] = "ready"

    response = await client.get(f"/results/{assessment_id}/recommendations/status")
    assert response.json()["status"] == "ready"
