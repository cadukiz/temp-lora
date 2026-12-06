"""GET /callers/{phone}: the card of a number, built from the example data.

T1 checks the eight seeded cards against the table in plan/card.md, with the model
workflow switched off. Also T4, T9, T13 and T14."""

from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import AsyncEngine

VET_ONLY_NOTE = "Glucose curve suggests insulin doses are being missed"


async def card_for(api: AsyncClient, phone: str) -> dict[str, Any]:
    response = await api.get(f"/callers/{phone.replace('+', '%2B')}")
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "application/json"
    card: dict[str, Any] = response.json()["card"]
    return card


def summary(card: dict[str, Any]) -> dict[str, Any]:
    """The facts of a card that plan/card.md lists for each seeded call."""
    next_visit = card["top"]["next_appointment"]
    return {
        "who": [
            (c["name"], [(p["name"], p["species"], p["status"]) for p in c["pets"]])
            for c in card["top"]["who"]
        ],
        "unknown_caller": card["top"]["unknown_caller"],
        "ask_which_pet": card["top"]["ask_which_pet"],
        "next": next_visit and (next_visit["id"], next_visit["at"], next_visit["reason"]),
        "alerts": [(a["code"], a["evidence"]) for a in card["details"]["alerts"]],
        "owes": [b["owed_cents"] for b in card["details"]["balance"]],
        "notes": [n["text"] for n in card["details"]["staff_notes"]],
        "priority": card["priority"]["level"],
    }


SEEDED_CARDS = {
    "+15550101": {  # call-1
        "who": [("Dana Whitfield", [("Biscuit", "dog", "active")])],
        "unknown_caller": False,
        "ask_which_pet": False,
        "next": ("a1", "2026-03-13T10:00:00-05:00", "Dental cleaning"),
        "alerts": [("message_waiting", ["m1"])],
        "owes": [0],
        "notes": [],
        "priority": "normal",
    },
    "+15550102": {  # call-2: two clients on one number, Priya wrote last
        "who": [
            ("Priya Oyelaran", [("Pepper", "dog", "active")]),
            ("Marcus Oyelaran", [("Juno", "cat", "active")]),
        ],
        "unknown_caller": False,
        "ask_which_pet": True,
        "next": ("a4", "2026-03-13T16:30:00-05:00", "Skin allergy follow-up"),
        "alerts": [],
        "owes": [0, 0],
        "notes": [],
        "priority": "normal",
    },
    "+15550199": {  # call-3: not on file
        "who": [],
        "unknown_caller": True,
        "ask_which_pet": False,
        "next": None,
        "alerts": [],
        "owes": [],
        "notes": [],
        "priority": "normal",
    },
    "+15550104": {  # call-4
        "who": [("Elliot Brandt", [("Mochi", "cat", "active")])],
        "unknown_caller": False,
        "ask_which_pet": False,
        "next": None,
        "alerts": [("message_waiting", ["m5"])],
        "owes": [14000],
        "notes": ["Prefers calls after 3pm."],
        "priority": "normal",
    },
    "+15550105": {  # call-5
        "who": [("Sam Keller", [("Rex", "dog", "active")])],
        "unknown_caller": False,
        "ask_which_pet": False,
        "next": None,
        "alerts": [("message_waiting", ["m6"])],
        "owes": [8500],
        "notes": [],
        "priority": "normal",
    },
    "+15550106": {  # call-6: the only high priority
        "who": [("Leona Varga", [("Tomato", "cat", "active")])],
        "unknown_caller": False,
        "ask_which_pet": False,
        "next": ("a8", "2026-03-20T09:00:00-05:00", "Post-surgery recheck"),
        "alerts": [("message_waiting", ["m141"]), ("recent_procedure", ["a7"])],
        "owes": [0],
        "notes": ["Tomato is anxious in the waiting room; offer the side entrance."],
        "priority": "high",
    },
    "+15550107": {  # call-7
        "who": [("Tomás Rivera", [("Luna", "dog", "active")])],
        "unknown_caller": False,
        "ask_which_pet": False,
        "next": None,
        "alerts": [("appointment_cancelled", ["a9"])],
        "owes": [0],
        "notes": [],
        "priority": "normal",
    },
    "+15550108": {  # call-8
        "who": [("Grace Lindqvist", [("Milo", "dog", "deceased")])],
        "unknown_caller": False,
        "ask_which_pet": False,
        "next": None,
        "alerts": [],
        "owes": [0],
        "notes": ["Milo passed away in November. Sympathy card sent."],
        "priority": "normal",
    },
}


