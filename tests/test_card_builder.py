"""The rules of the card, one at a time. The builder is a pure function: records and a
time go in, a card comes out. No database is used here. Tests T10, T18, T19 and T32."""

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from app.models import Appointment, Call, Client, Invoice, Message, Pet, StaffNote
from app.queries import CallerRecords
from app.schemas.card import Card
from app.services.card import build_card

BOGOTA = ZoneInfo("America/Bogota")
NOW = datetime(2026, 3, 12, 9, 0, tzinfo=BOGOTA)
PHONE = "+15550100"


def at(day: str, time: str = "10:00") -> datetime:
    return datetime.fromisoformat(f"{day}T{time}").replace(tzinfo=BOGOTA)


def client(id: str = "c1", name: str = "Ana Ruiz") -> Client:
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


def build(
    clients: list[Client] | None = None,
    pets: list[Pet] | None = None,
    appointments: list[Appointment] | None = None,
    unpaid_invoices: list[Invoice] | None = None,
    notes: list[StaffNote] | None = None,
    messages: list[Message] | None = None,
    last_note: Call | None = None,
    now: datetime = NOW,
) -> Card:
    records = CallerRecords(
        phone=PHONE,
        clients=[client()] if clients is None else clients,
        pets=[pet()] if pets is None else pets,
        appointments=appointments or [],
        unpaid_invoices=unpaid_invoices or [],
        notes=notes or [],
        messages=messages or [],
        last_note=last_note,
    )
    return build_card(records, now, procedure_words=("surgery",))


def alert_codes(card: Card) -> list[str]:
    return [alert.code for alert in card.details.alerts]


# --- Line 1: who is calling ----------------------------------------------------------------


def test_one_client_is_shown_with_each_pet() -> None:
    card = build(pets=[pet("p1", name="Bo"), pet("p2", name="Kiwi", species="cat")])

    assert card.phone == PHONE
    assert card.top.unknown_caller is False
    assert card.top.ask_which_pet is False
    assert [(c.client_id, c.name) for c in card.top.who] == [("c1", "Ana Ruiz")]
    assert [(p.name, p.species, p.status) for p in card.top.who[0].pets] == [
        ("Bo", "dog", "active"),
        ("Kiwi", "cat", "active"),
    ]


def test_a_number_not_on_file_gets_a_card_that_says_so() -> None:
    """D11."""
    card = build(clients=[], pets=[])

    assert card.top.unknown_caller is True
    assert card.top.who == []
    assert card.top.ask_which_pet is False
    assert card.top.next_appointment is None
    assert card.details.balance == []
    assert card.priority.level == "normal"


def test_a_shared_number_lists_every_client_and_asks_which_pet() -> None:
    """D4."""
    card = build(
        clients=[client("c1", "Ana Ruiz"), client("c2", "Luis Ruiz")],
        pets=[pet("p1", "c1", "Bo"), pet("p2", "c2", "Kiwi")],
    )

    assert card.top.ask_which_pet is True
    assert {c.name: [p.name for p in c.pets] for c in card.top.who} == {
        "Ana Ruiz": ["Bo"],
        "Luis Ruiz": ["Kiwi"],
    }


def test_on_a_shared_number_the_client_who_wrote_last_comes_first() -> None:
    """A hint for the receptionist, not a guess presented as a fact."""
    clients = [client("c1", "Ana Ruiz"), client("c2", "Luis Ruiz")]
    pets = [pet("p1", "c1"), pet("p2", "c2")]

    ana_last = build(
        clients=clients,
        pets=pets,
        messages=[
            message("m1", at("2026-03-01"), client_id="c2"),
            message("m2", at("2026-03-05"), client_id="c1"),
        ],
    )
    luis_last = build(
        clients=clients,
        pets=pets,
        messages=[
            message("m1", at("2026-03-05"), client_id="c2"),
            message("m2", at("2026-03-01"), client_id="c1"),
            # A message from the clinic is not the client's activity.
            message("m3", at("2026-03-09"), "outbound", client_id="c1"),
        ],
    )

    assert [c.name for c in ana_last.top.who] == ["Ana Ruiz", "Luis Ruiz"]
    assert [c.name for c in luis_last.top.who] == ["Luis Ruiz", "Ana Ruiz"]


def test_a_pet_that_died_is_flagged_with_its_date() -> None:
    """T10."""
    card = build(pets=[pet(status="deceased", status_date=date(2025, 11, 18))])

    shown = card.top.who[0].pets[0]
    assert (shown.status, shown.status_date) == ("deceased", date(2025, 11, 18))
    assert card.model_dump(mode="json")["top"]["who"][0]["pets"][0]["status_date"] == "2025-11-18"


