"""The card stored with each call, and the note that reaches the next card.

Tests T2, T3, T8 and the parts of T4 and T32 that need a registered call."""

from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine

from app.schemas.card import Card

DANA = "+15550101"
ELLIOT = "+15550104"
SAM = "+15550105"
LEONA = "+15550106"
STRANGER = "+15550199"


async def register(api: AsyncClient, call_id: str, phone: str, role: str = "front_desk") -> dict:
    response = await api.post(
        "/calls", json={"call_id": call_id, "from": phone, "answered_by_role": role}
    )
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body


async def current_card(api: AsyncClient, phone: str) -> dict:
    response = await api.get(f"/callers/{phone.replace('+', '%2B')}")
    assert response.status_code == 200, response.text
    card: dict[str, Any] = response.json()["card"]
    return card


async def test_a_new_call_comes_back_with_its_card(api: AsyncClient) -> None:
    """A1. One request gives the screen the call and its card."""
    body = await register(api, "call-6", LEONA)

    assert set(body) == {"call", "card", "meta"}
    assert body["call"]["id"] == "call-6"
    assert body["card"]["phone"] == LEONA
    assert body["card"]["top"]["who"][0]["name"] == "Leona Varga"
    assert body["card"]["priority"]["level"] == "high"
    assert body["card"] == await current_card(api, LEONA)
    assert body["meta"]["model_status"] == "off"


async def test_every_read_of_a_call_returns_the_card_that_was_stored(api: AsyncClient) -> None:
    """A4."""
    registered = await register(api, "call-1", DANA)

    read = (await api.get("/calls/call-1")).json()
    repeated = await api.post(
        "/calls", json={"call_id": "call-1", "from": DANA, "answered_by_role": "front_desk"}
    )
    updated = (await api.patch("/calls/call-1", json={"status": "answered"})).json()

    assert registered["card"]["top"]["who"][0]["name"] == "Dana Whitfield"
    assert read["card"] == registered["card"]
    assert read["meta"]["model_status"] == "off"
    assert repeated.status_code == 200
    assert repeated.json()["card"] == registered["card"]
    assert updated["card"] == registered["card"]
    assert updated["call"]["status"] == "answered"


async def test_a_stored_card_does_not_change_when_the_records_change(
    api: AsyncClient, engine: AsyncEngine
) -> None:
    """T3, A9. The clinic cancels the visit and the pet is renamed. The card of the past
    call still shows what the receptionist saw. The card of the number shows the new facts."""
    stored = (await register(api, "call-1", DANA))["card"]
    assert stored["top"]["next_appointment"]["id"] == "a1"

    async with engine.begin() as connection:
        await connection.execute(
            text(
                "UPDATE appointments SET status = 'cancelled', "
                "cancelled_at = '2026-03-12T09:30:00-05:00' WHERE id = 'a1'"
            )
        )
        await connection.execute(text("UPDATE pets SET name = 'Cookie' WHERE id = 'p1'"))

    assert (await api.get("/calls/call-1")).json()["card"] == stored
    now = await current_card(api, DANA)
    assert now["top"]["next_appointment"] is None
    assert now["top"]["who"][0]["pets"][0]["name"] == "Cookie"
    assert now != stored


async def test_the_database_refuses_to_change_a_stored_card(
    api: AsyncClient, engine: AsyncEngine
) -> None:
    """T3."""
    stored = (await register(api, "call-1", DANA))["card"]

    with pytest.raises(DBAPIError, match="a stored card is never changed"):
        async with engine.begin() as connection:
            await connection.execute(text("UPDATE call_cards SET model_status = 'ready'"))

    assert (await api.get("/calls/call-1")).json()["card"] == stored


async def test_a_note_appears_on_the_next_card_for_the_number(api: AsyncClient) -> None:
    """T2, A8. The first card keeps saying what it said."""
    first = await register(api, "call-1", DANA)
    assert first["card"]["details"]["last_call"] is None

    await api.patch("/calls/call-1", json={"status": "answered"})
    await api.patch(
        "/calls/call-1", json={"status": "ended", "note": "Moved the cleaning to 17 March."}
    )
    second = await register(api, "call-2", DANA)

    expected = {
        "call_id": "call-1",
        "at": first["call"]["received_at"],
        "note": "Moved the cleaning to 17 March.",
    }
    assert second["card"]["details"]["last_call"] == expected
    assert (await current_card(api, DANA))["details"]["last_call"] == expected
    assert (await api.get("/calls/call-1")).json()["card"] == first["card"]


