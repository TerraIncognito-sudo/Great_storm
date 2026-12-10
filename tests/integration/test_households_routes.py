"""Integration tests for household routes."""
import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.household import Household


@pytest.mark.anyio
async def test_get_households_no_profiles_redirects_to_new(client: AsyncClient):
    response = await client.get("/households/", follow_redirects=False)
    assert response.status_code in (302, 303)
    assert "/households/new" in response.headers["location"]


@pytest.mark.anyio
async def test_get_households_no_profiles_follows_redirect(client: AsyncClient):
    response = await client.get("/households/")
    assert response.status_code == 200
    assert "Create your household" in response.text


@pytest.mark.anyio
async def test_post_create_household_valid(
    client: AsyncClient, db_session: AsyncSession, sample_household_data: dict
):
    response = await client.post("/households/", data=sample_household_data, follow_redirects=False)
    assert response.status_code == 303

    result = await db_session.execute(select(Household))
    households = result.scalars().all()
    assert len(households) == 1
    assert households[0].display_name == "Test Family"


@pytest.mark.anyio
async def test_post_create_household_missing_name(client: AsyncClient):
    data = {"display_name": "", "city_region": "Ottawa", "adults": "1", "children": "0", "pets": "0"}
    response = await client.post("/households/", data=data)
    assert response.status_code == 422
    assert "required" in response.text.lower() or "Name" in response.text


@pytest.mark.anyio
async def test_post_create_household_duplicate_name(
    client: AsyncClient, sample_household_data: dict
):
    await client.post("/households/", data=sample_household_data)
    response = await client.post("/households/", data=sample_household_data)
    assert response.status_code == 422
    assert "already exists" in response.text.lower()


@pytest.mark.anyio
async def test_get_households_shows_profiles(client: AsyncClient, sample_household_data: dict):
    await client.post("/households/", data=sample_household_data)
    response = await client.get("/households/")
    assert response.status_code == 200
    assert "Test Family" in response.text


@pytest.mark.anyio
async def test_get_edit_form(client: AsyncClient, sample_household_data: dict):
    await client.post("/households/", data=sample_household_data)
    # Get the household id
    from sqlalchemy import select
    from app.models.household import Household
    # We use the client fixture which uses db_session
    response = await client.get("/households/")
    assert "Test Family" in response.text
    # Edit link contains household id
    import re
    ids = re.findall(r"/households/(\d+)/edit", response.text)
    assert len(ids) > 0
    edit_response = await client.get(f"/households/{ids[0]}/edit")
    assert edit_response.status_code == 200
    assert "Test Family" in edit_response.text


@pytest.mark.anyio
async def test_post_update_household(client: AsyncClient, sample_household_data: dict, db_session: AsyncSession):
    await client.post("/households/", data=sample_household_data)
    result = await db_session.execute(select(Household))
    hh = result.scalars().first()
    
    update_data = {**sample_household_data, "city_region": "Vancouver, BC"}
    response = await client.post(f"/households/{hh.id}", data=update_data, follow_redirects=False)
    assert response.status_code == 303

    await db_session.refresh(hh)
    assert hh.city_region == "Vancouver, BC"


@pytest.mark.anyio
async def test_delete_household(client: AsyncClient, sample_household_data: dict, db_session: AsyncSession):
    await client.post("/households/", data=sample_household_data)
    result = await db_session.execute(select(Household))
    hh = result.scalars().first()
    
    response = await client.delete(f"/households/{hh.id}", follow_redirects=False)
    assert response.status_code == 303

    result2 = await db_session.execute(select(Household))
    assert result2.scalars().first() is None


@pytest.mark.anyio
async def test_select_household_sets_session(client: AsyncClient, sample_household_data: dict, db_session: AsyncSession):
    await client.post("/households/", data=sample_household_data)
    result = await db_session.execute(select(Household))
    hh = result.scalars().first()

    response = await client.post(f"/households/{hh.id}/select", follow_redirects=False)
    assert response.status_code == 303
    assert "/dashboard/" in response.headers["location"]


@pytest.mark.anyio
async def test_logout_redirects_to_households(client: AsyncClient, sample_household_data: dict, db_session: AsyncSession):
    await client.post("/households/", data=sample_household_data)
    result = await db_session.execute(select(Household))
    hh = result.scalars().first()
    await client.post(f"/households/{hh.id}/select")

    response = await client.post("/households/logout", follow_redirects=False)
    assert response.status_code == 303
    assert "/households/" in response.headers["location"]
