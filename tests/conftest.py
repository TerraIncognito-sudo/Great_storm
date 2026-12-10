"""Shared pytest fixtures for all test layers."""
import asyncio
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.database import Base, get_db
from app.main import app

TEST_DATABASE_URL = "sqlite+aiosqlite:///:memory:"


@pytest.fixture(scope="session")
def anyio_backend():
    return "asyncio"


@pytest_asyncio.fixture(scope="function")
async def db_session() -> AsyncGenerator[AsyncSession, None]:
    """In-memory SQLite session with all tables created fresh for each test."""
    engine = create_async_engine(TEST_DATABASE_URL, echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    async with session_factory() as session:
        yield session
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await engine.dispose()


@pytest_asyncio.fixture(scope="function")
async def client(db_session: AsyncSession) -> AsyncGenerator[AsyncClient, None]:
    """AsyncClient with get_db dependency overridden to use test DB session."""

    async def override_get_db():
        yield db_session

    @asynccontextmanager
    async def test_session_factory():
        # Background recommendation generation must use the test DB, never ./data/great_storm.db
        yield db_session

    from app.routers import results as results_router

    results_router._generation_status.clear()
    results_router._generation_errors.clear()
    original_factory = results_router.AsyncSessionLocal
    results_router.AsyncSessionLocal = test_session_factory
    app.dependency_overrides[get_db] = override_get_db
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        follow_redirects=True,
    ) as ac:
        yield ac
    app.dependency_overrides.clear()
    results_router.AsyncSessionLocal = original_factory


@pytest.fixture
def sample_household_data() -> dict:
    return {
        "display_name": "Test Family",
        "city_region": "Ottawa, Ontario, Canada",
        "adults": "2",
        "children": "1",
        "pets": "1",
    }


@pytest.fixture
def sample_household_schema():
    from app.schemas.households import HouseholdSchema
    from datetime import datetime
    return HouseholdSchema(
        id=1,
        display_name="Test Family",
        city_region="Ottawa, Ontario, Canada",
        adults=2,
        children=1,
        pets=1,
        created_at=datetime(2024, 1, 1),
        updated_at=datetime(2024, 1, 1),
    )


@pytest.fixture(autouse=True)
def _no_live_api_keys(monkeypatch):
    """Tests must never call OpenRouter or Tavily with the developer's real .env keys."""
    from app.config import settings

    monkeypatch.setattr(settings, "openrouter_api_key", "")
    monkeypatch.setattr(settings, "tavily_api_key", "")


@pytest.fixture(autouse=True)
def _no_live_weather(monkeypatch):
    """Tests must never call Environment Canada; individual tests patch in their own data."""
    import app.routers.outage as outage_router
    from app.config import settings

    async def _none(_city_region):
        return None

    monkeypatch.setattr(settings, "demo_weather_alert", False)
    monkeypatch.setattr(outage_router, "get_local_weather", _none)
