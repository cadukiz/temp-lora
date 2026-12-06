"""The timeline: every dated record of one number, oldest first, as the model reads it.

The builder is a pure function: records and a time go in, a list of events comes
out. The last tests read the example data through the real query."""

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app import queries
from app.models import Appointment, Call, Client, Invoice, Message, Pet, StaffNote
from app.queries import CallerRecords
from app.rules import HISTORY
from app.workflow.timeline import MAX_EVENTS, MAX_TEXT_LENGTH, Event, EventType, build_timeline

BOGOTA = ZoneInfo("America/Bogota")
NOW = datetime(2026, 3, 12, 9, 0, tzinfo=BOGOTA)
PHONE = "+15557770001"


def at(day: str, time: str = "10:00") -> datetime:
    return datetime.fromisoformat(f"{day}T{time}").replace(tzinfo=BOGOTA)


def client(id: str = "c1", name: str = "Zed Quillfeather") -> Client:
    return Client(id=id, name=name, phone=PHONE, client_since=date(2024, 1, 1))


def pet(id: str = "p1", client_id: str = "c1", name: str = "Bo", **fields: object) -> Pet:
    values = {"species": "dog", "status": "active", "status_date": None, **fields}
    return Pet(id=id, client_id=client_id, name=name, **values)


def visit(id: str, when: datetime, status: str = "scheduled", **fields: object) -> Appointment:
    values = {"pet_id": "p1", "reason": "Checkup", "cancelled_at": None, "cancelled_by": None}
    return Appointment(id=id, scheduled_at=when, status=status, **{**values, **fields})


def message(id: str, when: datetime, direction: str = "inbound", **fields: object) -> Message:
    values = {"client_id": "c1", "body": "Hello", "automated": False, **fields}
    return Message(id=id, sent_at=when, direction=direction, **values)


def call(id: str, when: datetime, status: str = "ended", note: str | None = None) -> Call:
    return Call(
        id=id,
        from_phone=PHONE,
        answered_by_role="front_desk",
        status=status,
        note=note,
        received_at=when,
    )


def timeline(
    clients: list[Client] | None = None,
    pets: list[Pet] | None = None,
    appointments: list[Appointment] | None = None,
    messages: list[Message] | None = None,
    calls: list[Call] | None = None,
    unpaid_invoices: list[Invoice] | None = None,
    notes: list[StaffNote] | None = None,
) -> tuple[Event, ...]:
    records = CallerRecords(
        phone=PHONE,
        clients=[client()] if clients is None else clients,
        pets=[pet()] if pets is None else pets,
        appointments=appointments or [],
        unpaid_invoices=unpaid_invoices or [],
        notes=notes or [],
        messages=messages or [],
        last_note=None,
        calls=calls or [],
    )
    return build_timeline(records, NOW)


def kinds(events: tuple[Event, ...]) -> list[tuple[str, str]]:
    return [(str(event.type), event.id) for event in events]


# --- What becomes an event -------------------------------------------------------------------


def test_visits_are_events_with_the_pet_and_the_reason_oldest_first() -> None:
    events = timeline(
        appointments=[
            visit("a8", at("2026-03-20", "09:00"), reason="Post-surgery recheck"),
            visit("a7", at("2026-03-06", "08:00"), "completed", reason="Dental extraction"),
        ]
    )

    assert events == (
        Event(
            EventType.VISIT_COMPLETED,
            "a7",
            at("2026-03-06", "08:00"),
            pet="Bo",
            reason="Dental extraction",
        ),
        Event(
            EventType.VISIT_SCHEDULED,
            "a8",
            at("2026-03-20", "09:00"),
            pet="Bo",
            reason="Post-surgery recheck",
        ),
    )


def test_a_cancelled_visit_sits_at_the_time_it_was_cancelled() -> None:
    """The cancellation is what happened. The date of the visit is a detail of it."""
    events = timeline(
        appointments=[
            visit(
                "a9",
                at("2026-03-14", "10:30"),
                "cancelled",
                reason="Puppy vaccination, 2nd dose",
                cancelled_at=at("2026-03-11", "17:40"),
                cancelled_by="client_via_app",
            )
        ],
        messages=[message("m8", at("2026-03-12", "08:00")), message("m7", at("2026-03-09"))],
    )

    assert kinds(events) == [
        ("client_message", "m7"),
        ("visit_cancelled", "a9"),
        ("client_message", "m8"),
    ]
    assert events[1] == Event(
        EventType.VISIT_CANCELLED,
        "a9",
        at("2026-03-11", "17:40"),
        pet="Bo",
        reason="Puppy vaccination, 2nd dose",
        visit_at=at("2026-03-14", "10:30"),
        cancelled_by="client_via_app",
    )


