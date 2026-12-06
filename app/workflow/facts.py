"""The facts: what code works out from the records, so the model does no date arithmetic.

Each fact is one small rule, and names the events it comes from. The model reads
the facts after the timeline. `build_facts` is a pure function, like the
timeline builder: records and a time go in, a list of facts comes out.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

from app.models import Appointment, AppointmentStatus, Direction, Message, PetStatus
from app.queries import CallerRecords
from app.rules import (
    RECENT,
    client_messages,
    day,
    local,
    recent_messages,
    recent_procedures,
    waiting_message,
)
from app.workflow.timeline import Event

# This many completed visits of one pet in thirty days are many. The text of the
# fact says "three or more".
MANY_VISITS = 3


class FactCode(StrEnum):
    MESSAGE_WAITING = "message_waiting"
    CANCELLED_AFTER_LAST_MESSAGE = "cancelled_after_last_message"
    REMINDER_UNANSWERED = "reminder_unanswered"
    RECENT_PROCEDURE = "recent_procedure"
    VISIT_VERY_CLOSE = "visit_very_close"
    MANY_VISITS = "many_visits"
    PET_DIED = "pet_died"


@dataclass(frozen=True)
class Fact:
    """One thing code worked out. `evidence` holds the ids of the events it comes from.

    The text holds ids, dates and words written here, and nothing else. It never
    repeats a reason, a name or a message of the records: the prompt calls the
    facts trusted, and a text of the records is data (plan/security.md).

    The text gives each date as it is, never as "today" or "six days ago". It
    holds no client name, no phone number and no amount of money.
    """

    code: FactCode
    text: str
    evidence: tuple[str, ...]


def build_facts(
    records: CallerRecords,
    timeline: Sequence[Event],
    now: datetime,
    *,
    procedure_words: tuple[str, ...],
    booking_phrases: tuple[str, ...],
) -> tuple[Fact, ...]:
    """The facts of a number as they are at `now`, in a fixed order.

    A fact is kept only when every event it points at is in the timeline, so the
    model can always find what a fact is about.
    """
    found = (
        *_messages_waiting(records, now),
        *_cancelled_after_last_message(records, now),
        *_reminders_unanswered(records, now, booking_phrases),
        *_recent_procedures(records, now, procedure_words),
        *_visits_very_close(records, now),
        *_many_visits(records, now),
        *_pets_that_died(records),
    )
    in_timeline = {event.id for event in timeline}
    return tuple(fact for fact in found if in_timeline.issuperset(fact.evidence))


def _messages_waiting(records: CallerRecords, now: datetime) -> list[Fact]:
    """The rule of the card's alert, with its thirty days (D13)."""
    recent = recent_messages(records.messages, now)
    waiting = [
        waiting_message([message for message in recent if message.client_id == client.id])
        for client in records.clients
    ]
    return [
        Fact(
            FactCode.MESSAGE_WAITING,
            f"Client message {message.id}, of {day(local(message.sent_at, now))}, "
            "has no reply from a person.",
            (message.id,),
        )
        for message in sorted((one for one in waiting if one is not None), key=_sent)
    ]


def _cancelled_after_last_message(records: CallerRecords, now: datetime) -> list[Fact]:
    """A visit that was cancelled after its client last wrote.

    The client who counts is the owner of the pet. On a shared number, a message
    from the other client says nothing about this visit.
    """
    owner = {pet.id: pet.client_id for pet in records.pets}
    facts = []
    for visit in sorted(records.appointments, key=_scheduled):
        if visit.status != AppointmentStatus.CANCELLED or visit.cancelled_at is None:
            continue
        written = [
            message
            for message in client_messages(records.messages)
            if message.client_id == owner[visit.pet_id]
        ]
        if not written:
            continue
        last = max(written, key=_sent)
        if visit.cancelled_at > last.sent_at:
            facts.append(
                Fact(
                    FactCode.CANCELLED_AFTER_LAST_MESSAGE,
                    f"Visit {visit.id} was cancelled on {day(local(visit.cancelled_at, now))}, "
                    f"after the client's last message ({last.id}, "
                    f"of {day(local(last.sent_at, now))}).",
                    (visit.id, last.id),
                )
            )
    return facts


