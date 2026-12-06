"""The card builder: records and a time go in, a card comes out.

A pure function. It does not query and it does not read the clock, so each rule
below is a unit test. Everything here is a fact from the database. The one line
a model writes arrives ready, as `reason`.
"""

from collections.abc import Sequence
from datetime import datetime

from app.models import Appointment, AppointmentStatus, Client, Message, Pet, PetStatus
from app.queries import CallerRecords
from app.rules import (
    cancelled_recently,
    client_messages,
    cut,
    day,
    local,
    recent_messages,
    recent_procedures,
    shown_appointments,
    waiting_message,
)
from app.schemas.card import (
    CARD_VERSION,
    Alert,
    AlertCode,
    AppointmentOut,
    Balance,
    Caller,
    Card,
    CardDetails,
    CardTop,
    InvoiceOut,
    LastCall,
    LikelyReason,
    PetOut,
    Priority,
    RecentMessage,
    StaffNoteOut,
)

MAX_RECENT_MESSAGES = 3
MAX_MESSAGE_LENGTH = 500


def build_card(
    records: CallerRecords,
    now: datetime,
    *,
    procedure_words: tuple[str, ...],
    reason: LikelyReason | None = None,
    flagged: frozenset[str] = frozenset(),
) -> Card:
    """Build the card of a number as it is at `now`.

    `now` carries the clinic's zone, and every time on the card is given in it.
    `flagged` holds the ids of the messages that seem to give instructions.
    """
    pets = {pet.id: pet for pet in records.pets}
    # The records go back ninety days, for the model. The card reads thirty (D13).
    messages = recent_messages(records.messages, now)
    clients = _most_recent_writer_first(records.clients, messages)
    procedures = recent_procedures(records.appointments, now, procedure_words)
    living = [pet for pet in records.pets if pet.status == PetStatus.ACTIVE]

    alerts = [
        *_waiting_messages(clients, messages, now),
        *_cancelled_visits(records.appointments, pets, now),
        *(_procedure_alert(visit, pets[visit.pet_id], now) for visit in procedures),
    ]
    return Card(
        card_version=CARD_VERSION,
        phone=records.phone,
        priority=_priority(procedures, now),
        top=CardTop(
            who=[_caller(client, records.pets) for client in clients],
            unknown_caller=not clients,
            ask_which_pet=len(clients) > 1 and len(living) > 1,
            likely_reason=reason,
            next_appointment=_next_appointment(records.appointments, now),
        ),
        details=CardDetails(
            alerts=alerts,
            last_call=_last_call(records, now),
            appointments=[
                _appointment(visit, now) for visit in shown_appointments(records.appointments, now)
            ],
            staff_notes=[
                StaffNoteOut(id=note.id, client_id=note.client_id, text=note.body)
                for note in records.notes
            ],
            balance=[_balance(client, records) for client in clients],
            recent_messages=[
                _recent_message(message, now, flagged)
                for message in client_messages(messages)[:MAX_RECENT_MESSAGES]
            ],
        ),
    )


# --- Line 1 ----------------------------------------------------------------------------------


def _most_recent_writer_first(
    clients: Sequence[Client], messages: Sequence[Message]
) -> list[Client]:
    """On a shared number, the client who wrote last comes first. It is only a hint."""
    last_wrote: dict[str, datetime] = {}
    for message in client_messages(messages):
        last_wrote.setdefault(message.client_id, message.sent_at)
    wrote = sorted(
        (client for client in clients if client.id in last_wrote),
        key=lambda client: last_wrote[client.id],
        reverse=True,
    )
    silent = sorted(
        (client for client in clients if client.id not in last_wrote),
        key=lambda client: client.name,
    )
    return [*wrote, *silent]


def _caller(client: Client, pets: Sequence[Pet]) -> Caller:
    own = sorted((pet for pet in pets if pet.client_id == client.id), key=lambda pet: pet.name)
    return Caller(
        client_id=client.id,
        name=client.name,
        pets=[
            PetOut(
                id=pet.id,
                name=pet.name,
                species=pet.species,
                status=PetStatus(pet.status),
                status_date=pet.status_date,
            )
            for pet in own
        ],
    )


# --- Line 3 and the appointments -------------------------------------------------------------


