"""The ORM models: one class per table of plan/database.md.

Each closed list of values is defined once, as an enum. The CHECK constraints,
the request and response models and the OpenAPI schema all come from it.
"""

from datetime import date, datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    MetaData,
    SmallInteger,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

E164 = r"^\+[1-9][0-9]{6,14}$"
NOTE_MAX_LENGTH = 500


class Role(StrEnum):
    FRONT_DESK = "front_desk"
    VET = "vet"


class CallStatus(StrEnum):
    RINGING = "ringing"
    ANSWERED = "answered"
    MISSED = "missed"
    ENDED = "ended"


class PetStatus(StrEnum):
    ACTIVE = "active"
    DECEASED = "deceased"


class AppointmentStatus(StrEnum):
    SCHEDULED = "scheduled"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class Visibility(StrEnum):
    FRONT_DESK = "front_desk"
    VET_ONLY = "vet_only"


class Direction(StrEnum):
    INBOUND = "inbound"
    OUTBOUND = "outbound"


class ModelStatus(StrEnum):
    """What happened with the model workflow for a card (D29)."""

    READY = "ready"
    SKIPPED = "skipped"
    LATE = "late"
    INVALID = "invalid"
    ERROR = "error"
    OFF = "off"


def one_of(column: str, values: type[StrEnum]) -> str:
    """The SQL of a CHECK that limits a column to the values of an enum."""
    return f"{column} IN ({', '.join(repr(v.value) for v in values)})"


class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={
            "pk": "pk_%(table_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
            "uq": "uq_%(table_name)s_%(column_0_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
        }
    )


class Clinic(Base):
    __tablename__ = "clinic"
    __table_args__ = (CheckConstraint("id = 1", name="single_row"),)

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, autoincrement=False)
    name: Mapped[str] = mapped_column(Text)
    timezone: Mapped[str] = mapped_column(Text)
    # The date the example data treats as now. Null means the real clock.
    today: Mapped[date | None] = mapped_column(Date)


