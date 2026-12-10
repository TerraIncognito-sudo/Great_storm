"""Shared pytest fixtures for all test layers."""
import asyncio
from collections.abc import AsyncGenerator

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

    app.dependency_overrides[get_db] = override_get_db
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        follow_redirects=True,
    ) as ac:
        yield ac
    app.dependency_overrides.clear()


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