def test_messages_of_both_sides_are_events() -> None:
    """A clinic message says whether a person wrote it. Without that the model
    cannot tell an answer from a reminder."""
    events = timeline(
        messages=[
            message("m1", at("2026-03-09", "21:40"), body="Should I be worried?"),
            message(
                "m2",
                at("2026-03-10", "08:00"),
                "outbound",
                body="Reminder: recheck on 20 March.",
                automated=True,
            ),
            message(
                "m3",
                at("2026-03-10", "09:15"),
                "outbound",
                body="Bring her in if she does not eat.",
            ),
        ]
    )

    assert events == (
        Event(
            EventType.CLIENT_MESSAGE, "m1", at("2026-03-09", "21:40"), text="Should I be worried?"
        ),
        Event(
            EventType.CLINIC_MESSAGE,
            "m2",
            at("2026-03-10", "08:00"),
            text="Reminder: recheck on 20 March.",
            automatic=True,
        ),
        Event(
            EventType.CLINIC_MESSAGE,
            "m3",
            at("2026-03-10", "09:15"),
            text="Bring her in if she does not eat.",
            automatic=False,
        ),
    )


def test_a_long_text_is_cut() -> None:
    events = timeline(
        messages=[
            message("m1", at("2026-03-09"), body="x" * 5000),
            message("m2", at("2026-03-10"), "outbound", body="y" * 5000),
        ],
        calls=[call("call-0", at("2026-03-11"), note="z" * 5000)],
    )

    assert MAX_TEXT_LENGTH == 500
    assert [len(event.text or "") for event in events] == [500, 500, 500]


def test_an_automatic_message_about_an_invoice_or_a_payment_is_left_out() -> None:
    """D39. The control is in the same list: the other messages are all there."""
    events = timeline(
        messages=[
            message(
                "m130",
                at("2026-01-01"),
                "outbound",
                body="Your invoice is ready to view in the app.",
                automated=True,
            ),
            message(
                "m133",
                at("2026-02-03"),
                "outbound",
                body="Reminder: flea and tick treatment is due this month.",
                automated=True,
            ),
            message(
                "m142",
                at("2026-03-10"),
                "outbound",
                body="Reminder: your invoice from 6 March is paid in full. Thank you!",
                automated=True,
            ),
            message(
                "x3",
                at("2026-03-10", "12:00"),
                "outbound",
                body="Reminder: your bill of 85 is overdue.",
                automated=True,
            ),
            message(
                "x4",
                at("2026-03-10", "13:00"),
                "outbound",
                body="Reminder: Bill is due for his yearly vaccination. Reply or call to book.",
                automated=True,
            ),
            message(
                "x1", at("2026-03-11", "09:00"), body="How much do I still owe for the last visit?"
            ),
            message(
                "x2",
                at("2026-03-11", "09:30"),
                "outbound",
                body="I corrected your invoice this morning.",
            ),
        ]
    )

    assert kinds(events) == [
        ("clinic_message", "m133"),
        ("clinic_message", "x4"),
        ("client_message", "x1"),
        ("clinic_message", "x2"),
    ]


def test_a_call_is_an_event_only_with_a_note_or_when_it_was_missed() -> None:
    """A change of status alone is not an event."""
    events = timeline(
        calls=[
            call("call-1", at("2026-03-02"), "ended"),
            call("call-2", at("2026-03-03"), "ended", note="Wants a morning slot."),
            call("call-3", at("2026-03-04"), "missed"),
            call("call-4", at("2026-03-05"), "missed", note="Called back, no answer."),
            call("call-5", at("2026-03-06"), "answered"),
            call("call-6", at("2026-03-12", "08:59"), "ringing"),
        ]
    )

    assert events == (
        Event(EventType.CALL_NOTE, "call-2", at("2026-03-03"), text="Wants a morning slot."),
        Event(EventType.CALL_MISSED, "call-3", at("2026-03-04")),
        Event(EventType.CALL_NOTE, "call-4", at("2026-03-05"), text="Called back, no answer."),
    )


