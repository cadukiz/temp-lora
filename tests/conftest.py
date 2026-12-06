"""Shared fixtures. The tests run on a real PostgreSQL 16, in a database of their own."""

import asyncio
import json
import os
import pathlib
import subprocess
import sys
from collections.abc import AsyncIterator, Callable
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+asyncpg://vet:vet@localhost:5455/vet_test"
)

# Set before the application is imported: the app and Alembic read these.
os.environ["DATABASE_URL"] = TEST_DATABASE_URL
os.environ["OPENROUTER_API_KEY"] = ""  # no test ever calls a real model

DATA_TABLES = (
    "clinic, clients, pets, appointments, invoices, staff_notes, messages, "
    "calls, call_cards, card_versions, llm_calls"
)


async def _recreate_database() -> None:
    url = make_url(TEST_DATABASE_URL)
    assert url.database is not None
    assert url.database.endswith("_test"), "the tests only ever drop a database named *_test"
    admin = create_async_engine(
        url.set(database="postgres"), isolation_level="AUTOCOMMIT", poolclass=NullPool
    )
    async with admin.connect() as connection:
        await connection.execute(text(f'DROP DATABASE IF EXISTS "{url.database}" WITH (FORCE)'))
        await connection.execute(text(f'CREATE DATABASE "{url.database}"'))
    await admin.dispose()


@pytest.fixture(scope="session", autouse=True)
def database() -> None:
    """An empty database, then every migration. So each run proves the migrations apply."""
    asyncio.run(_recreate_database())
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        check=True,
        capture_output=True,
        env={**os.environ, "DATABASE_URL": TEST_DATABASE_URL},
    )


@pytest.fixture
async def engine() -> AsyncIterator[AsyncEngine]:
    """A fresh engine and empty tables for each test."""
    engine = create_async_engine(TEST_DATABASE_URL, poolclass=NullPool)
    async with engine.begin() as connection:
        await connection.execute(text(f"TRUNCATE {DATA_TABLES} RESTART IDENTITY CASCADE"))
    yield engine
    await engine.dispose()


DATA = pathlib.Path(__file__).parent.parent / "data"


class TickingClock:
    """A clock for tests. It starts on the date of the example data, at 09:00 in the
    clinic, and moves one second each time it is read, so two calls never share a time."""

    def __init__(self) -> None:
        self.current = datetime(2026, 3, 12, 9, 0, tzinfo=ZoneInfo("America/Bogota"))

    def now(self) -> datetime:
        self.current += timedelta(seconds=1)
        return self.current


@pytest.fixture
def clinic_data() -> dict[str, Any]:
    data: dict[str, Any] = json.loads((DATA / "clinic.json").read_text())
    return data


@pytest.fixture
def clock() -> TickingClock:
    return TickingClock()


@pytest.fixture
async def seeded(engine: AsyncEngine, clinic_data: dict[str, Any]) -> None:
    """The clinic data of the exercise, loaded as the seed loads it."""
    from app.config import Settings
    from app.seed import load_clinic_data

    async with AsyncSession(engine) as session, session.begin():
        await load_clinic_data(session, clinic_data, Settings().automatic_openings)


MakeApp = Callable[..., FastAPI]


@pytest.fixture
async def make_app(seeded: None, clock: TickingClock) -> AsyncIterator[MakeApp]:
    """Builds the application on the test database, with the test clock.

    Without a model the workflow is switched off. A test that needs the workflow
    passes a fake model, and may change a setting such as the time limit.
    """
    from app.config import Settings
    from app.main import create_app

    made: list[FastAPI] = []

    def make(fake_model: Any = None, /, **settings: Any) -> FastAPI:
        application = create_app(
            Settings(database_url=TEST_DATABASE_URL, openrouter_api_key="", **settings),
            clock=clock,
            model=fake_model,
        )
        made.append(application)
        return application

    yield make
    for application in made:
        await application.state.context.close()


@pytest.fixture
def app(make_app: MakeApp) -> FastAPI:
    """The application with the model switched off."""
    return make_app()


def client_for(application: FastAPI) -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=application), base_url="http://test")


@pytest.fixture
async def api(app: FastAPI) -> AsyncIterator[AsyncClient]:
    async with client_for(app) as client:
        yield client
