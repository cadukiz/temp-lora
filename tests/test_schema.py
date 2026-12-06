"""T15. The schema: the migrations apply, schema.sql is current, and bad rows are refused."""

import os
import pathlib
import subprocess
import sys
from datetime import datetime
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine

ROOT = pathlib.Path(__file__).parent.parent

EXPECTED_TABLES = {
    "clinic",
    "clients",
    "pets",
    "appointments",
    "invoices",
    "staff_notes",
    "messages",
    "calls",
    "call_cards",
    "card_versions",
    "llm_calls",
}

# A valid row for each table, so that a test changes one value and names the rule it breaks.
CLIENT = """
    INSERT INTO clients (id, name, phone, client_since)
    VALUES ('c1', 'A Client', :phone, '2024-01-01')
"""
PET = """
    INSERT INTO pets (id, client_id, name, species, status, status_date)
    VALUES ('p1', 'c1', 'A Pet', 'dog', :status, :status_date)
"""
APPOINTMENT = """
    INSERT INTO appointments
        (id, pet_id, scheduled_at, reason, status, cancelled_at, cancelled_by)
    VALUES
        ('a1', 'p1', '2026-03-13T10:00:00-05:00', 'Checkup', :status, :cancelled_at, :cancelled_by)
"""
INVOICE = """
    INSERT INTO invoices (id, client_id, issued, total_cents, paid_cents)
    VALUES ('i1', 'c1', '2026-01-01', :total, :paid)
"""
NOTE = """
    INSERT INTO staff_notes (id, client_id, visibility, body)
    VALUES ('n1', 'c1', :visibility, 'A note')
"""
MESSAGE = """
    INSERT INTO messages (id, client_id, direction, sent_at, body)
    VALUES ('m1', 'c1', :direction, '2026-03-01T10:00:00-05:00', 'Hello')
"""
CALL = """
    INSERT INTO calls
        (id, from_phone, answered_by_role, status, note, received_at, answered_at, ended_at)
    VALUES
        ('call-1', :phone, :role, :status, :note, '2026-03-12T09:00:00-05:00',
         :answered_at, :ended_at)
"""
CARD_VERSION = "INSERT INTO card_versions (name, structure) VALUES ('v1', '{}')"
CALL_CARD = """
    INSERT INTO call_cards
        (call_id, card_version_id, card, model_status, workflow_version, audience)
    VALUES
        ('call-1', 1, '{}', :model_status, 'w1', 'front_desk')
"""
CLINIC = """
    INSERT INTO clinic (id, name, timezone, today)
    VALUES (:id, 'A Clinic', 'America/Bogota', '2026-03-12')
"""

GOOD: dict[str, dict[str, Any]] = {
    CLIENT: {"phone": "+15550101"},
    PET: {"status": "active", "status_date": None},
    APPOINTMENT: {"status": "scheduled", "cancelled_at": None, "cancelled_by": None},
    INVOICE: {"total": 1000, "paid": 0},
    NOTE: {"visibility": "front_desk"},
    MESSAGE: {"direction": "inbound"},
    CALL: {
        "phone": "+15550101",
        "role": "front_desk",
        "status": "ringing",
        "note": None,
        "answered_at": None,
        "ended_at": None,
    },
    CARD_VERSION: {},
    CALL_CARD: {"model_status": "ready"},
}


async def insert(engine: AsyncEngine, *statements: str, **changed: Any) -> None:
    """Insert valid rows, in order. `changed` replaces values in the last statement."""
    async with engine.begin() as connection:
        for statement in statements:
            params = dict(GOOD[statement])
            if statement is statements[-1]:
                params.update(changed)
            await connection.execute(text(statement), _typed(params))


def _typed(params: dict[str, Any]) -> dict[str, Any]:
    """The driver wants a datetime, not a string, for a timestamp parameter."""
    return {
        key: datetime.fromisoformat(value)
        if key.endswith("_at") and isinstance(value, str)
        else value
        for key, value in params.items()
    }


