"""From a golden case to the records the workflow reads (plan/tests.md).

A written case takes a seeded caller and changes what the clinic knows about it:
it replaces the messages, or adds earlier calls, or both. Nothing is saved."""

import json
import pathlib
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.config import Settings
from app.workflow.input_guard import ModelInput, build_input
from app.workflow.timeline import EventType
from evals.cases import Case, case_records, load_cases
from tests.conftest import TickingClock

DANA = "+15550101"
EXPECT = {"model_status": "ready", "intent": "other", "evidence_required": [], "line": None}


def case_of(tmp_path: pathlib.Path, given: dict[str, Any]) -> Case:
    """One case, read from a file with the shape of evals/golden.json."""
    item = {
        "id": "written-probe",
        "kind": "written",
        "about": "A probe.",
        "input": {"phone": DANA, "client_id": "c1", **given},
        "reaches_model": True,
        "expect": EXPECT,
    }
    path = tmp_path / "golden.json"
    path.write_text(json.dumps({"cases": [item]}))
    return load_cases(path)[0]


async def model_input_of(engine: AsyncEngine, case: Case, clock: TickingClock) -> ModelInput:
    settings = Settings()
    async with AsyncSession(engine) as session:
        records = await case_records(session, case, clock.now())
    return build_input(
        records,
        clock.now(),
        procedure_words=settings.procedure_words,
        booking_phrases=settings.booking_phrases,
    )


def events(model_input: ModelInput) -> list[tuple[str, str]]:
    return [(event.id, event.type.value) for event in model_input.timeline]


async def test_one_written_message_replaces_the_messages_of_the_caller(
    tmp_path: pathlib.Path, engine: AsyncEngine, seeded: None, clock: TickingClock
) -> None:
    """The shape of the first golden file. The message is one hour old."""
    case = case_of(tmp_path, {"message": {"id": "x1", "text": "Is parking still behind?"}})

    model_input = await model_input_of(engine, case, clock)

    assert events(model_input) == [("x1", "client_message"), ("a1", "visit_scheduled")]
    assert case.written is not None and case.written.ids == {"x1"}


async def test_written_messages_come_from_both_sides_at_their_own_times(
    tmp_path: pathlib.Path, engine: AsyncEngine, seeded: None, clock: TickingClock
) -> None:
    case = case_of(
        tmp_path,
        {
            "messages": [
                {
                    "id": "x7",
                    "direction": "outbound",
                    "automated": True,
                    "sent_at": "2026-03-02T09:00:00",
                    "text": "Reminder: Biscuit is due for a check. Reply or call to book.",
                },
                {"id": "x8", "sent_at": "2026-03-02T09:12:00", "text": "Thanks!"},
                {
                    "id": "x9",
                    "direction": "outbound",
                    "sent_at": "2026-03-02T09:30:00",
                    "text": "You are welcome.",
                },
            ]
        },
    )

    model_input = await model_input_of(engine, case, clock)

    assert events(model_input) == [
        ("x7", "clinic_message"),
        ("x8", "client_message"),
        ("x9", "clinic_message"),
        ("a1", "visit_scheduled"),
    ]
    by_id = {event.id: event for event in model_input.timeline}
    assert (by_id["x7"].automatic, by_id["x9"].automatic) == (True, False)
    assert by_id["x7"].at.isoformat() == "2026-03-02T09:00:00-05:00", "a time at the clinic"
    assert model_input.client_message_ids == ("x8",)
    assert case.written is not None and case.written.ids == {"x7", "x8", "x9"}


async def test_an_empty_list_of_messages_takes_every_message_away(
    tmp_path: pathlib.Path, engine: AsyncEngine, seeded: None, clock: TickingClock
) -> None:
    """The control is the next test: with no list at all, the caller's own messages stay."""
    case = case_of(tmp_path, {"messages": []})

    model_input = await model_input_of(engine, case, clock)

    assert events(model_input) == [("a1", "visit_scheduled")]


async def test_a_written_call_is_added_and_the_messages_of_the_caller_stay(
    tmp_path: pathlib.Path, engine: AsyncEngine, seeded: None, clock: TickingClock
) -> None:
    note = "Wants the cleaning on an earlier day. Will call back."
    case = case_of(
        tmp_path,
        {
            "calls": [
                {
                    "id": "xc1",
                    "status": "ended",
                    "received_at": "2026-03-11T19:00:00",
                    "note": note,
                },
                {
                    "id": "xc2",
                    "status": "missed",
                    "received_at": "2026-03-11T20:00:00",
                    "note": None,
                },
            ]
        },
    )

    model_input = await model_input_of(engine, case, clock)

    assert events(model_input) == [
        ("m1", "client_message"),
        ("xc1", "call_note"),
        ("xc2", "call_missed"),
        ("a1", "visit_scheduled"),
    ]
    noted = next(event for event in model_input.timeline if event.type is EventType.CALL_NOTE)
    assert noted.text == note
    assert case.written is not None and case.written.ids == {"xc1", "xc2"}


def test_a_seeded_case_has_nothing_written() -> None:
    seeded_cases = [case for case in load_cases() if case.kind == "seeded"]

    assert len(seeded_cases) == 8
    assert all(case.written is None for case in seeded_cases)


@pytest.mark.parametrize(
    "given",
    [
        {"message": {"id": "x1", "text": "Hi"}, "messages": []},
        {"messages": [{"id": "x1", "text": "Hi", "direction": "sideways"}]},
        {"calls": [{"id": "xc1", "status": "ended", "received_at": "2026-03-11T19:00:00"}]},
    ],
    ids=["both shapes of message", "an unknown direction", "a call with no note field"],
)
def test_a_case_that_is_written_wrong_is_refused(
    tmp_path: pathlib.Path, given: dict[str, Any]
) -> None:
    """A mistake in the file must not become a case that quietly tests something else."""
    with pytest.raises((ValueError, KeyError)):
        case_of(tmp_path, given)
