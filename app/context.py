"""What every request needs: the settings, the database, the clock and the workflow.

One object, built once by `create_context` and passed to the services. A test
builds it with a clock and a model client of its own, so nothing is patched.
"""

import pathlib
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass

from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.clock import Clock, SystemClock
from app.config import Settings, get_settings
from app.db import DatabaseFailed, make_engine, make_session_factory
from app.timings import Timings
from app.workflow.client import ModelClient, OpenRouterClient
from app.workflow.runner import Workflow

PROMPTS = pathlib.Path(__file__).parent.parent / "prompts"


@dataclass
class AppContext:
    settings: Settings
    engine: AsyncEngine
    sessions: async_sessionmaker[AsyncSession]
    clock: Clock
    workflow: Workflow
    model: ModelClient | None

    @asynccontextmanager
    async def transaction(self, timings: Timings) -> AsyncIterator[AsyncSession]:
        """A session that commits at the end and gives its connection back.

        The time inside the block counts as database time. No model is called
        inside it, so a slow model never holds a connection. A statement that
        fails raises `DatabaseFailed`, which names the kind of the failure only.
        """
        with timings.database():
            try:
                async with self.sessions() as session, session.begin():
                    yield session
            except DBAPIError as error:
                raise DatabaseFailed(type(error).__name__) from None

    async def close(self) -> None:
        """Let the late answers finish, then give back the connections."""
        await self.workflow.drain()
        if isinstance(self.model, OpenRouterClient):
            await self.model.close()
        await self.engine.dispose()


def create_context(
    settings: Settings | None = None,
    *,
    clock: Clock | None = None,
    model: ModelClient | None = None,
) -> AppContext:
    """Put the parts together. A test passes its own settings, clock and model.

    Without a key, and without a model passed in, the workflow is off: every
    card is saved with its facts and the model status `off`.
    """
    settings = settings or get_settings()
    engine = make_engine(settings.database_url)
    sessions = make_session_factory(engine)
    if model is None and settings.openrouter_api_key:
        model = OpenRouterClient(settings.openrouter_api_key, settings.openrouter_base_url)
    workflow = Workflow(
        client=model,
        model=settings.model,
        system_prompt=(PROMPTS / "likely_reason.md").read_text(),
        sessions=sessions,
        hard_limit_s=settings.prepare_time_limit_ms / 1000,
        procedure_words=settings.procedure_words,
        booking_phrases=settings.booking_phrases,
    )
    return AppContext(
        settings=settings,
        engine=engine,
        sessions=sessions,
        clock=clock or SystemClock(),
        workflow=workflow,
        model=model,
    )