def test_a_pet_that_died_is_not_offered_as_a_choice() -> None:
    """T10. Two clients, one living pet between them: there is nothing to ask."""
    clients = [client("c1", "Ana Ruiz"), client("c2", "Luis Ruiz")]

    one_alive = build(
        clients=clients,
        pets=[
            pet("p1", "c1"),
            pet("p2", "c2", status="deceased", status_date=date(2025, 11, 18)),
        ],
    )
    both_alive = build(clients=clients, pets=[pet("p1", "c1"), pet("p2", "c2")])

    assert one_alive.top.ask_which_pet is False
    assert both_alive.top.ask_which_pet is True


# --- Line 3: the next appointment ------------------------------------------------------------


def test_the_next_appointment_is_the_earliest_scheduled_visit_in_the_future() -> None:
    """T18."""
    card = build(
        appointments=[
            visit("a1", at("2026-03-20")),
            visit("a2", at("2026-03-13"), reason="Dental cleaning"),
            visit("a3", at("2026-03-10")),
            visit("a4", at("2026-03-12", "08:59")),
            visit("a5", at("2026-03-12", "09:30"), "cancelled", cancelled_at=at("2026-03-11")),
            visit("a6", at("2026-03-12", "09:45"), "completed"),
        ]
    )

    assert card.top.next_appointment is not None
    assert card.top.next_appointment.id == "a2"
    assert card.top.next_appointment.reason == "Dental cleaning"


def test_the_next_appointment_follows_the_clock() -> None:
    """T18. The same records, read one day later."""
    appointments = [visit("a1", at("2026-03-13")), visit("a2", at("2026-03-20"))]

    today = build(appointments=appointments)
    after_the_first = build(appointments=appointments, now=at("2026-03-13", "10:01"))
    after_both = build(appointments=appointments, now=at("2026-03-21"))

    assert today.top.next_appointment and today.top.next_appointment.id == "a1"
    assert after_the_first.top.next_appointment and after_the_first.top.next_appointment.id == "a2"
    assert after_both.top.next_appointment is None


def test_times_on_the_card_carry_the_offset_of_the_clinic() -> None:
    """T18. The database returns UTC. The card says 10:00 in Bogota."""
    stored_in_utc = datetime.fromisoformat("2026-03-13T15:00:00+00:00")

    card = build(appointments=[visit("a1", stored_in_utc)]).model_dump(mode="json")

    assert card["top"]["next_appointment"]["at"] == "2026-03-13T10:00:00-05:00"
    assert card["details"]["appointments"][0]["at"] == "2026-03-13T10:00:00-05:00"


# --- The details -----------------------------------------------------------------------------


def test_the_appointments_shown_are_scheduled_last_completed_and_recently_cancelled() -> None:
    card = build(
        pets=[pet("p1"), pet("p2")],
        appointments=[
            visit("old-done", at("2025-06-01"), "completed"),
            visit("last-done", at("2026-01-15"), "completed"),
            visit("other-pet-done", at("2024-02-01"), "completed", pet_id="p2"),
            visit("next", at("2026-03-13")),
            visit("cancelled-old", at("2026-02-01"), "cancelled", cancelled_at=at("2026-01-30")),
            visit("cancelled-new", at("2026-02-20"), "cancelled", cancelled_at=at("2026-02-19")),
            visit("cancelled-ahead", at("2026-04-02"), "cancelled", cancelled_at=at("2026-03-01")),
        ],
    )

    assert [a.id for a in card.details.appointments] == [
        "other-pet-done",
        "last-done",
        "cancelled-new",
        "next",
        "cancelled-ahead",
    ]


def test_the_balance_is_what_each_client_still_owes() -> None:
    """D12. In cents, from the invoices, and never in the top of the card."""
    card = build(
        clients=[client("c1", "Ana Ruiz"), client("c2", "Luis Ruiz")],
        pets=[pet("p1", "c1"), pet("p2", "c2")],
        unpaid_invoices=[
            Invoice(
                id="i1",
                client_id="c1",
                issued=date(2026, 2, 19),
                total_cents=24000,
                paid_cents=10000,
            ),
            Invoice(
                id="i2", client_id="c1", issued=date(2026, 3, 1), total_cents=5000, paid_cents=0
            ),
        ],
    )

    owed = {
        b.client_id: (b.owed_cents, [i.id for i in b.unpaid_invoices]) for b in card.details.balance
    }
    assert owed == {"c1": (19000, ["i1", "i2"]), "c2": (0, [])}
    assert "19000" not in card.top.model_dump_json()


def test_front_desk_notes_are_shown_word_for_word() -> None:
    card = build(
        notes=[
            StaffNote(
                id="n1", client_id="c1", visibility="front_desk", body="Prefers calls after 3pm."
            )
        ]
    )

    assert [(n.id, n.client_id, n.text) for n in card.details.staff_notes] == [
        ("n1", "c1", "Prefers calls after 3pm.")
    ]