class Client(Base):
    __tablename__ = "clients"
    __table_args__ = (
        CheckConstraint(f"phone ~ '{E164}'", name="phone_e164"),
        # Not unique: two clients can share a number (D4).
        Index("ix_clients_phone", "phone"),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    phone: Mapped[str] = mapped_column(Text)
    client_since: Mapped[date] = mapped_column(Date)


class Pet(Base):
    __tablename__ = "pets"
    __table_args__ = (
        CheckConstraint(one_of("status", PetStatus), name="status"),
        CheckConstraint(
            "status <> 'deceased' OR status_date IS NOT NULL", name="deceased_has_date"
        ),
        Index("ix_pets_client_id", "client_id"),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    client_id: Mapped[str] = mapped_column(ForeignKey("clients.id"))
    name: Mapped[str] = mapped_column(Text)
    species: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)
    status_date: Mapped[date | None] = mapped_column(Date)


class Appointment(Base):
    __tablename__ = "appointments"
    __table_args__ = (
        CheckConstraint(one_of("status", AppointmentStatus), name="status"),
        CheckConstraint(
            "(status = 'cancelled') = (cancelled_at IS NOT NULL) "
            "AND (status = 'cancelled' OR cancelled_by IS NULL)",
            name="cancellation",
        ),
        Index("ix_appointments_pet_id_scheduled_at", "pet_id", "scheduled_at"),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    pet_id: Mapped[str] = mapped_column(ForeignKey("pets.id"))
    scheduled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    reason: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_by: Mapped[str | None] = mapped_column(Text)


class Invoice(Base):
    __tablename__ = "invoices"
    __table_args__ = (
        CheckConstraint("paid_cents >= 0 AND paid_cents <= total_cents", name="paid_within_total"),
        Index("ix_invoices_client_id", "client_id"),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    client_id: Mapped[str] = mapped_column(ForeignKey("clients.id"))
    issued: Mapped[date] = mapped_column(Date)
    total_cents: Mapped[int] = mapped_column(Integer)
    paid_cents: Mapped[int] = mapped_column(Integer)


class StaffNote(Base):
    __tablename__ = "staff_notes"
    __table_args__ = (
        CheckConstraint(one_of("visibility", Visibility), name="visibility"),
        Index("ix_staff_notes_client_id", "client_id"),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    client_id: Mapped[str] = mapped_column(ForeignKey("clients.id"))
    visibility: Mapped[str] = mapped_column(Text)
    body: Mapped[str] = mapped_column(Text)


class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (
        CheckConstraint(one_of("direction", Direction), name="direction"),
        Index("ix_messages_client_id_sent_at", "client_id", text("sent_at DESC")),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    client_id: Mapped[str] = mapped_column(ForeignKey("clients.id"))
    direction: Mapped[str] = mapped_column(Text)
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    body: Mapped[str] = mapped_column(Text)
    # Set by the loader for a clinic message that was not written by a person.
    automated: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))


class Call(Base):
    __tablename__ = "calls"
    __table_args__ = (
        CheckConstraint(f"from_phone ~ '{E164}'", name="from_phone_e164"),
        CheckConstraint(one_of("answered_by_role", Role), name="role"),
        CheckConstraint(one_of("status", CallStatus), name="status"),
        # A status and its timestamps always agree.
        CheckConstraint(
            "(status = 'ringing' AND answered_at IS NULL AND ended_at IS NULL) "
            "OR (status = 'answered' AND answered_at IS NOT NULL AND ended_at IS NULL) "
            "OR (status = 'missed' AND answered_at IS NULL AND ended_at IS NOT NULL) "
            "OR (status = 'ended' AND answered_at IS NOT NULL AND ended_at IS NOT NULL)",
            name="status_timestamps",
        ),
        CheckConstraint(f"char_length(note) <= {NOTE_MAX_LENGTH}", name="note_length"),
        Index("ix_calls_from_phone_received_at", "from_phone", text("received_at DESC")),
        # The waiting list. A partial index, so it stays small.
        Index(
            "ix_calls_ringing_received_at",
            "received_at",
            postgresql_where=text("status = 'ringing'"),
        ),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    from_phone: Mapped[str] = mapped_column(Text)
    answered_by_role: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)
    note: Mapped[str | None] = mapped_column(Text)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    answered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CardVersion(Base):
    __tablename__ = "card_versions"

    id: Mapped[int] = mapped_column(Integer, Identity(always=True), primary_key=True)
    name: Mapped[str] = mapped_column(Text, unique=True)
    # The JSON Schema of the card, exported from its typed model.
    structure: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class CallCard(Base):
    """The card as it was shown for a call. A trigger refuses any update (D3)."""

    __tablename__ = "call_cards"
    __table_args__ = (
        CheckConstraint(one_of("model_status", ModelStatus), name="model_status"),
        CheckConstraint("audience = 'front_desk'", name="audience"),
    )

    call_id: Mapped[str] = mapped_column(ForeignKey("calls.id"), primary_key=True)
    card_version_id: Mapped[int] = mapped_column(ForeignKey("card_versions.id"))
    card: Mapped[dict[str, Any]] = mapped_column(JSONB)
    model_status: Mapped[str] = mapped_column(Text)
    workflow_version: Mapped[str] = mapped_column(Text)
    audience: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class LlmCall(Base):
    """One run of the model step. Append-only: the stored results, the metrics and the log."""

    __tablename__ = "llm_calls"
    __table_args__ = (
        CheckConstraint(
            "outcome IN ('ready', 'skipped', 'late', 'invalid', 'error')", name="outcome"
        ),
        Index("ix_llm_calls_input_hash", "input_hash"),
        Index("ix_llm_calls_call_id", "call_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    call_id: Mapped[str | None] = mapped_column(ForeignKey("calls.id"))
    client_id: Mapped[str | None] = mapped_column(ForeignKey("clients.id"))
    step: Mapped[str] = mapped_column(Text)
    input_hash: Mapped[str] = mapped_column(Text)
    model: Mapped[str] = mapped_column(Text)
    workflow_version: Mapped[str] = mapped_column(Text)
    outcome: Mapped[str] = mapped_column(Text)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    # The model's answer as JSON. No prompt text and no input is stored.
    output: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
