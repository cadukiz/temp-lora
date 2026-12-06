"""Security: a database error never carries the values of its statement into a log.

See plan/security.md. A phone number, a note or the model's line can be a value
of a statement that fails."""

import traceback

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.pool import NullPool

from app.config import Settings
from app.context import create_context
from app.db import DatabaseFailed, make_engine
from app.timings import Timings
from tests.conftest import TEST_DATABASE_URL

PHONE, NOTE = "+15559990001", "A-NOTE-NOBODY-SHOULD-LOG"
# The status is not one of the list, so a check constraint refuses the row.
FAILING = text(
    "INSERT INTO calls (id, from_phone, answered_by_role, status, note, received_at) "
    "VALUES ('probe-1', :phone, 'front_desk', 'not-a-status', :note, now())"
)
VALUES = {"phone": PHONE, "note": NOTE}


def printed(error: BaseException) -> str:
    """The error as a log prints it: the whole traceback, with the errors it came from."""
    return "".join(traceback.format_exception(error))


async def test_the_text_of_a_failed_statement_holds_none_of_its_values(
    engine: AsyncEngine,
) -> None:
    """The control is an engine made without the setting: its error repeats both values."""
    texts = {}
    engines = {
        "ours": make_engine(TEST_DATABASE_URL),
        "plain": create_async_engine(TEST_DATABASE_URL, poolclass=NullPool),
    }
    for name, one in engines.items():
        with pytest.raises(DBAPIError) as raised:
            async with one.begin() as connection:
                await connection.execute(FAILING, VALUES)
        texts[name] = str(raised.value)
        await one.dispose()

    assert PHONE in texts["plain"] and NOTE in texts["plain"]
    assert PHONE not in texts["ours"] and NOTE not in texts["ours"]
    assert "ck_calls_status" in texts["ours"], "the error still says what failed"


async def test_a_statement_that_fails_in_a_transaction_reaches_a_log_with_no_value(
    engine: AsyncEngine,
) -> None:
    """PostgreSQL's own message repeats the row that failed, and the driver's error
    carries it into a traceback. So a transaction raises an error of its own, which
    names the kind only. The control is the first half: the raw error, as a log
    prints it, holds both values."""
    ctx = create_context(Settings(database_url=TEST_DATABASE_URL, openrouter_api_key=""))
    try:
        with pytest.raises(DBAPIError) as raw:
            async with ctx.engine.begin() as connection:
                await connection.execute(FAILING, VALUES)
        with pytest.raises(DatabaseFailed) as raised:
            async with ctx.transaction(Timings()) as session:
                await session.execute(FAILING, VALUES)
    finally:
        await ctx.close()

    assert PHONE in printed(raw.value) and NOTE in printed(raw.value)
    assert PHONE not in printed(raised.value) and NOTE not in printed(raised.value)
    assert str(raised.value) == "IntegrityError"