def _reminders_unanswered(
    records: CallerRecords, now: datetime, phrases: tuple[str, ...]
) -> list[Fact]:
    """An automatic clinic message that asks to book, with nothing from the client after it.

    "Asks to book" is a heuristic: the data has no field for what a reminder asks,
    so the text is searched for a short configured list of phrases. "Nothing after
    it" means no message from that client, and no visit of one of their pets that
    is dated after the reminder and was not cancelled.
    """
    owner = {pet.id: pet.client_id for pet in records.pets}
    facts = []
    for reminder in sorted(records.messages, key=_sent):
        asks_to_book = (
            reminder.direction == Direction.OUTBOUND
            and reminder.automated
            and any(phrase.lower() in reminder.body.lower() for phrase in phrases)
        )
        if not asks_to_book:
            continue
        wrote = any(
            message.direction == Direction.INBOUND
            and message.client_id == reminder.client_id
            and message.sent_at > reminder.sent_at
            for message in records.messages
        )
        has_a_visit = any(
            visit.status != AppointmentStatus.CANCELLED
            and owner[visit.pet_id] == reminder.client_id
            and visit.scheduled_at > reminder.sent_at
            for visit in records.appointments
        )
        if not wrote and not has_a_visit:
            facts.append(
                Fact(
                    FactCode.REMINDER_UNANSWERED,
                    f"Clinic reminder {reminder.id}, of {day(local(reminder.sent_at, now))}, "
                    "asks to book. The client wrote nothing after it, "
                    "and no visit is booked after it.",
                    (reminder.id,),
                )
            )
    return facts


def _recent_procedures(records: CallerRecords, now: datetime, words: tuple[str, ...]) -> list[Fact]:
    """The rule of the card's alert: a completed visit of the last fourteen days.

    The pet and the reason are in the visit's own event, which the fact names."""
    return [
        Fact(
            FactCode.RECENT_PROCEDURE,
            f"Visit {visit.id}, of {day(local(visit.scheduled_at, now))}, was a procedure.",
            (visit.id,),
        )
        for visit in sorted(recent_procedures(records.appointments, now, words), key=_scheduled)
    ]


def _visits_very_close(records: CallerRecords, now: datetime) -> list[Fact]:
    """A scheduled visit on the day of now, or on the day after."""
    today = now.date()
    close = {today: "the same day as now", today + timedelta(days=1): "the day after now"}
    facts = []
    for visit in sorted(records.appointments, key=_scheduled):
        when = local(visit.scheduled_at, now)
        if visit.status == AppointmentStatus.SCHEDULED and when.date() in close:
            facts.append(
                Fact(
                    FactCode.VISIT_VERY_CLOSE,
                    f"Visit {visit.id} is very close: {day(when)}, {close[when.date()]}.",
                    (visit.id,),
                )
            )
    return facts


def _many_visits(records: CallerRecords, now: datetime) -> list[Fact]:
    """Three or more completed visits of one pet in the last thirty days."""
    facts = []
    for pet in sorted(records.pets, key=lambda pet: pet.id):
        visits = sorted(
            (
                visit
                for visit in records.appointments
                if visit.pet_id == pet.id
                and visit.status == AppointmentStatus.COMPLETED
                and now - RECENT <= visit.scheduled_at <= now
            ),
            key=_scheduled,
        )
        if len(visits) >= MANY_VISITS:
            ids = tuple(visit.id for visit in visits)
            facts.append(
                Fact(
                    FactCode.MANY_VISITS,
                    "One pet had three or more completed visits in the last 30 days: "
                    f"{', '.join(ids)}.",
                    ids,
                )
            )
    return facts


def _pets_that_died(records: CallerRecords) -> list[Fact]:
    """The timeline holds a death of the last ninety days. An older one is no fact."""
    facts = []
    for pet in sorted(records.pets, key=lambda pet: pet.id):
        if pet.status == PetStatus.DECEASED and pet.status_date is not None:
            facts.append(
                Fact(
                    FactCode.PET_DIED,
                    f"A pet of this number died on {day(pet.status_date)} (event {pet.id}).",
                    (pet.id,),
                )
            )
    return facts


def _sent(message: Message) -> tuple[datetime, str]:
    """The id settles two messages of the same minute, so row order never changes the result."""
    return (message.sent_at, message.id)


def _scheduled(visit: Appointment) -> tuple[datetime, str]:
    return (visit.scheduled_at, visit.id)