def _next_appointment(appointments: Sequence[Appointment], now: datetime) -> AppointmentOut | None:
    ahead = [
        visit
        for visit in appointments
        if visit.status == AppointmentStatus.SCHEDULED and visit.scheduled_at > now
    ]
    if not ahead:
        return None
    return _appointment(min(ahead, key=lambda visit: visit.scheduled_at), now)


def _appointment(visit: Appointment, now: datetime) -> AppointmentOut:
    return AppointmentOut(
        id=visit.id,
        pet_id=visit.pet_id,
        at=local(visit.scheduled_at, now),
        reason=visit.reason,
        status=AppointmentStatus(visit.status),
        cancelled_at=local(visit.cancelled_at, now) if visit.cancelled_at else None,
        cancelled_by=visit.cancelled_by,
    )


# --- Alerts and priority ---------------------------------------------------------------------


def _waiting_messages(
    clients: Sequence[Client], messages: Sequence[Message], now: datetime
) -> list[Alert]:
    """An alert for each client whose latest message has no reply from a person."""
    alerts = []
    for client in clients:
        latest = waiting_message(
            [message for message in messages if message.client_id == client.id]
        )
        if latest is None:
            continue
        sent = day(local(latest.sent_at, now))
        alerts.append(
            Alert(
                code=AlertCode.MESSAGE_WAITING,
                text=f"{client.name}'s message of {sent} has no reply yet.",
                evidence=[latest.id],
            )
        )
    return alerts


def _cancelled_visits(
    appointments: Sequence[Appointment], pets: dict[str, Pet], now: datetime
) -> list[Alert]:
    alerts = []
    for visit in sorted(appointments, key=lambda visit: visit.scheduled_at):
        if not cancelled_recently(visit, now):
            continue
        when = local(visit.scheduled_at, now)
        text = (
            f"{pets[visit.pet_id].name}'s visit of {day(when)} at {when:%H:%M} "
            f"({visit.reason}) was cancelled"
        )
        if visit.cancelled_at:
            text += f" on {day(local(visit.cancelled_at, now))}"
        if visit.cancelled_by:
            text += f" by {visit.cancelled_by.replace('_', ' ')}"
        alerts.append(
            Alert(code=AlertCode.APPOINTMENT_CANCELLED, text=f"{text}.", evidence=[visit.id])
        )
    return alerts


def _procedure_alert(visit: Appointment, pet: Pet, now: datetime) -> Alert:
    when = day(local(visit.scheduled_at, now))
    return Alert(
        code=AlertCode.RECENT_PROCEDURE,
        text=f"{pet.name} had a procedure on {when}: {visit.reason}.",
        evidence=[visit.id],
    )


def _priority(procedures: Sequence[Appointment], now: datetime) -> Priority:
    if not procedures:
        return Priority(level="normal", reason=None, evidence=[])
    latest = procedures[0]
    return Priority(
        level="high",
        reason=f"{latest.reason}, {day(local(latest.scheduled_at, now))}",
        evidence=[visit.id for visit in procedures],
    )


# --- The rest of the details -----------------------------------------------------------------


def _last_call(records: CallerRecords, now: datetime) -> LastCall | None:
    call = records.last_note
    if call is None or call.note is None:
        return None
    return LastCall(call_id=call.id, at=local(call.received_at, now), note=call.note)


def _balance(client: Client, records: CallerRecords) -> Balance:
    unpaid = sorted(
        (invoice for invoice in records.unpaid_invoices if invoice.client_id == client.id),
        key=lambda invoice: invoice.issued,
    )
    return Balance(
        client_id=client.id,
        owed_cents=sum(invoice.total_cents - invoice.paid_cents for invoice in unpaid),
        unpaid_invoices=[
            InvoiceOut(
                id=invoice.id,
                issued=invoice.issued,
                total_cents=invoice.total_cents,
                paid_cents=invoice.paid_cents,
            )
            for invoice in unpaid
        ],
    )


def _recent_message(message: Message, now: datetime, flagged: frozenset[str]) -> RecentMessage:
    return RecentMessage(
        id=message.id,
        client_id=message.client_id,
        sent_at=local(message.sent_at, now),
        text=cut(message.body, MAX_MESSAGE_LENGTH),
        flagged=message.id in flagged,
    )