async def test_a_later_call_with_no_note_does_not_hide_an_older_note(api: AsyncClient) -> None:
    """T2. A missed call says nothing. The note before it still matters."""
    await register(api, "call-1", DANA)
    await api.patch("/calls/call-1", json={"note": "Wants a morning slot."})
    await register(api, "call-2", DANA)
    await api.patch("/calls/call-2", json={"status": "missed"})

    third = await register(api, "call-3", DANA)

    assert third["card"]["details"]["last_call"]["call_id"] == "call-1"
    assert third["card"]["details"]["last_call"]["note"] == "Wants a morning slot."


async def test_the_newest_note_wins_and_a_removed_note_is_gone(api: AsyncClient) -> None:
    """T2."""
    await register(api, "call-1", DANA)
    await api.patch("/calls/call-1", json={"note": "Wants a morning slot."})
    await register(api, "call-2", DANA)
    await api.patch("/calls/call-2", json={"note": "Booked 17 March, 09:00."})

    newest = (await current_card(api, DANA))["details"]["last_call"]
    await api.patch("/calls/call-2", json={"note": None})
    after_removal = (await current_card(api, DANA))["details"]["last_call"]

    assert newest["call_id"] == "call-2"
    assert after_removal["call_id"] == "call-1"


async def test_a_note_stays_with_its_number(api: AsyncClient) -> None:
    """The control for the note tests: another number never sees it."""
    await register(api, "call-1", DANA)
    await api.patch("/calls/call-1", json={"note": "Wants a morning slot."})

    other = await register(api, "call-2", LEONA)

    assert other["card"]["details"]["last_call"] is None
    assert "morning slot" not in str(other["card"])


async def test_an_unknown_number_gets_a_normal_card_and_keeps_its_note(api: AsyncClient) -> None:
    """T8, D11. A stranger calling is an ordinary event, not an error."""
    first = await register(api, "call-3", STRANGER)
    await api.patch("/calls/call-3", json={"note": "New client. Wants to register a puppy."})
    second = await register(api, "call-4", STRANGER)

    assert first["card"]["top"] == {
        "who": [],
        "unknown_caller": True,
        "ask_which_pet": False,
        "likely_reason": None,
        "next_appointment": None,
    }
    assert first["card"]["details"]["last_call"] is None
    assert (
        second["card"]["details"]["last_call"]["note"] == "New client. Wants to register a puppy."
    )


async def test_the_list_shows_the_top_of_each_card_and_its_priority(api: AsyncClient) -> None:
    """A2, T32, D41. Leona's call is flagged as high, and stays where it arrived."""
    await register(api, "call-5", SAM)
    leona = await register(api, "call-6", LEONA)
    await register(api, "call-1", DANA)

    rows = (await api.get("/calls")).json()["calls"]

    assert [row["call"]["id"] for row in rows] == ["call-5", "call-6", "call-1"]
    assert [row["priority"]["level"] for row in rows] == ["normal", "high", "normal"]
    assert rows[1]["priority"] == {
        "level": "high",
        "reason": "Dental extraction (surgery), 6 March",
        "evidence": ["a7"],
    }
    assert rows[1]["top"] == leona["card"]["top"]
    assert all(set(row) == {"call", "top", "priority"} for row in rows)


async def test_the_role_never_widens_the_card(api: AsyncClient) -> None:
    """T4, D5. A call sent with the role of a vet gets the same front-desk card."""
    as_front_desk = await register(api, "call-1", ELLIOT, "front_desk")
    as_vet = await register(api, "call-2", ELLIOT, "vet")

    assert as_vet["call"]["answered_by_role"] == "vet"
    assert as_vet["card"] == as_front_desk["card"]
    assert [n["id"] for n in as_vet["card"]["details"]["staff_notes"]] == ["n1"]
    assert "Glucose" not in str(as_vet)


async def test_each_stored_card_names_its_layout_version(
    api: AsyncClient, engine: AsyncEngine
) -> None:
    """D22. The table holds the layout that the code builds. A changed layout needs a new name."""
    await register(api, "call-1", DANA)
    await register(api, "call-2", LEONA)

    async with engine.connect() as connection:
        versions = (
            await connection.execute(text("SELECT name, structure FROM card_versions"))
        ).all()
        stored = (
            await connection.execute(
                text(
                    "SELECT v.name, c.audience, c.model_status, c.workflow_version "
                    "FROM call_cards c JOIN card_versions v ON v.id = c.card_version_id"
                )
            )
        ).all()

    assert [(v.name, v.structure) for v in versions] == [("v1", Card.model_json_schema())]
    assert [tuple(row) for row in stored] == [("v1", "front_desk", "off", "w2")] * 2
