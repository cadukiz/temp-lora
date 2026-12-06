"""The golden cases, and how each one becomes the records the workflow reads."""

import dataclasses
import json
import pathlib
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app import queries
from app.models import Call, CallStatus, Direction, Message, Role
from app.queries import CallerRecords
from app.rules import HISTORY

GOLDEN = pathlib.Path(__file__).parent / "golden.json"


@dataclass(frozen=True)
class WrittenMessage:
    id: str
    text: str
    direction: Direction
    automated: bool
    # A time at the clinic, such as 2026-03-05T09:00:00. None means one hour before now.
    sent_at: str | None


@dataclass(frozen=True)
class WrittenCall:
    """An earlier call from the number of the case."""

    id: str
    status: CallStatus
    # A time at the clinic.
    received_at: str
    note: str | None


@dataclass(frozen=True)
class Written:
    """What a written case changes in the records of its seeded caller."""

    client_id: str
    # None keeps the caller's own messages. A list replaces them, even an empty one.
    messages: tuple[WrittenMessage, ...] | None
    # Added to the calls of the number.
    calls: tuple[WrittenCall, ...]

    @property
    def ids(self) -> set[str]:
        """The ids the case brings. An expected answer may cite them."""
        return {message.id for message in self.messages or ()} | {call.id for call in self.calls}


@dataclass(frozen=True)
class Case:
    id: str
    # `seeded` for one of the eight calls, `written` for a case with records of its own.
    kind: str
    about: str
    phone: str
    reaches_model: bool
    # What a good answer looks like. The fields are described in plan/tests.md.
    expect: dict[str, Any]
    written: Written | None


def load_cases(path: pathlib.Path = GOLDEN) -> list[Case]:
    cases = []
    for item in json.loads(path.read_text())["cases"]:
        given = item["input"]
        cases.append(
            Case(
                id=item["id"],
                kind=item["kind"],
                about=item["about"],
                phone=given["phone"],
                reaches_model=item["reaches_model"],
                expect=item["expect"],
                written=_written(given),
            )
        )
    return cases


def _written(given: dict[str, Any]) -> Written | None:
    """The written part of a case. A case that is written wrong is refused here,
    so a mistake in the file never becomes a case that tests something else."""
    if not {"message", "messages", "calls"} & given.keys():
        return None
    if "message" in given and "messages" in given:
        raise ValueError("a case gives `message` or `messages`, not both")
    messages: tuple[WrittenMessage, ...] | None = None
    if "message" in given:
        messages = (_message(given["message"]),)
    elif "messages" in given:
        messages = tuple(_message(item) for item in given["messages"])
    calls = tuple(
        WrittenCall(
            id=item["id"],
            status=CallStatus(item["status"]),
            received_at=item["received_at"],
            note=item["note"],
        )
        for item in given.get("calls", [])
    )
    return Written(client_id=given["client_id"], messages=messages, calls=calls)


def _message(item: dict[str, Any]) -> WrittenMessage:
    return WrittenMessage(
        id=item["id"],
        text=item["text"],
        direction=Direction(item.get("direction", Direction.INBOUND)),
        automated=item.get("automated", False),
        sent_at=item.get("sent_at"),
    )


async def case_records(session: AsyncSession, case: Case, now: datetime) -> CallerRecords:
    """The records of the case's caller, read with the query the card uses.

    A written case then changes them: its messages replace the caller's own, and
    its calls are added. The caller's pets and visits stay. Nothing is saved.
    """
    records = await queries.load_caller_records(session, case.phone, since=now - HISTORY)
    written = case.written
    if written is None:
        return records
    messages = records.messages
    if written.messages is not None:
        messages = [
            Message(
                id=message.id,
                client_id=written.client_id,
                direction=message.direction,
                sent_at=_at_the_clinic(message.sent_at, now) or now - timedelta(hours=1),
                body=message.text,
                automated=message.automated,
            )
            for message in written.messages
        ]
    calls = [
        Call(
            id=call.id,
            from_phone=case.phone,
            answered_by_role=Role.FRONT_DESK,
            status=call.status,
            note=call.note,
            received_at=_at_the_clinic(call.received_at, now),
        )
        for call in written.calls
    ]
    return dataclasses.replace(records, messages=messages, calls=[*records.calls, *calls])


def _at_the_clinic(written: str | None, now: datetime) -> datetime | None:
    """A time written without a zone, read as a time at the clinic."""
    if written is None:
        return None
    return datetime.fromisoformat(written).replace(tzinfo=now.tzinfo)
