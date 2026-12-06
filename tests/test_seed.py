"""A7. The clinic data is loaded from the file, and loading it twice changes nothing."""

from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.config import Settings
from app.seed import load_clinic_data

EXPECTED_COUNTS = {
    "clinic": 1,
    "clients": 8,
    "pets": 8,
    "appointments": 10,
    "invoices": 5,
    "staff_notes": 4,
    "messages": 47,
}


async def load(engine: AsyncEngine, data: dict[str, Any]) -> None:
    async with AsyncSession(engine) as session, session.begin():
        await load_clinic_data(session, data, Settings().automatic_openings)


async def counts(engine: AsyncEngine) -> dict[str, int]:
    async with engine.connect() as connection:
        return {
            table: await connection.scalar(text(f"SELECT count(*) FROM {table}"))
            for table in EXPECTED_COUNTS
        }


async def scalar(engine: AsyncEngine, sql: str) -> Any:
    async with engine.connect() as connection:
        return await connection.scalar(text(sql))


async def test_the_counts_match_the_file(engine: AsyncEngine, clinic_data: dict[str, Any]) -> None:
    await load(engine, clinic_data)
    assert await counts(engine) == EXPECTED_COUNTS


async def test_loading_twice_changes_nothing(
    engine: AsyncEngine, clinic_data: dict[str, Any]
) -> None:
    await load(engine, clinic_data)
    await load(engine, clinic_data)
    assert await counts(engine) == EXPECTED_COUNTS


async def test_the_clinic_row_holds_the_zone_and_the_date_of_the_data(
    engine: AsyncEngine, clinic_data: dict[str, Any]
) -> None:
    await load(engine, clinic_data)
    async with engine.connect() as connection:
        row = (await connection.execute(text("SELECT name, timezone, today FROM clinic"))).one()
    assert tuple(row) == ("Harbour Street Vets", "America/Bogota", date(2026, 3, 12))


async def test_local_times_get_the_offset_of_the_clinic(
    engine: AsyncEngine, clinic_data: dict[str, Any]
) -> None:
    """10:00 in Bogota is 15:00 UTC. Read as UTC, the visit would be five hours early."""
    await load(engine, clinic_data)
    assert await scalar(engine, "SELECT scheduled_at FROM appointments WHERE id = 'a1'") == (
        datetime(2026, 3, 13, 15, 0, tzinfo=UTC)
    )
    assert await scalar(engine, "SELECT cancelled_at FROM appointments WHERE id = 'a9'") == (
        datetime(2026, 3, 11, 22, 40, tzinfo=UTC)
    )
    # Sent on Monday 9 March at 21:40 in Bogota: already Tuesday in UTC.
    assert await scalar(engine, "SELECT sent_at FROM messages WHERE id = 'm141'") == (
        datetime(2026, 3, 10, 2, 40, tzinfo=UTC)
    )


async def test_a_pet_that_died_keeps_its_date(
    engine: AsyncEngine, clinic_data: dict[str, Any]
) -> None:
    await load(engine, clinic_data)
    assert await scalar(engine, "SELECT status_date FROM pets WHERE id = 'p8'") == date(
        2025, 11, 18
    )
    assert await scalar(engine, "SELECT count(*) FROM pets WHERE status_date IS NULL") == 7


async def test_clinic_messages_with_a_known_opening_are_marked_as_automatic(
    engine: AsyncEngine, clinic_data: dict[str, Any]
) -> None:
    await load(engine, clinic_data)
    async with engine.connect() as connection:
        rows = await connection.execute(text("SELECT id, automated FROM messages"))
        automated = {row.id: row.automated for row in rows}

    # The three that follow Leona's question, and Juno's reminder.
    assert [automated[m] for m in ("m142", "m143", "m144", "m2")] == [True] * 4
    # Written by a person at the clinic.
    assert [automated[m] for m in ("m140", "m4", "m8")] == [False] * 3
    # A client's message is never automatic, whatever its first words.
    inbound = {m["id"] for m in clinic_data["messages"] if m["direction"] == "inbound"}
    assert len(inbound) == 20
    assert not any(automated[m] for m in inbound)


async def test_a_client_message_that_starts_like_a_reminder_is_not_automatic(
    engine: AsyncEngine, clinic_data: dict[str, Any]
) -> None:
    clinic_data["messages"].append(
        {
            "id": "m900",
            "client_id": "c1",
            "direction": "inbound",
            "sent_at": "2026-03-11T10:00:00",
            "text": "Reminder: I still need the vaccination record.",
        }
    )
    await load(engine, clinic_data)
    assert await scalar(engine, "SELECT automated FROM messages WHERE id = 'm900'") is False
