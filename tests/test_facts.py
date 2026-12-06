"""The facts: what code works out from the records, so the model does no date arithmetic.

Each fact is a small rule. The first tests take the rules one at a time, on
records built by hand. The last ones read the example data through the real query."""

from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app import queries
from app.config import Settings
from app.models import Appointment, Client, Message, Pet
from app.queries import CallerRecords
from app.rules import HISTORY, RECENT
from app.workflow.facts import Fact, FactCode, build_facts
from app.workflow.timeline import MAX_EVENTS, build_timeline

BOGOTA = ZoneInfo("America/Bogota")
NOW = datetime(2026, 3, 12, 9, 0, tzinfo=BOGOTA)
PHONE = "+15557770001"
BOOKING_PHRASES = ("to book",)
REMINDER = "Reminder: Bo is due for his yearly vaccination. Reply or call to book."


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


def reminder(id: str, when: datetime, **fields: object) -> Message:
    return message(id, when, "outbound", **{"body": REMINDER, "automated": True, **fields})


def facts(
    clients: list[Client] | None = None,
    pets: list[Pet] | None = None,
    appointments: list[Appointment] | None = None,
    messages: list[Message] | None = None,
    booking_phrases: tuple[str, ...] = BOOKING_PHRASES,
    procedure_words: tuple[str, ...] = ("surgery",),
) -> tuple[Fact, ...]:
    records = CallerRecords(
        phone=PHONE,
        clients=[client()] if clients is None else clients,
        pets=[pet()] if pets is None else pets,
        appointments=appointments or [],
        unpaid_invoices=[],
        notes=[],
        messages=messages or [],
        last_note=None,
    )
    return build_facts(
        records,
        build_timeline(records, NOW),
        NOW,
        procedure_words=procedure_words,
        booking_phrases=booking_phrases,
    )


def found(given: tuple[Fact, ...]) -> list[tuple[str, tuple[str, ...]]]:
    return [(str(fact.code), fact.evidence) for fact in given]


# --- A client message waits for an answer ---------------------------------------------------


def test_a_message_with_no_reply_from_a_person_is_waiting() -> None:
    """The rule of the card's alert. A reminder sent after the message is not a reply."""
    given = facts(
        messages=[
            message("m141", at("2026-03-09", "21:40"), body="Should I be worried?"),
            message("m143", at("2026-03-11", "08:00"), "outbound", automated=True),
        ]
    )

    assert given == (
        Fact(
            FactCode.MESSAGE_WAITING,
            "Client message m141, of 9 March, has no reply from a person.",
            ("m141",),
        ),
    )


def test_a_message_older_than_thirty_days_is_not_waiting() -> None:
    """The rule of the card, with its thirty days (D13). The timeline still holds the message."""
    edge = NOW - RECENT

    assert facts(messages=[message("old", edge - timedelta(minutes=1))]) == ()
    assert found(facts(messages=[message("old", edge)])) == [("message_waiting", ("old",))]


def test_a_message_answered_by_a_person_is_not_waiting() -> None:
    given = facts(
        messages=[
            message("m3", at("2026-03-10", "12:10")),
            message("m4", at("2026-03-10", "12:45"), "outbound"),
        ]
    )

    assert given == ()


# --- A visit was cancelled after the client's last message ----------------------------------


def cancelled(id: str = "a9", **fields: object) -> Appointment:
    values = {
        "reason": "Puppy vaccination, 2nd dose",
        "cancelled_at": at("2026-03-11", "17:40"),
        "cancelled_by": "client_via_app",
        **fields,
    }
    return visit(id, at("2026-03-14", "10:30"), "cancelled", **values)


def test_a_visit_cancelled_after_the_clients_last_message_is_a_fact() -> None:
    """Tomás: he confirmed on 9 March, and the visit was cancelled on 11 March."""
    given = facts(
        appointments=[cancelled()],
        messages=[
            message("m7", at("2026-03-09", "19:20"), body="See you Saturday!"),
            message("m8", at("2026-03-09", "19:31"), "outbound", body="See you both then!"),
        ],
    )

    assert given == (
        Fact(
            FactCode.CANCELLED_AFTER_LAST_MESSAGE,
            "Visit a9 was cancelled on 11 March, after the client's last message (m7, of 9 March).",
            ("a9", "m7"),
        ),
    )


def test_a_cancellation_the_client_wrote_after_is_not_that_fact() -> None:
    given = facts(
        appointments=[cancelled()],
        messages=[
            message("m1", at("2026-03-12", "08:00"), body="Sorry, I had to cancel."),
            message("m2", at("2026-03-12", "08:30"), "outbound", body="No problem."),
        ],
    )

    assert given == ()


def test_a_cancellation_with_no_message_from_the_client_is_not_that_fact() -> None:
    """There is no last message to compare with. The cancellation is still in the timeline."""
    assert facts(appointments=[cancelled()]) == ()


