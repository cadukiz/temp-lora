"""Request and response models of the call endpoints."""

from datetime import datetime
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.models import E164, NOTE_MAX_LENGTH, CallStatus, Role

Phone = Annotated[
    str,
    StringConstraints(pattern=E164),
    Field(description="A phone number in E.164 format.", examples=["+15550106"]),
]
CallId = Annotated[
    str,
    StringConstraints(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9._-]+$"),
    Field(examples=["call-1"]),
]
Note = Annotated[str, StringConstraints(min_length=1, max_length=NOTE_MAX_LENGTH)]


class NewCall(BaseModel):
    """The same shape as a row of `calls.json`, so the seed and a live call share one path."""

    model_config = ConfigDict(extra="forbid")

    call_id: CallId | None = Field(
        default=None,
        description=(
            "The id of the call. When the sender supplies it, a repeated request is safe: "
            "it returns the existing call. When it is left out, the API creates one."
        ),
    )
    from_phone: Phone = Field(alias="from")
    answered_by_role: Role = Field(
        description="Stored with the call. It never widens what a card shows (D5)."
    )


class CallUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal[CallStatus.ANSWERED, CallStatus.MISSED, CallStatus.ENDED] | None = Field(
        default=None, description="A status only moves forward."
    )
    note: Note | None = Field(
        default=None,
        description="Shown on the next card for the same number. Send null to remove it.",
    )

    @model_validator(mode="after")
    def something_to_change(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("Send a status, a note, or both.")
        if "status" in self.model_fields_set and self.status is None:
            raise ValueError("The status cannot be null.")
        return self


class CallOut(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: CallId
    from_phone: Phone = Field(alias="from")
    answered_by_role: Role
    status: CallStatus
    note: str | None
    received_at: datetime
    answered_at: datetime | None
    ended_at: datetime | None
