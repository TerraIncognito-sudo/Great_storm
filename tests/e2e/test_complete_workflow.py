"""End-to-end tests simulating complete user workflows."""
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


MOCK_RECS = LLMRecommendationResponse(
    recommendations=[
        RecommendationItem(
            category="water",
            product_name="Water Tank 50L",
            description="A large water storage tank for emergencies.",
            estimated_price_low=45.0,
            estimated_price_high=75.0,
            impact_score_delta=20.0,
            priority=1,
        ),
        RecommendationItem(
            category="power",
            product_name="Portable Power Station 1500Wh",
            description="Powers essential devices during an outage.",
            estimated_price_low=399.0,
            estimated_price_high=599.0,
            impact_score_delta=25.0,
            priority=2,
        ),
    ]
)

POOR_ANSWERS = {
    1: {"water_litres_stored": "5", "water_filtration_method": "none"},
    2: {"food_days_stored": "2", "food_manual_cooking": ""},
    3: {"power_battery_wh": "0", "power_generator_watts": "0"},
    4: {"heat_grid_independent": "", "heat_spare_blankets": "", "heat_cold_weather_clothing": ""},
    5: {"comm_battery_radio": "", "comm_phone_power_bank": "", "comm_phone_days": "0"},
    6: {"first_aid_kit_present": "", "first_aid_cpr_trained": "", "first_aid_restock_date": ""},
    7: {"medications_required": "", "medications_days_supply": "0"},
    8: {"misc_pet_food_days": "0", "misc_vehicle_fuel_pct": "5", "misc_cash_on_hand": "0", "misc_documents_backed_up": ""},
}

GOOD_ANSWERS = {
    1: {"water_litres_stored": "200", "water_filtration_method": "boiling"},
    2: {"food_days_stored": "14", "food_manual_cooking": "on"},
    3: {"power_battery_wh": "1500", "power_generator_watts": "0"},
    4: {"heat_grid_independent": "on", "heat_spare_blankets": "on", "heat_cold_weather_clothing": "on"},
    5: {"comm_battery_radio": "on", "comm_phone_power_bank": "on", "comm_phone_days": "7"},
    6: {"first_aid_kit_present": "on", "first_aid_cpr_trained": "on", "first_aid_restock_date": "2024-06-01"},
    7: {"medications_required": "", "medications_days_supply": "0"},
    8: {"misc_pet_food_days": "0", "misc_vehicle_fuel_pct": "80", "misc_cash_on_hand": "500", "misc_documents_backed_up": "on"},
}


@pytest.mark.anyio
async def test_first_time_user_full_workflow(client: AsyncClient, db_session: AsyncSession):
    """Full journey: create household → complete assessment → view results."""
    with (
        patch("app.services.recommendations.chat_completion", new_callable=AsyncMock) as mock_llm,
        patch("app.services.recommendations.search_retailer_links", new_callable=AsyncMock) as mock_tavily,
    ):
        mock_llm.return_value = MOCK_RECS
        mock_tavily.return_value = []

        # 1. Visit root — redirected to households
        response = await client.get("/", follow_redirects=False)
        assert response.status_code == 303

        # 2. No profiles — redirected to new
        response = await client.get("/households/", follow_redirects=False)
        assert response.status_code == 303

        # 3. Create household
        response = await client.post("/households/", data={
            "display_name": "E2E Family",
            "city_region": "Ottawa, Ontario, Canada",
            "adults": "2",
            "children": "1",
            "pets": "1",
        })
        assert response.status_code == 200  # follows redirect to /households/

        # 4. Household appears on selection screen
        response = await client.get("/households/")
        assert "E2E Family" in response.text

        # 5. Select household
        result = await db_session.execute(select(Household))
        hh = result.scalars().first()
        response = await client.post(f"/households/{hh.id}/select", follow_redirects=False)
        assert response.status_code == 303

        # 6. Dashboard loads
        response = await client.get("/dashboard/")
        assert response.status_code == 200
        assert "E2E Family" in response.text

        # 7. Start assessment
        response = await client.post("/assessment/start", follow_redirects=False)
        assert response.status_code == 303
        assert "/assessment/step/1" in response.headers["location"]

        # 8. Complete all 8 steps
        for step in range(1, 9):
            response = await client.post(f"/assessment/step/{step}", data=POOR_ANSWERS[step])
            assert response.status_code in (200, 303)

        # 9. Assessment is complete
        result = await db_session.execute(select(Assessment))
        assessment = result.scalars().first()
        assert assessment.status == "complete"
        assert assessment.overall_score is not None

        # 10. 8 category scores exist
        result = await db_session.execute(select(CategoryScore))
        assert len(result.scalars().all()) == 8

        # 11. Results page loads
        response = await client.get(f"/results/{assessment.id}")
        assert response.status_code == 200
        assert "%" in response.text


