"""The card: what the receptionist sees when the phone rings (plan/card.md).

The top is read in two seconds. The details sit below it and are read during the call.
"""

from datetime import date, datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field

from app.models import AppointmentStatus, PetStatus
from app.schemas.calls import Phone
from app.workflow.intents import Intent

# The layout version of the card. A change of layout gets a new name (D22).
CARD_VERSION = "v1"


class PetOut(BaseModel):
    id: str = Field(examples=["p6"])
    name: str = Field(examples=["Tomato"])
    species: str = Field(examples=["cat"])
    status: PetStatus = Field(description="Whether the pet is alive, from its record.")
    status_date: date | None = Field(description="The date the pet died, when it did.")


class Caller(BaseModel):
    client_id: str = Field(examples=["c6"])
    name: str = Field(examples=["Leona Varga"])
    pets: list[PetOut]


class LikelyReason(BaseModel):
    """Why the caller is probably calling. The only part of the card a model writes."""

    intent: Intent
    text: str
    source: Literal["model", "code"] = Field(
        description="Who wrote the line: the model, or code for an intent with a fixed line."
    )
    evidence: list[str] = Field(
        description="The ids of the records the line relies on.", examples=[["m141", "a7"]]
    )


class AppointmentOut(BaseModel):
    id: str = Field(examples=["a8"])
    pet_id: str
    at: datetime
    reason: str
    status: AppointmentStatus
    cancelled_at: datetime | None
    cancelled_by: str | None


class AlertCode(StrEnum):
    MESSAGE_WAITING = "message_waiting"
    APPOINTMENT_CANCELLED = "appointment_cancelled"
    RECENT_PROCEDURE = "recent_procedure"


class Alert(BaseModel):
    """A warning written by code, from facts in the database."""

    code: AlertCode
    text: str
    evidence: list[str]


class LastCall(BaseModel):
    """The latest note left on an earlier call from this number."""

    call_id: str
    at: datetime = Field(description="When that call came in.")
    note: str


class StaffNoteOut(BaseModel):
    """A front-desk note, word for word."""

    id: str
    client_id: str
    text: str


class InvoiceOut(BaseModel):
    id: str
    issued: date
    total_cents: int
    paid_cents: int


class Balance(BaseModel):
    """What one client owes, computed from the invoices."""

    client_id: str
    owed_cents: int
    unpaid_invoices: list[InvoiceOut]


class RecentMessage(BaseModel):
    """A message from the client, shown as the client's own words."""

    id: str
    client_id: str
    sent_at: datetime
    text: str
    flagged: bool = Field(
        description="True when the message seems to give instructions to a system."
    )


class Priority(BaseModel):
    """D41. A flag written by code. It never moves the call in the list."""

    level: Literal["high", "normal"]
    reason: str | None = Field(
        description="The procedure and its date. Null when the level is normal.",
        examples=["Dental extraction (surgery), 6 March"],
    )
    evidence: list[str] = Field(description="The ids of the visits the flag relies on.")


class CardTop(BaseModel):
    """The part read in two seconds: three lines, in this order."""

    who: list[Caller] = Field(
        description="Line 1. Every client on the number, each with their pets."
    )
    unknown_caller: bool = Field(description="True when the number matches no client.")
    ask_which_pet: bool = Field(
        description=(
            "True when several clients share the number and more than one of their "
            "pets is alive. The receptionist asks which pet the call is about."
        )
    )
    likely_reason: LikelyReason | None = Field(
        description="Line 2. Null when the workflow wrote no line: `meta.model_status` says why."
    )
    next_appointment: AppointmentOut | None = Field(
        description="Line 3. The earliest scheduled visit in the future."
    )


class CardDetails(BaseModel):
    alerts: list[Alert]
    last_call: LastCall | None
    appointments: list[AppointmentOut] = Field(
        description=(
            "Scheduled visits, the last completed visit of each pet, and visits cancelled recently."
        )
    )
    staff_notes: list[StaffNoteOut]
    balance: list[Balance]
    recent_messages: list[RecentMessage] = Field(max_length=3)


class Card(BaseModel):
    card_version: str = Field(examples=[CARD_VERSION])
    phone: Phone
    priority: Priority
    top: CardTop
    details: CardDetails
