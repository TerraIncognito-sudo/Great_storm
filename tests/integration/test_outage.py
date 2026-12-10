import pytest
from httpx import AsyncClient

import app.routers.outage as outage_router
from app.services.weather import LocalWeather, Warning

ANSWERS = {
    1: {"water_well": "on", "water_litres_stored": "10"},
    2: {"food_days_stored": "5"},
    3: {"power_battery_wh": "0", "power_generator_watts": "0"},
    4: {"heat_spare_blankets": "on"},
    5: {"comm_battery_radio": "on"},
    6: {},
    7: {"medications_power_device": "on"},
    8: {"misc_vehicle_fuel_pct": "60", "misc_cash_on_hand": "50"},
}


async def _complete(client: AsyncClient) -> str:
    await client.post(
        "/households/",
        data={
            "display_name": "Outage Fam",
            "city_region": "Kemptville, Ontario",
            "adults": "2",
            "children": "0",
            "pets": "0",
        },
    )
    await client.post("/assessment/start")
    r = None
    for step in range(1, 9):
        r = await client.post(
            f"/assessment/step/{step}", data=ANSWERS[step], follow_redirects=False
        )
    return r.headers["location"]


@pytest.mark.anyio
async def test_results_show_hours_you_can_last(client: AsyncClient):
    results_url = await _complete(client)
    page = (await client.get(results_url)).text
    assert "IF THE POWER WENT OUT RIGHT NOW" in page
    assert "Medical runs out first" in page  # powered device, no backup
    dash = (await client.get("/dashboard/")).text
    assert "IF THE POWER WENT OUT RIGHT NOW" in dash


@pytest.mark.anyio
async def test_outage_mode_uses_assessment(client: AsyncClient):
    await _complete(client)
    r = await client.get("/outage/")
    assert r.status_code == 200
    assert '"well": true' in r.text and '"medical_device": true' in r.text
    assert "Carbon monoxide" in r.text


@pytest.mark.anyio
async def test_outage_mode_requires_household(client: AsyncClient):
    r = await client.get("/outage/", follow_redirects=False)
    assert r.status_code == 303


@pytest.mark.anyio
async def test_print_plan(client: AsyncClient):
    results_url = await _complete(client)
    r = await client.get(results_url + "/print")
    assert r.status_code == 200
    assert "OUTAGE PLAN" in r.text and "Your well pump stops" in r.text


@pytest.mark.anyio
async def test_weather_banner_with_warning_lists_gaps(client: AsyncClient, monkeypatch):
    await _complete(client)

    async def fake(_):
        return LocalWeather(
            city="Kemptville",
            region="x",
            temperature_c=-3,
            warnings=[Warning(title="Freezing rain warning", kind="warning")],
        )

    monkeypatch.setattr(outage_router, "get_local_weather", fake)
    r = await client.get("/weather/banner")
    assert "Freezing rain warning" in r.text
    assert "what's still missing" in r.text
    assert "Medications" in r.text  # device with no backup is a critical gap


@pytest.mark.anyio
async def test_weather_banner_quiet_without_data(client: AsyncClient):
    await _complete(client)
    r = await client.get("/weather/banner")
    assert r.status_code == 200 and r.text.strip() == ""


@pytest.mark.anyio
async def test_service_worker_served_from_root(client: AsyncClient):
    r = await client.get("/sw.js")
    assert r.status_code == 200 and "javascript" in r.headers["content-type"]
    assert (await client.get("/offline")).status_code == 200