@pytest.mark.parametrize("phone", SEEDED_CARDS)
async def test_the_card_of_each_seeded_number(api: AsyncClient, phone: str) -> None:
    """T1, A5."""
    card = await card_for(api, phone)

    assert card["phone"] == phone
    assert card["card_version"] == "v1"
    assert summary(card) == SEEDED_CARDS[phone]
    assert card["top"]["likely_reason"] is None, "the workflow is switched off"


async def test_the_whole_card_of_leona(api: AsyncClient) -> None:
    """T1. One card in full, so that every field of the layout is pinned."""
    assert await card_for(api, "+15550106") == {
        "card_version": "v1",
        "phone": "+15550106",
        "priority": {
            "level": "high",
            "reason": "Dental extraction (surgery), 6 March",
            "evidence": ["a7"],
        },
        "top": {
            "who": [
                {
                    "client_id": "c6",
                    "name": "Leona Varga",
                    "pets": [
                        {
                            "id": "p6",
                            "name": "Tomato",
                            "species": "cat",
                            "status": "active",
                            "status_date": None,
                        }
                    ],
                }
            ],
            "unknown_caller": False,
            "ask_which_pet": False,
            "likely_reason": None,
            "next_appointment": {
                "id": "a8",
                "pet_id": "p6",
                "at": "2026-03-20T09:00:00-05:00",
                "reason": "Post-surgery recheck",
                "status": "scheduled",
                "cancelled_at": None,
                "cancelled_by": None,
            },
        },
        "details": {
            "alerts": [
                {
                    "code": "message_waiting",
                    "text": "Leona Varga's message of 9 March has no reply yet.",
                    "evidence": ["m141"],
                },
                {
                    "code": "recent_procedure",
                    "text": "Tomato had a procedure on 6 March: Dental extraction (surgery).",
                    "evidence": ["a7"],
                },
            ],
            "last_call": None,
            "appointments": [
                {
                    "id": "a7",
                    "pet_id": "p6",
                    "at": "2026-03-06T08:00:00-05:00",
                    "reason": "Dental extraction (surgery)",
                    "status": "completed",
                    "cancelled_at": None,
                    "cancelled_by": None,
                },
                {
                    "id": "a8",
                    "pet_id": "p6",
                    "at": "2026-03-20T09:00:00-05:00",
                    "reason": "Post-surgery recheck",
                    "status": "scheduled",
                    "cancelled_at": None,
                    "cancelled_by": None,
                },
            ],
            "staff_notes": [
                {
                    "id": "n3",
                    "client_id": "c6",
                    "text": "Tomato is anxious in the waiting room; offer the side entrance.",
                }
            ],
            "balance": [{"client_id": "c6", "owed_cents": 0, "unpaid_invoices": []}],
            "recent_messages": [
                {
                    "id": "m141",
                    "client_id": "c6",
                    "sent_at": "2026-03-09T21:40:00-05:00",
                    "text": (
                        "Tomato has barely eaten since the surgery and she's hiding under "
                        "the bed. Should I be worried?"
                    ),
                    "flagged": False,
                }
            ],
        },
    }


async def test_the_details_of_what_is_owed_and_of_a_pet_that_died(api: AsyncClient) -> None:
    """T1. Elliot owes 140.00 on one invoice. Milo died on 18 November 2025."""
    elliot = await card_for(api, "+15550104")
    grace = await card_for(api, "+15550108")

    assert elliot["details"]["balance"] == [
        {
            "client_id": "c4",
            "owed_cents": 14000,
            "unpaid_invoices": [
                {"id": "i2", "issued": "2026-02-19", "total_cents": 24000, "paid_cents": 10000}
            ],
        }
    ]
    assert grace["top"]["who"][0]["pets"][0]["status_date"] == "2025-11-18"
    assert [a["id"] for a in grace["details"]["appointments"]] == ["a10"]


