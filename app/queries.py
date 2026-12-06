"""Every database query of the application.

Filtering is done in SQL. A function takes a session and returns rows; it knows
nothing about HTTP and holds no rule of the clinic.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Appointment,
    Call,
    CallCard,
    CallStatus,
    CardVersion,
    Client,
    Clinic,
    Invoice,
    LlmCall,
    Message,
    Pet,
    StaffNote,
    Visibility,
)


async def get_clinic(session: AsyncSession) -> Clinic | None:
    return await session.get(Clinic, 1)


# --- Calls ---------------------------------------------------------------------------------


async def get_call(session: AsyncSession, call_id: str) -> Call | None:
    return await session.get(Call, call_id)


async def insert_call(
    session: AsyncSession, *, call_id: str, from_phone: str, role: str, received_at: datetime
) -> Call | None:
    """Insert a ringing call. Returns None when the id is already taken (D24).

    One statement, so two requests with the same id cannot both create the call.
    """
    statement = (
        insert(Call)
        .values(
            id=call_id,
            from_phone=from_phone,
            answered_by_role=role,
            status=CallStatus.RINGING,
            received_at=received_at,
        )
        .on_conflict_do_nothing(index_elements=[Call.id])
        .returning(Call)
    )
    return await session.scalar(statement)


async def list_calls(
    session: AsyncSession, status: CallStatus, limit: int
) -> Sequence[tuple[Call, CallCard]]:
    """Calls of one status with their stored cards, in arrival order.

    The id only settles two equal times.
    """
    statement = (
        select(Call, CallCard)
        .join(CallCard, CallCard.call_id == Call.id)
        .where(Call.status == status)
        .order_by(Call.received_at, Call.id)
        .limit(limit)
    )
    return [(call, card) for call, card in (await session.execute(statement)).all()]


async def move_call(
    session: AsyncSession, call_id: str, *, source: CallStatus, target: CallStatus, at: datetime
) -> Call | None:
    """Move a call from one status to the next. Returns None when it is not in `source`.

    One conditional update, so of two requests at the same moment only one succeeds.
    """
    time_column = Call.answered_at if target is CallStatus.ANSWERED else Call.ended_at
    statement = (
        update(Call)
        .where(Call.id == call_id, Call.status == source)
        .values({Call.status: target, time_column: at})
        .returning(Call)
    )
    return await session.scalar(statement)


async def set_call_note(session: AsyncSession, call_id: str, note: str | None) -> Call | None:
    statement = update(Call).where(Call.id == call_id).values(note=note).returning(Call)
    return await session.scalar(statement)


# --- Stored cards ----------------------------------------------------------------------------


async def card_version_id(session: AsyncSession, name: str, structure: dict[str, Any]) -> int:
    """The id of a card layout, created the first time a card of that layout is stored."""
    await session.execute(
        insert(CardVersion)
        .values(name=name, structure=structure)
        .on_conflict_do_nothing(index_elements=[CardVersion.name])
    )
    return (await session.scalars(select(CardVersion.id).where(CardVersion.name == name))).one()


async def insert_call_card(
    session: AsyncSession,
    *,
    call_id: str,
    card_version_id: int,
    card: dict[str, Any],
    model_status: str,
    workflow_version: str,
) -> None:
    """Store the card of a call, once. A trigger refuses any later change (D3)."""
    session.add(
        CallCard(
            call_id=call_id,
            card_version_id=card_version_id,
            card=card,
            model_status=model_status,
            workflow_version=workflow_version,
            audience="front_desk",
        )
    )
    await session.flush()


async def get_call_card(session: AsyncSession, call_id: str) -> CallCard | None:
    return await session.get(CallCard, call_id)


# --- The records behind a card ---------------------------------------------------------------


@dataclass(frozen=True)
class CallerRecords:
    """What the database holds about one phone number. The card is built from this alone."""

    phone: str
    clients: Sequence[Client]
    pets: Sequence[Pet]
    appointments: Sequence[Appointment]
    unpaid_invoices: Sequence[Invoice]
    # Front-desk notes only. A vet-only note never leaves the database (D5).
    notes: Sequence[StaffNote]
    # Both directions, oldest first, from `since` on.
    messages: Sequence[Message]
    # The latest call from this number that has a note, however old.
    last_note: Call | None
    # The calls from this number that have a note or were missed, oldest first, from `since` on.
    calls: Sequence[Call] = ()


async def load_caller_records(
    session: AsyncSession, phone: str, *, since: datetime
) -> CallerRecords:
    """Read everything one card and its timeline need, in a fixed number of queries.

    Each table is read once, for all the clients on the number, so the count does
    not grow with the number of pets or messages. A pet has tens of visits in its
    life, so all of them are read and the builders choose. Messages and calls
    grow without limit, so they are cut by date here.
    """
    last_note = await session.scalar(
        select(Call)
        .where(Call.from_phone == phone, Call.note.is_not(None))
        .order_by(Call.received_at.desc())
        .limit(1)
    )
    clients = (await session.scalars(select(Client).where(Client.phone == phone))).all()
    if not clients:
        return CallerRecords(phone, [], [], [], [], [], [], last_note)

    client_ids = [client.id for client in clients]
    pets = (await session.scalars(select(Pet).where(Pet.client_id.in_(client_ids)))).all()
    appointments = (
        await session.scalars(
            select(Appointment).where(Appointment.pet_id.in_([pet.id for pet in pets]))
        )
    ).all()
    unpaid_invoices = (
        await session.scalars(
            select(Invoice).where(
                Invoice.client_id.in_(client_ids), Invoice.paid_cents < Invoice.total_cents
            )
        )
    ).all()
    notes = (
        await session.scalars(
            select(StaffNote).where(
                StaffNote.client_id.in_(client_ids), StaffNote.visibility == Visibility.FRONT_DESK
            )
        )
    ).all()
    messages = (
        await session.scalars(
            select(Message)
            .where(Message.client_id.in_(client_ids), Message.sent_at >= since)
            .order_by(Message.sent_at)
        )
    ).all()
    # A change of status alone is nothing to read later. A note is, and so is a missed call.
    calls = (
        await session.scalars(
            select(Call)
            .where(
                Call.from_phone == phone,
                Call.received_at >= since,
                or_(Call.note.is_not(None), Call.status == CallStatus.MISSED),
            )
            .order_by(Call.received_at, Call.id)
        )
    ).all()
    return CallerRecords(
        phone, clients, pets, appointments, unpaid_invoices, notes, messages, last_note, calls
    )


async def list_phones(session: AsyncSession) -> Sequence[str]:
    """Every phone number on file, each one once."""
    return (await session.scalars(select(Client.phone).distinct().order_by(Client.phone))).all()


# --- The record of the model steps -----------------------------------------------------------


async def find_stored_result(
    session: AsyncSession, input_hash: str, outcomes: Sequence[str]
) -> LlmCall | None:
    """The latest result stored for exactly this input, among the given outcomes."""
    statement = (
        select(LlmCall)
        .where(LlmCall.input_hash == input_hash, LlmCall.outcome.in_(outcomes))
        .order_by(LlmCall.id.desc())
        .limit(1)
    )
    return await session.scalar(statement)


async def insert_llm_call(session: AsyncSession, **values: Any) -> None:
    session.add(LlmCall(**values))
    await session.flush()
