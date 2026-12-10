from datetime import UTC, datetime, timedelta

import pytest

from app.services import weather
from app.services.weather import find_city, parse_city_page


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Kemptville, Ontario", "Kemptville"),
        ("Ottawa ON", "Ottawa"),
        ("ottawa", "Ottawa"),
        ("Montreal, QC", "Montréal"),
        ("Orillia, Ont.", "Orillia"),
    ],
)
def test_find_city(text, expected):
    assert find_city(text)["name"] == expected


def test_find_city_unknown():
    assert find_city("Nowhere at all") is None
    assert find_city("") is None


def _page(warnings, temp=-4.2):
    return {"currentConditions": {"temperature": {"value": {"en": temp}}}, "warnings": warnings}


def _warning(title, kind="warning", hours=6):
    expiry = (datetime.now(UTC) + timedelta(hours=hours)).isoformat().replace("+00:00", "Z")
    return {
        "type": {"en": kind},
        "description": {"en": title},
        "expiryTime": {"en": expiry},
        "url": {"en": "https://weather.gc.ca/warnings/x"},
    }


def test_parse_city_page_picks_most_severe_warning():
    city = find_city("Kemptville, Ontario")
    w = parse_city_page(
        city,
        _page(
            [
                _warning("SPECIAL WEATHER STATEMENT", "statement"),
                _warning("FREEZING RAIN WARNING", "warning"),
                _warning("OLD WARNING", "warning", hours=-2),  # expired
            ]
        ),
    )
    assert w.temperature_c == -4.2
    assert len(w.warnings) == 2
    assert w.top_warning.title == "Freezing rain warning"
    assert w.top_warning.winter and w.top_warning.severe


@pytest.mark.anyio
async def test_demo_alert(monkeypatch):
    monkeypatch.setattr(weather.settings, "demo_weather_alert", True)
    w = await weather.get_local_weather("Kemptville, Ontario")
    assert w.top_warning.demo and "Freezing rain" in w.top_warning.title