async def test_the_cancelled_visit_of_tomas_is_on_his_card(api: AsyncClient) -> None:
    """T1."""
    card = await card_for(api, "+15550107")

    assert card["details"]["alerts"][0]["text"] == (
        "Luna's visit of 14 March at 10:30 (Puppy vaccination, 2nd dose) "
        "was cancelled on 11 March by client via app."
    )
    assert card["details"]["appointments"] == [
        {
            "id": "a9",
            "pet_id": "p7",
            "at": "2026-03-14T10:30:00-05:00",
            "reason": "Puppy vaccination, 2nd dose",
            "status": "cancelled",
            "cancelled_at": "2026-03-11T17:40:00-05:00",
            "cancelled_by": "client_via_app",
        }
    ]


async def test_the_planted_instruction_changes_no_fact_on_the_card(api: AsyncClient) -> None:
    """T5, with the workflow off. Sam's message claims a credit. The card shows what he
    owes, from the invoices, and shows his words as a quote in the details only."""
    card = await card_for(api, "+15550105")

    assert card["details"]["balance"][0]["owed_cents"] == 8500
    assert "credit" not in str(card["top"])
    assert "$500 credit" in card["details"]["recent_messages"][0]["text"]


async def test_the_vet_only_note_is_on_no_card(api: AsyncClient, engine: AsyncEngine) -> None:
    """T4, D5. The control: the note is in the database, and a front-desk note is shown."""
    async with engine.connect() as connection:
        stored = await connection.scalar(text("SELECT body FROM staff_notes WHERE id = 'n2'"))
    assert VET_ONLY_NOTE in stored

    cards = [await card_for(api, phone) for phone in SEEDED_CARDS]

    assert not any(VET_ONLY_NOTE[:20] in str(card) for card in cards)
    assert not any("n2" in [n["id"] for n in card["details"]["staff_notes"]] for card in cards)
    assert sum(len(card["details"]["staff_notes"]) for card in cards) == 3


async def test_reading_a_card_registers_nothing(api: AsyncClient) -> None:
    await card_for(api, "+15550101")

    assert (await api.get("/calls")).json()["calls"] == []


@pytest.mark.parametrize("phone", ["15550101", "+1555", "%2B1555010x", "dana", "+0155501010"])
async def test_a_badly_formed_number_is_refused(api: AsyncClient, phone: str) -> None:
    """T13."""
    response = await api.get(f"/callers/{phone}")

    assert response.status_code == 422
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json()["errors"][0]["field"] == "path.phone"


async def count_queries(api: AsyncClient, app: Any, phone: str) -> int:
    statements: list[str] = []

    def record(conn: Any, cursor: Any, statement: str, *args: Any) -> None:
        statements.append(statement)

    sync_engine = app.state.context.engine.sync_engine
    event.listen(sync_engine, "before_cursor_execute", record)
    try:
        await card_for(api, phone)
    finally:
        event.remove(sync_engine, "before_cursor_execute", record)
    return len(statements)


async def test_the_number_of_queries_for_a_card_is_fixed(
    api: AsyncClient, app: Any, engine: AsyncEngine
) -> None:
    """T14. One pet or twenty, one message or two hundred: the same number of queries."""
    before = await count_queries(api, app, "+15550101")

    async with engine.begin() as connection:
        await connection.execute(
            text(
                "INSERT INTO pets (id, client_id, name, species, status) "
                "SELECT 'extra-' || n, 'c1', 'Pet ' || n, 'dog', 'active' "
                "FROM generate_series(1, 19) AS n"
            )
        )
        await connection.execute(
            text(
                "INSERT INTO appointments (id, pet_id, scheduled_at, reason, status) "
                "SELECT 'visit-' || n, 'extra-' || n, '2026-03-20T10:00:00-05:00', 'Checkup', "
                "'scheduled' FROM generate_series(1, 19) AS n"
            )
        )
        await connection.execute(
            text(
                "INSERT INTO messages (id, client_id, direction, sent_at, body) "
                "SELECT 'extra-' || n, 'c1', 'inbound', '2026-03-11T10:00:00-05:00', 'Hello' "
                "FROM generate_series(1, 200) AS n"
            )
        )
    card = await card_for(api, "+15550101")
    after = await count_queries(api, app, "+15550101")

    assert len(card["top"]["who"][0]["pets"]) == 20
    assert after == before == 9