def test_on_a_shared_number_only_the_owner_of_the_pet_counts() -> None:
    """The other client wrote later. It says nothing about this visit."""
    given = facts(
        clients=[client("c1"), client("c2", "Yan Quillfeather")],
        pets=[pet("p1", "c1", "Bo"), pet("p2", "c2", "Kiwi")],
        appointments=[cancelled(pet_id="p1")],
        messages=[
            message("m7", at("2026-03-09", "19:20"), client_id="c1"),
            message("m8", at("2026-03-09", "19:31"), "outbound", client_id="c1"),
            message("m9", at("2026-03-12", "08:00"), client_id="c2"),
            message("m10", at("2026-03-12", "08:10"), "outbound", client_id="c2"),
        ],
    )

    assert found(given) == [("cancelled_after_last_message", ("a9", "m7"))]


# --- A clinic reminder got no answer --------------------------------------------------------


def test_a_reminder_that_asks_to_book_and_got_no_answer_is_a_fact() -> None:
    """Marcus: Juno's vaccination, 9 March."""
    given = facts(messages=[reminder("m2", at("2026-03-09", "09:00"))])

    assert given == (
        Fact(
            FactCode.REMINDER_UNANSWERED,
            "Clinic reminder m2, of 9 March, asks to book. "
            "The client wrote nothing after it, and no visit is booked after it.",
            ("m2",),
        ),
    )


@pytest.mark.parametrize(
    ("what", "changed"),
    [
        ("a person wrote it", {"messages": [reminder("m2", at("2026-03-09"), automated=False)]}),
        (
            "it does not ask to book",
            {
                "messages": [
                    reminder(
                        "m2", at("2026-03-09"), body="Reminder: the recheck is booked for 20 March."
                    )
                ]
            },
        ),
        (
            "a visit is booked after it",
            {
                "messages": [reminder("m2", at("2026-03-09"))],
                "appointments": [visit("a1", at("2026-03-20"))],
            },
        ),
        (
            "the pet came in after it",
            {
                "messages": [reminder("m2", at("2026-03-01"))],
                "appointments": [visit("a1", at("2026-03-05"), "completed")],
            },
        ),
    ],
)
def test_a_reminder_is_not_that_fact_when(what: str, changed: dict[str, list]) -> None:
    assert "reminder_unanswered" not in [str(fact.code) for fact in facts(**changed)], what


def test_a_reminder_the_client_answered_is_not_that_fact() -> None:
    given = facts(
        messages=[
            reminder("m2", at("2026-03-09", "09:00")),
            message("m3", at("2026-03-09", "11:00"), body="Can we come next week?"),
            message(
                "m4", at("2026-03-09", "11:30"), "outbound", body="Yes, call us to choose a day."
            ),
        ]
    )

    assert given == ()


def test_a_message_the_client_wrote_before_the_reminder_does_not_answer_it() -> None:
    given = facts(
        messages=[
            message("m0", at("2026-03-05", "10:00"), body="Is the clinic open on Sunday?"),
            message("m1", at("2026-03-05", "10:30"), "outbound", body="Yes, until noon."),
            reminder("m2", at("2026-03-09", "09:00")),
        ]
    )

    assert found(given) == [("reminder_unanswered", ("m2",))]


def test_a_visit_before_the_reminder_or_a_cancelled_one_does_not_answer_it() -> None:
    given = facts(
        messages=[reminder("m2", at("2026-03-09", "09:00"))],
        appointments=[
            visit("a1", at("2026-03-05"), "completed"),
            visit(
                "a2",
                at("2026-03-18"),
                "cancelled",
                cancelled_at=at("2026-03-08"),
            ),
        ],
    )

    assert found(given) == [("reminder_unanswered", ("m2",))]


def test_on_a_shared_number_another_clients_message_does_not_answer_a_reminder() -> None:
    """The shared number of the data: the reminder is Marcus's, and only Priya wrote."""
    given = facts(
        clients=[client("c2", "Marcus Oyelaran"), client("c3", "Priya Oyelaran")],
        pets=[pet("p2", "c2", "Juno"), pet("p3", "c3", "Pepper")],
        appointments=[visit("a4", at("2026-03-20"), pet_id="p3")],
        messages=[
            reminder("m2", at("2026-03-09", "09:00"), client_id="c2"),
            message("m3", at("2026-03-10", "12:10"), client_id="c3"),
            message("m4", at("2026-03-10", "12:45"), "outbound", client_id="c3"),
        ],
    )

    assert found(given) == [("reminder_unanswered", ("m2",))]


