"""
Live weather warnings and temperature from Environment and Climate Change Canada.

The household's free-text city is matched against the ~840 ECCC forecast locations
bundled in app/data/ec_cities.json (built from the MSC GeoMet citypageweather
collection), so no address or user data leaves the app — only the public location id.
Results are cached for a few minutes; any failure degrades to "no data" silently.
"""

import json
import logging
import time
import unicodedata
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from pathlib import Path

import httpx

from app.config import settings

logger = logging.getLogger(__name__)

CITY_PAGE_URL = "https://api.weather.gc.ca/collections/citypageweather-realtime/items/{id}"
CACHE_SECONDS = 600
TIMEOUT_SECONDS = 5.0

PROVINCES = {
    "ab": "ab",
    "alberta": "ab",
    "bc": "bc",
    "british columbia": "bc",
    "mb": "mb",
    "manitoba": "mb",
    "nb": "nb",
    "new brunswick": "nb",
    "nl": "nl",
    "newfoundland": "nl",
    "newfoundland and labrador": "nl",
    "ns": "ns",
    "nova scotia": "ns",
    "nt": "nt",
    "northwest territories": "nt",
    "nu": "nu",
    "nunavut": "nu",
    "on": "on",
    "ont": "on",
    "ontario": "on",
    "pe": "pe",
    "pei": "pe",
    "prince edward island": "pe",
    "qc": "qc",
    "que": "qc",
    "quebec": "qc",
    "sk": "sk",
    "saskatchewan": "sk",
    "yt": "yt",
    "yukon": "yt",
}

# Warnings that matter most for an ice-storm / outage planner.
WINTER_WORDS = ("freezing", "ice", "winter", "snow", "blizzard", "cold", "wind", "storm")


@dataclass
class Warning:
    title: str
    kind: str  # warning | watch | advisory | statement | ...
    url: str | None = None
    expires: datetime | None = None
    demo: bool = False

    @property
    def winter(self) -> bool:
        return any(w in self.title.lower() for w in WINTER_WORDS)

    @property
    def severe(self) -> bool:
        return self.kind in ("warning", "watch")


@dataclass
class LocalWeather:
    city: str
    region: str
    temperature_c: float | None = None
    warnings: list[Warning] = field(default_factory=list)

    @property
    def top_warning(self) -> Warning | None:
        if not self.warnings:
            return None
        order = {"warning": 0, "watch": 1, "advisory": 2}
        return sorted(self.warnings, key=lambda w: (order.get(w.kind, 3), not w.winter))[0]


def _norm(text: str | None) -> str:
    text = text or ""
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return " ".join(text.lower().replace(".", "").split())


@lru_cache(maxsize=1)
def _cities() -> list[dict]:
    path = Path(__file__).resolve().parent.parent / "data" / "ec_cities.json"
    return json.loads(path.read_text(encoding="utf-8"))


def find_city(city_region: str) -> dict | None:
    """Match "Kemptville, Ontario" / "Ottawa ON" to an ECCC forecast location."""
    if not city_region or not city_region.strip():
        return None
    parts = [p.strip() for p in city_region.replace(";", ",").split(",") if p.strip()]
    name = _norm(parts[0]) if parts else ""
    province = None
    for part in parts[1:]:
        province = PROVINCES.get(_norm(part)) or province
    if province is None:  # "Ottawa ON" with no comma
        words = name.rsplit(" ", 1)
        if len(words) == 2 and words[1] in PROVINCES:
            name, province = words[0], PROVINCES[words[1]]
    if not name:
        return None

    cities = _cities()

    def in_province(c: dict) -> bool:
        return province is None or c["id"].startswith(province + "-")

    for match in (
        lambda c: _norm(c["name"]) == name,
        lambda c: _norm(c["name"]).startswith(name),
        lambda c: name in _norm(c["region"]),
    ):
        hits = [c for c in cities if match(c) and in_province(c)]
        if hits:
            return hits[0]
    return None


_cache: dict[str, tuple[float, LocalWeather | None]] = {}


def _parse_time(raw: str | None) -> datetime | None:
    if not raw:
        return None
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None


def parse_city_page(city: dict, properties: dict) -> LocalWeather:
    weather = LocalWeather(city=city["name"], region=city["region"])
    temp = ((properties.get("currentConditions") or {}).get("temperature") or {}).get("value")
    if isinstance(temp, dict):
        temp = temp.get("en")
    try:
        weather.temperature_c = float(temp) if temp is not None else None
    except (TypeError, ValueError):
        weather.temperature_c = None

    now = datetime.now(UTC)
    for w in properties.get("warnings") or []:
        title = ((w.get("description") or {}).get("en") or "").strip()
        if not title:
            continue
        expires = _parse_time((w.get("expiryTime") or {}).get("en"))
        if expires and expires < now:
            continue
        if "ended" in title.lower():
            continue
        weather.warnings.append(
            Warning(
                title=title.capitalize(),
                kind=((w.get("type") or {}).get("en") or "").lower(),
                url=(w.get("url") or {}).get("en"),
                expires=expires,
            )
        )
    return weather


def _demo(city: dict | None, city_region: str) -> LocalWeather:
    return LocalWeather(
        city=city["name"] if city else city_region,
        region=city["region"] if city else city_region,
        temperature_c=-6.0,
        warnings=[
            Warning(
                title="Freezing rain warning",
                kind="warning",
                url="https://weather.gc.ca/",
                expires=datetime.now(UTC) + timedelta(hours=30),
                demo=True,
            )
        ],
    )


async def get_local_weather(city_region: str) -> LocalWeather | None:
    city = find_city(city_region)
    if settings.demo_weather_alert:
        return _demo(city, city_region)
    if city is None:
        return None

    cached = _cache.get(city["id"])
    if cached and time.monotonic() - cached[0] < CACHE_SECONDS:
        return cached[1]

    weather: LocalWeather | None = None
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as client:
            response = await client.get(CITY_PAGE_URL.format(id=city["id"]), params={"f": "json"})
            response.raise_for_status()
            weather = parse_city_page(city, response.json().get("properties") or {})
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("Weather lookup failed for %s: %s", city["id"], exc)
    _cache[city["id"]] = (time.monotonic(), weather)
    return weather
