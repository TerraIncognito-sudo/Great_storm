"""Editing a completed assessment section by section."""
import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.assessment import Assessment, AssessmentAnswer
from app.models.household import Household
from app.models.recommendation import Recommendation
from app.models.score import CategoryScore

ANSWERS = {
    1: {"water_litres_stored": "10", "water_filtration_method": "none"},
    2: {"food_days_stored": "14", "food_manual_cooking": "on"},
    3: {"power_battery_wh": "0", "power_generator_watts": "0"},
    4: {"heat_spare_blankets": "on"},
    5: {"comm_battery_radio": "on", "comm_phone_power_bank": "on", "comm_phone_days": "3"},
    6: {"first_aid_kit_present": "on", "first_aid_cpr_trained": "on", "first_aid_restock_date": ""},
    7: {"medications_days_supply": "0"},
    8: {"misc_vehicle_fuel_pct": "75", "misc_cash_on_hand": "200"},
}


async def _completed(client: AsyncClient, db: AsyncSession) -> Assessment:
    await client.post("/households/", data={
        "display_name": "Edit Me", "city_region": "Ottawa, ON", "adults": "2", "children": "0", "pets": "0",
    })
    await client.post("/assessment/start")
    for step in range(1, 9):
        await client.post(f"/assessment/step/{step}", data=ANSWERS[step])
    return (await db.execute(select(Assessment))).scalars().one()


async def _score(db: AsyncSession, assessment_id: int, category: str) -> CategoryScore:
    await db.flush()
    db.expire_all()
    return (await db.execute(select(CategoryScore).where(
        CategoryScore.assessment_id == assessment_id, CategoryScore.category == category
    ))).scalars().one()


@pytest.mark.anyio
async def test_edit_page_renders_any_section(client: AsyncClient, db_session: AsyncSession):
    a = await _completed(client, db_session)
    response = await client.get(f"/assessment/{a.id}/edit/6")
    assert response.status_code == 200
    assert "EDITING YOUR COMPLETED ASSESSMENT" in response.text
    # every other section heading is a jump link
    assert response.text.count("data-jump=") == 7


@pytest.mark.anyio
async def test_saving_an_edit_rescores_and_returns_to_results(client: AsyncClient, db_session: AsyncSession):
    a = await _completed(client, db_session)
    a_id, old_overall = a.id, a.overall_score
    assert (await _score(db_session, a_id, "water")).severity == "critical"

    response = await client.post(
        f"/assessment/{a_id}/edit/1",
        data={"water_well": "on", "water_well_backup": "on", "water_litres_stored": "0",
              "water_filtration_method": "none", "then": "results"},
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert response.headers["location"] == f"/results/{a_id}?updated=water"

    assert (await _score(db_session, a_id, "water")).score == 100.0
    a = await db_session.get(Assessment, a_id)
    assert a.status == "complete"
    assert a.overall_score > old_overall
    # still one assessment — edited in place
    assert len((await db_session.execute(select(Assessment))).scalars().all()) == 1


@pytest.mark.anyio
async def test_jump_saves_then_goes_to_clicked_section(client: AsyncClient, db_session: AsyncSession):
    a = await _completed(client, db_session)
    response = await client.post(
        f"/assessment/{a.id}/edit/2",
        data={"food_days_stored": "3", "jump": "5", "then": "3"},
        follow_redirects=False,
    )
    assert response.headers["location"] == f"/assessment/{a.id}/edit/5"
    row = (await db_session.execute(select(AssessmentAnswer).where(
        AssessmentAnswer.assessment_id == a.id, AssessmentAnswer.question_key == "food_days_stored"
    ))).scalars().one()
    assert row.answer_value == "3.0"


@pytest.mark.anyio
async def test_gap_change_marks_recommendations_outdated(client: AsyncClient, db_session: AsyncSession):
    a = await _completed(client, db_session)
    a_id = a.id
    db_session.add(Recommendation(
        assessment_id=a_id, category="water", product_name="Old tank", description="d",
        estimated_price_low=10, estimated_price_high=20, impact_score_delta=5, priority=1,
    ))
    await db_session.flush()

    await client.post(f"/assessment/{a_id}/edit/1", data={"water_litres_stored": "500"})
    db_session.expire_all()
    recs = (await db_session.execute(select(Recommendation))).scalars().all()
    # kept (they cost an AI call), but flagged so the user can choose to update them
    assert [(r.product_name, r.outdated) for r in recs] == [("Old tank", True)]
    page = await client.get(f"/results/{a_id}/recommendations")
    assert "Your answers changed since these were made" in page.text


@pytest.mark.anyio
async def test_unchanged_gaps_keep_cached_recommendations(client: AsyncClient, db_session: AsyncSession):
    a = await _completed(client, db_session)
    db_session.add(Recommendation(
        assessment_id=a.id, category="water", product_name="Keep me", description="d",
        estimated_price_low=10, estimated_price_high=20, impact_score_delta=5, priority=1,
    ))
    await db_session.flush()

    # Re-save the comms section with the same answers: no gap changes
    await client.post(f"/assessment/{a.id}/edit/5", data=ANSWERS[5])
    recs = (await db_session.execute(select(Recommendation))).scalars().all()
    assert [r.product_name for r in recs] == ["Keep me"]


@pytest.mark.anyio
async def test_edit_validation_error_shows_inline(client: AsyncClient, db_session: AsyncSession):
    a = await _completed(client, db_session)
    response = await client.post(f"/assessment/{a.id}/edit/1", data={"water_litres_stored": "-1"})
    assert response.status_code == 422
    assert "at least" in response.text


@pytest.mark.anyio
async def test_cannot_edit_another_households_assessment(client: AsyncClient, db_session: AsyncSession):
    a = await _completed(client, db_session)
    await client.post("/households/", data={
        "display_name": "Someone Else", "city_region": "Ottawa", "adults": "1", "children": "0", "pets": "0",
    })  # creating selects the new household
    response = await client.get(f"/assessment/{a.id}/edit/1", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/dashboard/"


@pytest.mark.anyio
async def test_results_rows_link_to_edit_sections(client: AsyncClient, db_session: AsyncSession):
    a = await _completed(client, db_session)
    response = await client.get(f"/results/{a.id}")
    assert f'href="/assessment/{a.id}/edit/1"' in response.text
    assert f'href="/assessment/{a.id}/edit/8"' in response.text


@pytest.mark.anyio
async def test_generation_for_deleted_assessment_is_discarded(client: AsyncClient, db_session: AsyncSession):
    """A slow generation that finishes after its household was deleted must not save orphan rows."""
    from unittest.mock import patch

    from app.routers import results as results_router

    async def fake_generate(assessment_id, household, scores, db, answers=None):
        db.add(Recommendation(
            assessment_id=assessment_id, category="water", product_name="Orphan", description="d",
            estimated_price_low=1, estimated_price_high=2, impact_score_delta=1, priority=1,
        ))
        await db.flush()

    with patch.object(results_router, "generate_recommendations", fake_generate):
        await results_router._run_generation(999, None, [])
    rows = (await db_session.execute(select(Recommendation))).scalars().all()
    assert rows == []
    assert 999 not in results_router._generation_status