def test_a_pet_that_died_is_an_event_on_the_day_it_died() -> None:
    events = timeline(
        pets=[
            pet("p1", name="Bo"),
            pet("p2", name="Milo", status="deceased", status_date=date(2026, 2, 1)),
        ]
    )

    assert events == (Event(EventType.PET_DIED, "p2", at("2026-02-01", "00:00"), pet="Milo"),)


# --- How far it goes, and how much it holds --------------------------------------------------


def test_the_timeline_goes_back_ninety_days_and_holds_all_that_is_ahead() -> None:
    edge = NOW - timedelta(days=90)

    events = timeline(
        pets=[
            pet("p1", name="Bo"),
            pet("p2", name="Milo", status="deceased", status_date=date(2025, 11, 18)),
        ],
        appointments=[
            visit("old-visit", at("2025-12-01"), "completed"),
            visit("far-visit", at("2026-11-30")),
            visit(
                "old-cancelled",
                at("2025-12-05"),
                "cancelled",
                cancelled_at=at("2025-12-02"),
            ),
        ],
        messages=[
            message("too-old", edge - timedelta(minutes=1)),
            message("just-in", edge),
        ],
        calls=[call("old-call", at("2025-12-01"), note="Long ago.")],
    )

    assert HISTORY.days == 90
    assert kinds(events) == [("client_message", "just-in"), ("visit_scheduled", "far-visit")]


def test_at_most_forty_events_and_the_oldest_are_dropped() -> None:
    many = [message(f"m{n:02d}", at("2026-02-01") + timedelta(hours=n)) for n in range(1, 46)]

    events = timeline(messages=many)

    assert MAX_EVENTS == 40
    assert [event.id for event in events] == [f"m{n:02d}" for n in range(6, 46)]


def test_a_shared_number_holds_the_events_of_every_client() -> None:
    events = timeline(
        clients=[client("c1", "Marcus Oyelaran"), client("c2", "Priya Oyelaran")],
        pets=[pet("p1", "c1", "Juno"), pet("p2", "c2", "Pepper")],
        appointments=[visit("a4", at("2026-03-13", "16:30"), pet_id="p2", reason="Follow-up")],
        messages=[
            message("m2", at("2026-03-09"), "outbound", client_id="c1", automated=True),
            message("m3", at("2026-03-10"), client_id="c2"),
        ],
    )

    assert kinds(events) == [
        ("clinic_message", "m2"),
        ("client_message", "m3"),
        ("visit_scheduled", "a4"),
    ]
    assert events[2].pet == "Pepper"


# --- What it never holds ---------------------------------------------------------------------


def test_the_timeline_holds_no_name_no_number_no_money_and_no_staff_note() -> None:
    """The control is the last line: what should be there is there."""
    events = timeline(
        appointments=[visit("a1", at("2026-03-06"), "completed", reason="Dental extraction")],
        messages=[message("m1", at("2026-03-09"), body="She is hiding under the bed.")],
        unpaid_invoices=[
            Invoice(
                id="i9", client_id="c1", issued=date(2026, 3, 6), total_cents=61234, paid_cents=77
            )
        ],
        notes=[
            StaffNote(id="n3", client_id="c1", visibility="front_desk", body="Offer the side door.")
        ],
    )

    everything = repr(events)

    for kept_out in ("Zed", "Quillfeather", "+1555", "7770001", "61234", "i9", "side door", "n3"):
        assert kept_out not in everything, kept_out
    assert "Bo" in everything and "Dental extraction" in everything and "hiding" in everything


# --- The same input, the same timeline -------------------------------------------------------


def test_the_same_records_give_the_same_timeline_whatever_their_order() -> None:
    """The stored result is found by a hash of what is sent, so row order must not matter.
    Two events at the same minute are ordered by their id."""
    first = message("m1", at("2026-03-08"))
    twin = message("m2", at("2026-03-08"))
    visits = [visit("a2", at("2026-03-20")), visit("a1", at("2026-03-20"))]

    one = timeline(messages=[first, twin], appointments=visits)
    other = timeline(messages=[twin, first], appointments=list(reversed(visits)))

    assert one == other
    assert [event.id for event in one] == ["m1", "m2", "a1", "a2"]


