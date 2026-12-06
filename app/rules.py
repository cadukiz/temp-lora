"""The clinic's rules that both the card and the model's input use.

Pure functions: records and a time go in. This module sits below `app/services`
and `app/workflow`, beside `app/queries.py`, so neither of the two imports the
other for a rule.
"""

from collections.abc import Sequence
from datetime import date, datetime, timedelta

from app.models import Appointment, AppointmentStatus, Direction, Message

# D13. A message, or a cancelled visit, is recent for thirty days. The card reads no further.
RECENT = timedelta(days=30)
# The model reads further back. The records are loaded this far.
HISTORY = timedelta(days=90)
# D41. A procedure flags the call for fourteen days.
PROCEDURE_WINDOW = timedelta(days=14)


def recent_messages(messages: Sequence[Message], now: datetime) -> list[Message]:
    """The messages of the last thirty days. The records hold more, for the model."""
    return [message for message in messages if message.sent_at >= now - RECENT]


def client_messages(messages: Sequence[Message]) -> list[Message]:
    """The messages the clients wrote, newest first."""
    inbound = [message for message in messages if message.direction == Direction.INBOUND]
    return sorted(inbound, key=lambda message: message.sent_at, reverse=True)


def waiting_message(own: Sequence[Message]) -> Message | None:
    """One client's latest message, when no person replied after it.

    Give it the messages of one client. An automatic message, such as a reminder,
    is not a reply. Without this rule a question followed by three reminders
    would look answered.
    """
    written = client_messages(own)
    if not written:
        return None
    latest = written[0]
    answered = any(
        message.direction == Direction.OUTBOUND
        and not message.automated
        and message.sent_at > latest.sent_at
        for message in own
    )
    return None if answered else latest


def shown_appointments(appointments: Sequence[Appointment], now: datetime) -> list[Appointment]:
    """Scheduled visits, the last completed visit of each pet, and recent cancellations."""
    last_completed: dict[str, Appointment] = {}
    for visit in appointments:
        if visit.status != AppointmentStatus.COMPLETED:
            continue
        latest = last_completed.get(visit.pet_id)
        if latest is None or visit.scheduled_at > latest.scheduled_at:
            last_completed[visit.pet_id] = visit
    shown = [
        visit
        for visit in appointments
        if visit.status == AppointmentStatus.SCHEDULED
        or visit in last_completed.values()
        or cancelled_recently(visit, now)
    ]
    return sorted(shown, key=lambda visit: visit.scheduled_at)


def cancelled_recently(visit: Appointment, now: datetime) -> bool:
    """A cancelled visit dated in the future, or in the last thirty days."""
    return visit.status == AppointmentStatus.CANCELLED and visit.scheduled_at >= now - RECENT


def recent_procedures(
    appointments: Sequence[Appointment], now: datetime, words: tuple[str, ...]
) -> list[Appointment]:
    """Completed visits of the last fourteen days whose reason names a procedure.

    Only completed visits are read. A booked "Post-surgery recheck" mentions a
    surgery and is not one. Newest first.
    """
    found = [
        visit
        for visit in appointments
        if visit.status == AppointmentStatus.COMPLETED
        and now - PROCEDURE_WINDOW <= visit.scheduled_at <= now
        and any(word.lower() in visit.reason.lower() for word in words)
    ]
    return sorted(found, key=lambda visit: visit.scheduled_at, reverse=True)


def local(value: datetime, now: datetime) -> datetime:
    """The database returns UTC. Every time shown or sent is in the clinic's zone,
    which `now` carries."""
    return value.astimezone(now.tzinfo)


def day(when: date) -> str:
    """A day as the receptionist reads it, such as "9 March". Give it a day, or a
    time that is already in the clinic's zone."""
    return f"{when.day} {when:%B}"


def cut(text: str, limit: int) -> str:
    """At most `limit` characters. A text that was cut ends with an ellipsis."""
    return text if len(text) <= limit else text[: limit - 1] + "…"