@pytest.mark.anyio
async def test_returning_user_resumes_wizard(client: AsyncClient, db_session: AsyncSession):
    """User completes steps 1-4, leaves, returns, resumes from step 5."""
    # Create and select household
    await client.post("/households/", data={
        "display_name": "Resume Test", "city_region": "Ottawa, ON",
        "adults": "1", "children": "0", "pets": "0"
    })
    result = await db_session.execute(select(Household))
    hh = result.scalars().first()
    await client.post(f"/households/{hh.id}/select")

    # Start assessment
    await client.post("/assessment/start")

    # Complete steps 1-4
    for step in range(1, 5):
        await client.post(f"/assessment/step/{step}", data=POOR_ANSWERS[step])

    # Navigate away (go to dashboard)
    response = await client.get("/dashboard/")
    assert response.status_code == 200

    # Resume — should go to step 5
    response = await client.get("/assessment/resume", follow_redirects=False)
    assert response.status_code == 303
    assert "/assessment/step/5" in response.headers["location"]

    # Complete remaining steps
    for step in range(5, 9):
        await client.post(f"/assessment/step/{step}", data=POOR_ANSWERS[step])

    result = await db_session.execute(select(Assessment))
    assessment = result.scalars().first()
    assert assessment.status == "complete"


@pytest.mark.anyio
async def test_external_api_failure_graceful_degradation(client: AsyncClient, db_session: AsyncSession):
    """OpenRouter and Tavily both fail — results page still renders."""
    with (
        patch("app.services.recommendations.get_openrouter_client") as mock_client_factory,
        patch("app.services.recommendations.get_tavily_client") as mock_tavily_factory,
    ):
        # Make OpenRouter client raise
        mock_client_factory.side_effect = RuntimeError("API unavailable")
        mock_tavily_factory.side_effect = RuntimeError("Search unavailable")

        # Setup household and complete assessment
        await client.post("/households/", data={
            "display_name": "API Fail Test", "city_region": "Ottawa, ON",
            "adults": "1", "children": "0", "pets": "0"
        })
        result = await db_session.execute(select(Household))
        hh = result.scalars().first()
        await client.post(f"/households/{hh.id}/select")
        await client.post("/assessment/start")
        for step in range(1, 9):
            await client.post(f"/assessment/step/{step}", data=POOR_ANSWERS[step])

        result = await db_session.execute(select(Assessment))
        assessment = result.scalars().first()

        # Results page should still load
        response = await client.get(f"/results/{assessment.id}")
        assert response.status_code == 200

        # Recommendations endpoint should not crash
        response = await client.get(f"/results/{assessment.id}/recommendations")
        assert response.status_code == 200


@pytest.mark.anyio
async def test_budget_filter_workflow(client: AsyncClient, db_session: AsyncSession):
    """User views results, sets budget, sees items filtered."""
    with patch("app.routers.results._run_generation", new_callable=AsyncMock):
        await client.post("/households/", data={
            "display_name": "Budget Test", "city_region": "Ottawa, ON",
            "adults": "1", "children": "0", "pets": "0"
        })
        result = await db_session.execute(select(Household))
        hh = result.scalars().first()
        await client.post(f"/households/{hh.id}/select")
        await client.post("/assessment/start")
        for step in range(1, 9):
            await client.post(f"/assessment/step/{step}", data=POOR_ANSWERS[step])

        result = await db_session.execute(select(Assessment))
        assessment = result.scalars().first()

    # Seed recommendations
    items = [
        ("Cheap Item", 20.0, 1),
        ("Mid Item", 100.0, 2),
        ("Expensive Item", 500.0, 3),
    ]
    for name, price, priority in items:
        db_session.add(Recommendation(
            assessment_id=assessment.id,
            category="water",
            product_name=name,
            description="desc",
            estimated_price_low=price,
            estimated_price_high=price * 1.5,
            impact_score_delta=10.0,
            priority=priority,
        ))
    await db_session.flush()

    # Apply tight budget — only first item should be affordable
    response = await client.post(
        f"/results/{assessment.id}/recommendations/filter",
        data={"budget": "50"},
    )
    assert response.status_code == 200
    assert "Cheap Item" in response.text
    assert "Expensive Item" in response.text
    # Over-budget items should be dimmed
    assert "over budget" in response.text.lower() or "opacity" in response.text