def test_the_latest_note_of_an_earlier_call_is_on_the_card() -> None:
    earlier = Call(
        id="call-0",
        from_phone=PHONE,
        answered_by_role="front_desk",
        status="ended",
        note="Moved the cleaning to 17 March.",
        received_at=datetime.fromisoformat("2026-03-11T20:00:00+00:00"),
    )

    with_note = build(last_note=earlier).details.last_call
    without = build().details.last_call

    assert with_note is not None
    assert with_note.model_dump(mode="json") == {
        "call_id": "call-0",
        "at": "2026-03-11T15:00:00-05:00",
        "note": "Moved the cleaning to 17 March.",
    }
    assert without is None


def test_recent_messages_are_the_last_three_from_the_client_newest_first() -> None:
    card = build(
        messages=[
            message("m1", at("2026-03-01"), body="One"),
            message("m2", at("2026-03-02"), body="Two"),
            message("m3", at("2026-03-03"), "outbound", body="From the clinic"),
            message("m4", at("2026-03-04"), body="Four"),
            message("m5", at("2026-03-05"), body="Five"),
        ]
    )

    assert [(m.id, m.text, m.flagged) for m in card.details.recent_messages] == [
        ("m5", "Five", False),
        ("m4", "Four", False),
        ("m2", "Two", False),
    ]


def test_a_long_message_is_cut() -> None:
    card = build(messages=[message("m1", at("2026-03-01"), body="x" * 2000)])

    shown = card.details.recent_messages[0].text
    assert len(shown) == 500
    assert shown.endswith("…")


def test_the_card_reads_thirty_days_of_messages_even_when_more_are_loaded() -> None:
    """D13. The records go back ninety days, for the model. The card keeps its thirty.

    Each old message would change the card if it were read: one would be shown,
    one would be waiting, and one would put its writer first on a shared number."""
    card = build(
        clients=[client("c1", "Ana Ruiz"), client("c2", "Ben Ruiz")],
        pets=[pet("p1", "c1"), pet("p2", "c2", "Kiwi")],
        messages=[
            message("old-1", at("2026-02-10", "08:59"), client_id="c2", body="Forty days ago"),
            message("m1", at("2026-02-10", "09:00"), client_id="c1", body="Thirty days ago"),
            message("m2", at("2026-03-01"), "outbound", client_id="c1", body="A reply"),
        ],
    )

    assert [m.id for m in card.details.recent_messages] == ["m1"]
    assert alert_codes(card) == []
    assert [c.client_id for c in card.top.who] == ["c1", "c2"]


# --- Alerts ----------------------------------------------------------------------------------


def test_a_message_with_no_reply_is_waiting() -> None:
    """T19."""
    card = build(messages=[message("m1", at("2026-03-11", "18:05"))])

    assert alert_codes(card) == ["message_waiting"]
    waiting = card.details.alerts[0]
    assert waiting.evidence == ["m1"]
    assert waiting.text == "Ana Ruiz's message of 11 March has no reply yet."


def test_the_date_in_an_alert_is_the_date_at_the_clinic() -> None:
    """Sent on Monday 9 March at 21:40 in Bogota. In UTC it is already Tuesday."""
    stored_in_utc = datetime.fromisoformat("2026-03-10T02:40:00+00:00")

    card = build(messages=[message("m1", stored_in_utc)])

    assert card.details.alerts[0].text == "Ana Ruiz's message of 9 March has no reply yet."


def test_a_message_followed_only_by_automatic_messages_is_still_waiting() -> None:
    """T19. Leona's case: three automatic messages came after her question."""
    card = build(
        messages=[
            message("m1", at("2026-03-09", "21:40")),
            message("m2", at("2026-03-10", "08:00"), "outbound", automated=True),
            message("m3", at("2026-03-11", "08:00"), "outbound", automated=True),
        ]
    )

    assert alert_codes(card) == ["message_waiting"]
    assert card.details.alerts[0].evidence == ["m1"]


def test_a_message_answered_by_a_person_is_not_waiting() -> None:
    """T19."""
    card = build(
        messages=[
            message("m1", at("2026-03-10", "12:10")),
            message("m2", at("2026-03-10", "12:45"), "outbound"),
        ]
    )

    assert alert_codes(card) == []


def test_a_reply_does_not_cover_a_message_sent_after_it() -> None:
    card = build(
        messages=[
            message("m1", at("2026-03-10", "12:10")),
            message("m2", at("2026-03-10", "12:45"), "outbound"),
            message("m3", at("2026-03-11", "09:00")),
        ]
    )

    assert alert_codes(card) == ["message_waiting"]
    assert card.details.alerts[0].evidence == ["m3"]