def test_every_time_is_given_in_the_zone_of_the_clinic() -> None:
    """The database returns UTC. A date read in UTC can be the wrong day at the clinic."""
    late_evening = datetime(2026, 3, 10, 2, 40, tzinfo=ZoneInfo("UTC"))  # 9 March, 21:40 in Bogotá

    (event,) = timeline(messages=[message("m141", late_evening)])

    assert event.at.isoformat() == "2026-03-09T21:40:00-05:00"


# --- The example data, read through the real query -------------------------------------------

EIGHT_NUMBERS = {
    "+15550101": [("client_message", "m1"), ("visit_scheduled", "a1")],
    "+15550102": [
        ("clinic_message", "m2"),
        ("client_message", "m3"),
        ("clinic_message", "m4"),
        ("visit_scheduled", "a4"),
    ],
    "+15550199": [],
    "+15550104": [("visit_completed", "a5"), ("client_message", "m5")],
    "+15550105": [("visit_completed", "a6"), ("client_message", "m6")],
    "+15550106": [
        ("client_message", "m129"),
        ("client_message", "m131"),
        ("clinic_message", "m132"),
        ("clinic_message", "m133"),
        ("visit_completed", "a7"),
        ("clinic_message", "m140"),
        ("client_message", "m141"),
        ("clinic_message", "m143"),
        ("clinic_message", "m144"),
        ("visit_scheduled", "a8"),
    ],
    "+15550107": [
        ("client_message", "m7"),
        ("clinic_message", "m8"),
        ("visit_cancelled", "a9"),
    ],
    "+15550108": [],
}


@pytest.mark.parametrize("phone", EIGHT_NUMBERS)
async def test_the_timeline_of_each_of_the_eight_numbers(
    seeded: None, engine: AsyncEngine, phone: str
) -> None:
    """Read from data/clinic.json with 12 March 2026 as now.

    Leona's two automatic messages about an invoice, m130 and m142, are not
    there. Grace has nothing in the ninety days: Milo died on 18 November."""
    async with AsyncSession(engine) as session:
        records = await queries.load_caller_records(session, phone, since=NOW - HISTORY)

    assert kinds(build_timeline(records, NOW)) == EIGHT_NUMBERS[phone]


async def test_the_records_hold_the_earlier_calls_with_a_note_and_the_missed_ones(
    api: AsyncClient, engine: AsyncEngine
) -> None:
    """The call that is ringing has no note yet, so it is never in its own timeline."""
    dana, elliot = "+15550101", "+15550104"
    for call_id, phone in (
        ("c-1", dana),
        ("c-2", dana),
        ("c-3", dana),
        ("c-4", dana),
        ("c-5", elliot),
    ):
        response = await api.post(
            "/calls", json={"call_id": call_id, "from": phone, "answered_by_role": "front_desk"}
        )
        assert response.status_code == 201, response.text
    await api.patch("/calls/c-1", json={"status": "answered"})
    await api.patch("/calls/c-1", json={"status": "ended", "note": "Wants a morning slot."})
    await api.patch("/calls/c-2", json={"status": "missed"})
    await api.patch("/calls/c-3", json={"status": "answered"})
    await api.patch("/calls/c-5", json={"note": "A note on another number."})

    after_the_calls = NOW + timedelta(hours=1)
    async with AsyncSession(engine) as session:
        records = await queries.load_caller_records(session, dana, since=after_the_calls - HISTORY)
        later = await queries.load_caller_records(
            session, dana, since=after_the_calls + timedelta(days=1)
        )

    assert [(one.id, one.status, one.note) for one in records.calls] == [
        ("c-1", "ended", "Wants a morning slot."),
        ("c-2", "missed", None),
    ]
    assert [one.id for one in records.messages] == ["m1"]
    assert (later.calls, later.messages) == ([], []), "both are cut by date in the query"
    events = kinds(build_timeline(records, after_the_calls))
    assert [event for event in events if event[0].startswith("call_")] == [
        ("call_note", "c-1"),
        ("call_missed", "c-2"),
    ]