def test_the_phrases_that_ask_to_book_are_configuration() -> None:
    """A heuristic: the data has no field that says what a reminder asks for."""
    nudge = reminder("m2", at("2026-03-09"), body="Reminder: time to schedule Bo's checkup.")

    assert facts(messages=[nudge]) == ()
    assert found(facts(messages=[nudge], booking_phrases=("to book", "time to schedule"))) == [
        ("reminder_unanswered", ("m2",))
    ]
    assert found(facts(messages=[reminder("m2", at("2026-03-09"), body=REMINDER.upper())])) == [
        ("reminder_unanswered", ("m2",))
    ], "letter case does not matter"


def test_the_configured_phrases_tell_a_reminder_to_book_from_a_booked_visit() -> None:
    """Both texts are in the example data. Only the first asks the client to book."""
    phrases = Settings().booking_phrases
    confirms = "Reminder: Tomato's post-surgery recheck is booked for 20 March at 9:00."
    asks = [reminder("m2", at("2026-03-09"))]
    tells = [reminder("m2", at("2026-03-09"), body=confirms)]

    assert found(facts(messages=asks, booking_phrases=phrases)) == [
        ("reminder_unanswered", ("m2",))
    ]
    assert facts(messages=tells, booking_phrases=phrases) == ()


# --- A recent procedure ---------------------------------------------------------------------


def test_a_recent_procedure_is_a_fact() -> None:
    """The rule of the card's alert: a completed visit of the last fourteen days."""
    surgery = visit(
        "a7", at("2026-03-06", "08:00"), "completed", reason="Dental extraction (surgery)"
    )
    long_ago = visit("a6", at("2026-02-25"), "completed", reason="Knee surgery")
    booked = visit("a8", at("2026-03-20"), reason="Post-surgery recheck")

    given = facts(appointments=[surgery, long_ago, booked])

    assert given == (
        Fact(
            FactCode.RECENT_PROCEDURE,
            "Visit a7, of 6 March, was a procedure.",
            ("a7",),
        ),
    )
    assert facts(appointments=[surgery], procedure_words=("amputation",)) == ()


# --- A visit is very close ------------------------------------------------------------------


def test_a_scheduled_visit_on_the_day_of_now_or_the_day_after_is_very_close() -> None:
    """The day is the clinic's. The database returns UTC, where 23:59 is already the next day."""
    given = facts(
        appointments=[
            visit("a0", at("2026-03-11", "16:00")),
            visit("a1", at("2026-03-12", "16:30")),
            visit("a2", at("2026-03-13", "23:59").astimezone(UTC)),
            visit("a3", at("2026-03-14", "00:00").astimezone(UTC)),
            visit("a4", at("2026-03-12", "08:00"), "completed"),
            visit("a5", at("2026-03-13"), "cancelled", cancelled_at=at("2026-03-01")),
        ]
    )

    assert given == (
        Fact(
            FactCode.VISIT_VERY_CLOSE,
            "Visit a1 is very close: 12 March, the same day as now.",
            ("a1",),
        ),
        Fact(
            FactCode.VISIT_VERY_CLOSE,
            "Visit a2 is very close: 13 March, the day after now.",
            ("a2",),
        ),
    )


# --- Many visits in a short time ------------------------------------------------------------


def three_visits(first_day: str = "2026-02-12") -> list[Appointment]:
    return [
        visit("a1", at(first_day), "completed"),
        visit("a2", at("2026-02-25"), "completed"),
        visit("a3", at("2026-03-10"), "completed"),
    ]


def test_three_completed_visits_of_one_pet_in_thirty_days_are_a_fact() -> None:
    given = facts(appointments=three_visits())

    assert given == (
        Fact(
            FactCode.MANY_VISITS,
            "One pet had three or more completed visits in the last 30 days: a1, a2, a3.",
            ("a1", "a2", "a3"),
        ),
    )


def test_fewer_visits_older_visits_or_visits_of_two_pets_are_not_that_fact() -> None:
    two = three_visits()[:2]
    one_too_old = three_visits(first_day="2026-02-09")
    two_pets = [*two, visit("a3", at("2026-03-10"), "completed", pet_id="p2")]
    not_completed = [
        *two,
        visit("a3", at("2026-03-10"), "cancelled", cancelled_at=at("2026-03-09")),
    ]

    assert facts(appointments=two) == ()
    assert facts(appointments=one_too_old) == ()
    assert facts(pets=[pet("p1"), pet("p2", name="Kiwi")], appointments=two_pets) == ()
    assert facts(appointments=not_completed) == ()


# --- A pet died -----------------------------------------------------------------------------


def test_a_pet_that_died_inside_the_ninety_days_is_a_fact() -> None:
    lately = pet("p2", name="Milo", status="deceased", status_date=date(2026, 2, 1))
    long_ago = pet("p3", name="Rex", status="deceased", status_date=date(2025, 11, 18))

    given = facts(pets=[pet("p1"), lately, long_ago])

    assert given == (
        Fact(FactCode.PET_DIED, "A pet of this number died on 1 February (event p2).", ("p2",)),
    )