def test_a_reply_to_one_client_does_not_answer_another_on_the_same_number() -> None:
    card = build(
        clients=[client("c1", "Ana Ruiz"), client("c2", "Luis Ruiz")],
        pets=[pet("p1", "c1"), pet("p2", "c2")],
        messages=[
            message("m1", at("2026-03-10", "12:10"), client_id="c1"),
            message("m2", at("2026-03-10", "12:45"), "outbound", client_id="c2"),
        ],
    )

    assert alert_codes(card) == ["message_waiting"]
    assert card.details.alerts[0].text.startswith("Ana Ruiz's message")


def test_a_cancelled_visit_raises_an_alert_while_it_is_recent() -> None:
    def cancelled(day: str) -> Appointment:
        return visit(
            "a9",
            at(day, "10:30"),
            "cancelled",
            reason="Puppy vaccination, 2nd dose",
            cancelled_at=at("2026-02-01", "17:40"),
            cancelled_by="client_via_app",
        )

    ahead = build(appointments=[cancelled("2026-03-14")])
    last_week = build(appointments=[cancelled("2026-03-05")])
    long_ago = build(appointments=[cancelled("2026-02-09")])

    assert alert_codes(ahead) == ["appointment_cancelled"]
    assert ahead.details.alerts[0].evidence == ["a9"]
    assert ahead.details.alerts[0].text == (
        "Bo's visit of 14 March at 10:30 (Puppy vaccination, 2nd dose) "
        "was cancelled on 1 February by client via app."
    )
    assert alert_codes(last_week) == ["appointment_cancelled"]
    assert alert_codes(long_ago) == []


# --- Priority (D41) --------------------------------------------------------------------------


def test_a_procedure_in_a_completed_visit_of_the_last_14_days_flags_the_card() -> None:
    """T32."""
    card = build(
        pets=[pet(name="Tomato", species="cat")],
        appointments=[
            visit(
                "a7", at("2026-03-06", "08:00"), "completed", reason="Dental extraction (surgery)"
            )
        ],
    )

    assert card.priority.model_dump() == {
        "level": "high",
        "reason": "Dental extraction (surgery), 6 March",
        "evidence": ["a7"],
    }
    assert alert_codes(card) == ["recent_procedure"]
    assert card.details.alerts[0].evidence == ["a7"]
    assert card.details.alerts[0].text == (
        "Tomato had a procedure on 6 March: Dental extraction (surgery)."
    )


def test_a_visit_that_only_mentions_a_surgery_does_not_flag_the_card() -> None:
    """T32. Only completed visits are read, so a recheck that is booked is not a procedure."""
    not_procedures = [
        visit("a8", at("2026-03-20", "09:00"), "scheduled", reason="Post-surgery recheck"),
        visit(
            "a9",
            at("2026-03-10"),
            "cancelled",
            reason="Knee surgery",
            cancelled_at=at("2026-03-09"),
        ),
        visit("a10", at("2026-03-05"), "completed", reason="Vaccination"),
    ]

    card = build(appointments=not_procedures)

    assert card.priority.model_dump() == {"level": "normal", "reason": None, "evidence": []}
    assert "recent_procedure" not in alert_codes(card)


def test_the_flag_lasts_14_days_and_ignores_letter_case() -> None:
    """T32."""

    def priority(day: str, time: str, reason: str = "Knee SURGERY") -> str:
        return build(
            appointments=[visit("a1", at(day, time), "completed", reason=reason)]
        ).priority.level

    assert priority("2026-02-26", "09:00") == "high"  # exactly 14 days before 12 March, 09:00
    assert priority("2026-02-26", "08:59") == "normal"
    assert priority("2026-03-11", "17:00") == "high"


def test_the_words_that_mean_a_procedure_are_configuration() -> None:
    records = CallerRecords(
        phone=PHONE,
        clients=[client()],
        pets=[pet()],
        appointments=[visit("a1", at("2026-03-06"), "completed", reason="Tooth extraction")],
        unpaid_invoices=[],
        notes=[],
        messages=[],
        last_note=None,
    )

    assert build_card(records, NOW, procedure_words=("surgery",)).priority.level == "normal"
    assert (
        build_card(records, NOW, procedure_words=("surgery", "extraction")).priority.level == "high"
    )


def test_a_card_with_nothing_to_report_is_quiet() -> None:
    """The control for the alert tests: the same builder, and no alert fires."""
    card = build(
        appointments=[visit("a1", at("2026-03-13")), visit("a2", at("2025-09-03"), "completed")],
        messages=[
            message("m1", at("2026-03-10")),
            message("m2", at("2026-03-10", "11:00"), "outbound"),
        ],
    )

    assert card.details.alerts == []
    assert card.priority.level == "normal"
    assert card.top.likely_reason is None
    assert card.card_version == "v1"
    assert NOW - timedelta(days=30) < at("2026-03-10")
