"""Functional tests for F-01: Household Profile Management."""
import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.assessment import Assessment
from app.models.household import Household


@pytest.mark.anyio
async def test_ac01_1_create_all_fields(client: AsyncClient, db_session: AsyncSession):
    data = {"display_name": "The Browns", "city_region": "Toronto, ON", "adults": "2", "children": "2", "pets": "1"}
    await client.post("/households/", data=data)
    result = await db_session.execute(select(Household))
    hh = result.scalars().first()
    assert hh.display_name == "The Browns"
    assert hh.city_region == "Toronto, ON"
    assert hh.adults == 2
    assert hh.children == 2
    assert hh.pets == 1


@pytest.mark.anyio
async def test_ac01_2_max_10_profiles(client: AsyncClient):
    for i in range(10):
        resp = await client.post("/households/", data={
            "display_name": f"Family {i}", "city_region": "City", "adults": "1", "children": "0", "pets": "0"
        })
        assert resp.status_code in (200, 303)
    # 11th should fail
    resp = await client.post("/households/", data={
        "display_name": "Family 10", "city_region": "City", "adults": "1", "children": "0", "pets": "0"
    })
    assert resp.status_code == 422
    assert "maximum" in resp.text.lower()


@pytest.mark.anyio
async def test_ac01_3_profile_selection_sets_session(client: AsyncClient, db_session: AsyncSession):
    await client.post("/households/", data={
        "display_name": "Session Test", "city_region": "City", "adults": "1", "children": "0", "pets": "0"
    })
    result = await db_session.execute(select(Household))
    hh = result.scalars().first()
    response = await client.post(f"/households/{hh.id}/select", follow_redirects=False)
    assert response.status_code == 303
    assert "/dashboard/" in response.headers["location"]


@pytest.mark.anyio
async def test_ac01_4_edit_all_fields(client: AsyncClient, db_session: AsyncSession):
    await client.post("/households/", data={
        "display_name": "Edit Test", "city_region": "City", "adults": "1", "children": "0", "pets": "0"
    })
    result = await db_session.execute(select(Household))
    hh = result.scalars().first()

    await client.post(f"/households/{hh.id}", data={
        "display_name": "Edit Test", "city_region": "New City", "adults": "3", "children": "1", "pets": "2"
    })
    await db_session.refresh(hh)
    assert hh.city_region == "New City"
    assert hh.adults == 3
    assert hh.children == 1
    assert hh.pets == 2


@pytest.mark.anyio
async def test_ac01_5_delete_cascades(client: AsyncClient, db_session: AsyncSession):
    await client.post("/households/", data={
        "display_name": "Cascade Test", "city_region": "City", "adults": "1", "children": "0", "pets": "0"
    })
    result = await db_session.execute(select(Household))
    hh = result.scalars().first()
    await client.post(f"/households/{hh.id}/select")

    # Create an assessment
    await client.post("/assessment/start")

    # Delete household
    await client.delete(f"/households/{hh.id}")

    # Assessment should be gone
    result2 = await db_session.execute(select(Assessment))
    assert result2.scalars().first() is None


@pytest.mark.anyio
async def test_ac01_6_active_profile_in_nav(client: AsyncClient, db_session: AsyncSession):
    await client.post("/households/", data={
        "display_name": "Nav Test Family", "city_region": "City", "adults": "1", "children": "0", "pets": "0"
    })
    result = await db_session.execute(select(Household))
    hh = result.scalars().first()
    await client.post(f"/households/{hh.id}/select")

    response = await client.get("/dashboard/")
    assert "Nav Test Family" in response.text