async def test_the_migrations_create_every_table(engine: AsyncEngine) -> None:
    async with engine.connect() as connection:
        rows = await connection.execute(
            text("SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'")
        )
    assert {row[0] for row in rows} - {"alembic_version"} == EXPECTED_TABLES


def test_schema_sql_is_what_the_migrations_produce() -> None:
    generated = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head", "--sql"],
        check=True,
        capture_output=True,
        text=True,
        cwd=ROOT,
        env=os.environ,
    ).stdout
    assert "CREATE TABLE calls" in generated
    assert (ROOT / "schema.sql").read_text() == generated, "run `make schema`"


async def test_every_valid_row_is_accepted(engine: AsyncEngine) -> None:
    await insert(engine, *GOOD)
    async with engine.connect() as connection:
        count = await connection.scalar(text("SELECT count(*) FROM call_cards"))
    assert count == 1


@pytest.mark.parametrize(
    ("statements", "changed", "constraint"),
    [
        ((CLIENT,), {"phone": "555-0101"}, "ck_clients_phone_e164"),
        ((CLIENT, PET), {"status": "missing"}, "ck_pets_status"),
        ((CLIENT, PET), {"status": "deceased", "status_date": None}, "ck_pets_deceased_has_date"),
        ((CLIENT, PET, APPOINTMENT), {"status": "postponed"}, "ck_appointments_status"),
        ((CLIENT, PET, APPOINTMENT), {"status": "cancelled"}, "ck_appointments_cancellation"),
        (
            (CLIENT, PET, APPOINTMENT),
            {"cancelled_at": "2026-03-11T17:40:00-05:00"},
            "ck_appointments_cancellation",
        ),
        ((CLIENT, INVOICE), {"total": 1000, "paid": 1001}, "ck_invoices_paid_within_total"),
        ((CLIENT, INVOICE), {"total": 1000, "paid": -1}, "ck_invoices_paid_within_total"),
        ((CLIENT, NOTE), {"visibility": "everyone"}, "ck_staff_notes_visibility"),
        ((CLIENT, MESSAGE), {"direction": "sideways"}, "ck_messages_direction"),
        ((CALL,), {"phone": "not a number"}, "ck_calls_from_phone_e164"),
        ((CALL,), {"role": "janitor"}, "ck_calls_role"),
        ((CALL,), {"status": "paused"}, "ck_calls_status"),
        ((CALL,), {"status": "answered"}, "ck_calls_status_timestamps"),
        (
            (CALL,),
            {"status": "ringing", "answered_at": "2026-03-12T09:01:00-05:00"},
            "ck_calls_status_timestamps",
        ),
        ((CALL,), {"note": "x" * 501}, "ck_calls_note_length"),
        ((CALL, CARD_VERSION, CALL_CARD), {"model_status": "maybe"}, "ck_call_cards_model_status"),
    ],
)
async def test_a_bad_row_is_refused_by_its_constraint(
    engine: AsyncEngine, statements: tuple[str, ...], changed: dict[str, Any], constraint: str
) -> None:
    with pytest.raises(DBAPIError, match=constraint):
        await insert(engine, *statements, **changed)


async def test_the_clinic_table_holds_one_row(engine: AsyncEngine) -> None:
    async with engine.begin() as connection:
        await connection.execute(text(CLINIC), {"id": 1})
    with pytest.raises(DBAPIError, match="ck_clinic_single_row"):
        async with engine.begin() as connection:
            await connection.execute(text(CLINIC), {"id": 2})


async def test_a_stored_card_cannot_be_updated(engine: AsyncEngine) -> None:
    await insert(engine, CALL, CARD_VERSION, CALL_CARD)
    with pytest.raises(DBAPIError, match="a stored card is never changed"):
        async with engine.begin() as connection:
            await connection.execute(text("""UPDATE call_cards SET card = '{"changed": true}'"""))
    async with engine.connect() as connection:
        card = await connection.scalar(text("SELECT card::text FROM call_cards"))
    assert card == "{}"
