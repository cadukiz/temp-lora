"""The database engine and the session factory."""

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)


class DatabaseFailed(Exception):
    """A statement failed. The error names the kind of failure and nothing else.

    PostgreSQL's own message can repeat the row that failed, with a phone number,
    a note or the model's line in it. The driver's error carries that message into
    a traceback, so it is dropped, not chained (plan/security.md).
    """


def make_engine(url: str) -> AsyncEngine:
    # An error never repeats the values of its statement (plan/security.md).
    return create_async_engine(url, pool_pre_ping=True, hide_parameters=True)


def make_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    # Objects stay usable after a commit, so a card can be built once the session is released.
    return async_sessionmaker(engine, expire_on_commit=False)
