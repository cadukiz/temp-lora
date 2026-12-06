"""The timeline: every dated record of one phone number, oldest first.

It is what the model reads to say why the client is probably calling. The
builder is a pure function: records and a time go in, a list of events comes out.
"""

from dataclasses import dataclass
from datetime import datetime, time
from enum import StrEnum

from app.models import AppointmentStatus, CallStatus, Direction, PetStatus
from app.queries import CallerRecords
from app.rules import HISTORY, cut, local
from app.workflow.money import is_about_money

MAX_EVENTS = 40
MAX_TEXT_LENGTH = 500


class EventType(StrEnum):
    VISIT_COMPLETED = "visit_completed"
    VISIT_SCHEDULED = "visit_scheduled"
    VISIT_CANCELLED = "visit_cancelled"
    CLIENT_MESSAGE = "client_message"
    CLINIC_MESSAGE = "clinic_message"
    CALL_NOTE = "call_note"
    CALL_MISSED = "call_missed"
    PET_DIED = "pet_died"


@dataclass(frozen=True)
class Event:
    """One dated record. `id` is the id of the record, so an answer can point at it.

    It holds no client name, no phone number and no amount of money.
    """

    type: EventType
    id: str
    # When it happened, in the clinic's zone. The timeline is ordered by it.
    at: datetime
    # The name of the pet, for a visit and for a death.
    pet: str | None = None
    # The reason of a visit.
    reason: str | None = None
    # The text of a message or of a note. A client's text is untrusted.
    text: str | None = None
    # For a clinic message: true when no person wrote it.
    automatic: bool | None = None
    # For a cancelled visit: when the visit was to take place, and who cancelled it.
    visit_at: datetime | None = None
    cancelled_by: str | None = None


def build_timeline(records: CallerRecords, now: datetime) -> tuple[Event, ...]:
    """The events of the last ninety days and everything ahead, oldest first.

    `now` carries the clinic's zone, and every time in the timeline is given in
    it. At most `MAX_EVENTS` events are kept: when there are more, the oldest go.
    """
    found = (
        *_visits(records, now),
        *_messages(records, now),
        *_calls(records, now),
        *_deaths(records, now),
    )
    events = [event for event in found if event.at >= now - HISTORY]
    # The id settles two events of the same minute, so row order never changes the result.
    events.sort(key=lambda event: (event.at, event.id))
    return tuple(events[-MAX_EVENTS:])


def _visits(records: CallerRecords, now: datetime) -> list[Event]:
    # A name and a reason are text of the records, so they have the limit of every text.
    names = {pet.id: cut(pet.name, MAX_TEXT_LENGTH) for pet in records.pets}
    events = []
    for visit in records.appointments:
        when = local(visit.scheduled_at, now)
        pet, reason = names[visit.pet_id], cut(visit.reason, MAX_TEXT_LENGTH)
        if visit.status == AppointmentStatus.CANCELLED:
            # The cancellation is what happened. A constraint gives it a time.
            assert visit.cancelled_at is not None
            events.append(
                Event(
                    EventType.VISIT_CANCELLED,
                    visit.id,
                    local(visit.cancelled_at, now),
                    pet=pet,
                    reason=reason,
                    visit_at=when,
                    cancelled_by=visit.cancelled_by,
                )
            )
        elif visit.status == AppointmentStatus.COMPLETED:
            events.append(Event(EventType.VISIT_COMPLETED, visit.id, when, pet=pet, reason=reason))
        else:
            events.append(Event(EventType.VISIT_SCHEDULED, visit.id, when, pet=pet, reason=reason))
    return events


def _messages(records: CallerRecords, now: datetime) -> list[Event]:
    events = []
    for message in records.messages:
        when = local(message.sent_at, now)
        text = cut(message.body, MAX_TEXT_LENGTH)
        if message.direction == Direction.INBOUND:
            events.append(Event(EventType.CLIENT_MESSAGE, message.id, when, text=text))
        elif message.automated and is_about_money(message.body):
            # D39. An automatic message about an invoice or a payment is never sent.
            continue
        else:
            events.append(
                Event(
                    EventType.CLINIC_MESSAGE,
                    message.id,
                    when,
                    text=text,
                    automatic=message.automated,
                )
            )
    return events


def _calls(records: CallerRecords, now: datetime) -> list[Event]:
    """A change of status alone is not an event. A note is, and so is a missed call."""
    events = []
    for call in records.calls:
        when = local(call.received_at, now)
        if call.note:
            text = cut(call.note, MAX_TEXT_LENGTH)
            events.append(Event(EventType.CALL_NOTE, call.id, when, text=text))
        elif call.status == CallStatus.MISSED:
            events.append(Event(EventType.CALL_MISSED, call.id, when))
    return events


def _deaths(records: CallerRecords, now: datetime) -> list[Event]:
    events = []
    for pet in records.pets:
        if pet.status != PetStatus.DECEASED or pet.status_date is None:
            continue
        # The data gives a day and no time, so the event sits at the start of that day.
        when = datetime.combine(pet.status_date, time.min, tzinfo=now.tzinfo)
        name = cut(pet.name, MAX_TEXT_LENGTH)
        events.append(Event(EventType.PET_DIED, pet.id, when, pet=name))
    return events