# --- Every fact comes from the timeline -----------------------------------------------------


def test_a_fact_is_kept_only_when_its_events_are_in_the_timeline() -> None:
    """The model must be able to find what a fact points at. The timeline keeps forty
    events, so forty newer ones push the message out, and it is no longer a fact.
    The control is the first case: with one visit fewer, the message is in."""
    waiting = message("m1", at("2026-03-11"))
    ahead = [visit(f"a{n:02}", at("2026-04-01") + timedelta(days=n)) for n in range(MAX_EVENTS)]

    assert found(facts(appointments=ahead[1:], messages=[waiting])) == [
        ("message_waiting", ("m1",))
    ]
    assert facts(appointments=ahead, messages=[waiting]) == ()


def test_the_facts_hold_no_name_and_no_reason() -> None:
    """Not the client's name, not the pet's, and not the reason of a visit: these are
    text of the records. The control is the last line: the ids are there."""
    given = facts(
        appointments=[
            visit("a7", at("2026-03-06"), "completed", reason="Knee surgery"),
            visit("a8", at("2026-03-13")),
        ],
        messages=[message("m1", at("2026-03-11"))],
    )

    everything = repr(given)

    assert "Zed" not in everything and "Quillfeather" not in everything
    assert "Bo" not in everything and "Knee" not in everything
    assert "a7" in everything and "m1" in everything and "a8" in everything


def test_the_same_records_give_the_same_facts_whatever_their_order() -> None:
    visits = [
        visit("a2", at("2026-03-13")),
        visit("a1", at("2026-03-13")),
        visit("a7", at("2026-03-06"), "completed", reason="Knee surgery"),
    ]
    messages = [message("m1", at("2026-03-11")), reminder("m0", at("2026-03-01"))]

    one = facts(appointments=visits, messages=messages)
    other = facts(appointments=list(reversed(visits)), messages=list(reversed(messages)))

    assert one == other
    assert [str(fact.code) for fact in one] == [
        "message_waiting",
        "recent_procedure",
        "visit_very_close",
        "visit_very_close",
    ]


# --- The example data, read through the real query -------------------------------------------

EIGHT_NUMBERS = {
    "+15550101": [("message_waiting", ("m1",)), ("visit_very_close", ("a1",))],
    "+15550102": [("reminder_unanswered", ("m2",)), ("visit_very_close", ("a4",))],
    "+15550199": [],
    "+15550104": [("message_waiting", ("m5",))],
    "+15550105": [("message_waiting", ("m6",))],
    "+15550106": [("message_waiting", ("m141",)), ("recent_procedure", ("a7",))],
    "+15550107": [("cancelled_after_last_message", ("a9", "m7"))],
    "+15550108": [],
}


@pytest.mark.parametrize("phone", EIGHT_NUMBERS)
async def test_the_facts_of_each_of_the_eight_numbers(
    seeded: None, engine: AsyncEngine, phone: str
) -> None:
    """Read from data/clinic.json with 12 March 2026 as now, and the settings as they are.

    Tomás, Marcus and Leona are the three the plan names: the cancellation after
    a confirmation, the reminder nobody answered, and the question after a surgery."""
    settings = Settings()
    async with AsyncSession(engine) as session:
        records = await queries.load_caller_records(session, phone, since=NOW - HISTORY)

    given = build_facts(
        records,
        build_timeline(records, NOW),
        NOW,
        procedure_words=settings.procedure_words,
        booking_phrases=settings.booking_phrases,
    )

    assert found(given) == EIGHT_NUMBERS[phone]


THREE_TEXTS = {
    "+15550107": "Visit a9 was cancelled on 11 March, "
    "after the client's last message (m7, of 9 March).",
    "+15550102": "Clinic reminder m2, of 9 March, asks to book. "
    "The client wrote nothing after it, and no visit is booked after it.",
    "+15550106": "Client message m141, of 9 March, has no reply from a person.",
}


@pytest.mark.parametrize("phone", THREE_TEXTS)
async def test_the_first_fact_of_tomas_marcus_and_leona_word_for_word(
    seeded: None, engine: AsyncEngine, phone: str
) -> None:
    """The days are days of the clinic's zone. Tomás and Leona both wrote late on
    9 March, which is already 10 March in UTC."""
    settings = Settings()
    async with AsyncSession(engine) as session:
        records = await queries.load_caller_records(session, phone, since=NOW - HISTORY)

    given = build_facts(
        records,
        build_timeline(records, NOW),
        NOW,
        procedure_words=settings.procedure_words,
        booking_phrases=settings.booking_phrases,
    )

    assert given[0].text == THREE_TEXTS[phone]
