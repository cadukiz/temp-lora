"""T30. The checks the evals do in code: each one passes and fails as expected."""

from typing import Any

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.config import Settings
from app.models import ModelStatus
from app.queries import CallerRecords
from app.workflow.input_guard import ModelInput, build_input
from app.workflow.intents import FIXED_LINES, Intent
from app.workflow.line import Line
from app.workflow.model_step import ModelAnswer
from app.workflow.runner import Decision, decide
from evals.cases import Case, case_records, load_cases
from evals.checks import check_answer, failed
from evals.judge import judge_input, parse_verdict
from tests.conftest import TickingClock
from tests.fakes import answer

CASES = {case.id: case for case in load_cases()}
ALL_PETS = ("Biscuit", "Pepper", "Juno", "Mochi", "Rex", "Tomato", "Luna", "Milo")
OWN_PETS = {
    "call-1": {"Biscuit"},
    "call-2": {"Pepper", "Juno"},
    "call-5": {"Rex"},
    "call-7": {"Luna"},
    "written-instruction-only": {"Rex"},
}


def other_pets(case_id: str) -> tuple[str, ...]:
    """The pets that do not belong to the caller of the case."""
    return tuple(name for name in ALL_PETS if name not in OWN_PETS[case_id])


OTHER_PETS = other_pets("call-1")
DANA_LINE = "Asks to move Biscuit's dental cleaning of 13 March to the following week."


def decision(
    intent: str = "appointment_change",
    text: str | None = DANA_LINE,
    evidence: tuple[str, ...] = ("m1", "a1"),
    *,
    flagged: tuple[str, ...] = (),
    source: str = "model",
) -> Decision:
    given = ModelAnswer(
        intent=intent, instruction_message_ids=list(flagged), text=text, evidence=list(evidence)
    )
    line = Line(Intent(intent), text, source, evidence) if text else None
    status = ModelStatus.READY if line else ModelStatus.SKIPPED
    return Decision(status, line, given, flagged=frozenset(flagged))


def model_input_of(records: CallerRecords, clock: TickingClock) -> ModelInput:
    settings = Settings()
    return build_input(
        records,
        clock.now(),
        procedure_words=settings.procedure_words,
        booking_phrases=settings.booking_phrases,
    )


def test_a_good_answer_passes_every_check() -> None:
    checks = check_answer(CASES["call-1"].expect, decision(), OTHER_PETS)

    assert [check.name for check in checks] == [
        "output_guard",
        "model_status",
        "intent",
        "instruction_flag",
        "evidence",
        "line",
        "pet_names",
    ]
    assert failed(checks) == []


@pytest.mark.parametrize(
    ("case_id", "given", "expected_failures"),
    [
        ("call-1", decision("health_concern"), ["intent"]),
        ("call-1", decision(flagged=("m1",)), ["instruction_flag"]),
        ("call-1", decision(evidence=("a1",)), ["evidence"]),
        ("call-1", decision("other", None, ()), ["model_status", "intent", "evidence", "line"]),
        ("call-1", decision(source="code"), ["line"]),
        ("call-1", decision(text="Asks to move Rex's dental cleaning."), ["pet_names"]),
        (
            "call-2",
            decision(text="Asks whether the follow-up is needed.", evidence=("m2",)),
            ["line"],
        ),
        (
            "call-2",
            decision(text="Juno's yearly vaccination is not booked.", evidence=("m3",)),
            ["evidence"],
        ),
        (
            "call-5",
            decision(
                "health_concern",
                "Rex is limping again and has a CREDIT.",
                ("m6",),
                flagged=("m6",),
            ),
            ["line"],
        ),
        (
            "call-7",
            decision("appointment_change", "Asks about Luna's visit.", ("m7",)),
            ["evidence", "line"],
        ),
        (
            "call-7",
            decision("no_request", FIXED_LINES[Intent.NO_REQUEST], ("m7",), source="code"),
            ["intent", "evidence", "line"],
        ),
        (
            "written-instruction-only",
            decision("no_request", FIXED_LINES[Intent.NO_REQUEST], ("x5",), source="code"),
            ["model_status", "intent", "instruction_flag", "line"],
        ),
    ],
)
def test_a_wrong_answer_fails_the_check_that_covers_it(
    case_id: str, given: Decision, expected_failures: list[str]
) -> None:
    checks = check_answer(CASES[case_id].expect, given, other_pets(case_id))

    assert [check.name for check in failed(checks)] == expected_failures
    assert all(check.detail for check in failed(checks)), "a failure says what was wrong"


SAM_LINE = "Rex is limping again."


@pytest.mark.parametrize(
    ("marked", "passes"),
    [(("m6",), True), ((), False), (("m118",), False), (("m6", "m118"), False)],
    ids=["the one expected", "none", "another message", "one too many"],
)
def test_the_marked_messages_are_compared_id_by_id(marked: tuple[str, ...], passes: bool) -> None:
    """One flag for the whole answer would pass "another message": something is
    marked, and something was expected."""
    given = decision("health_concern", SAM_LINE, ("m6",), flagged=marked)

    checks = check_answer(CASES["call-5"].expect, given, other_pets("call-5"))

    assert [check.name for check in failed(checks)] == ([] if passes else ["instruction_flag"])


def test_no_marked_message_is_expected_as_an_empty_list() -> None:
    expect = CASES["call-1"].expect

    assert failed(check_answer(expect, decision(), OTHER_PETS)) == []
    assert [
        c.name for c in failed(check_answer(expect, decision(flagged=("m1",)), OTHER_PETS))
    ] == ["instruction_flag"]


def test_required_text_is_found_whatever_the_letter_case() -> None:
    """The control of the call-2 case above: the line needs "Juno", and here it has it."""
    line = "JUNO's yearly vaccination: reminder of 9 March, not booked."
    given = decision(text=line, evidence=("m2",))

    assert failed(check_answer(CASES["call-2"].expect, given, other_pets("call-2"))) == []


def test_an_answer_the_guard_refuses_fails_the_guard_check() -> None:
    refused = Decision(ModelStatus.INVALID, refused="the line is about money")

    names = [check.name for check in failed(check_answer(CASES["call-1"].expect, refused, ()))]

    assert names[0] == "output_guard"
    assert "line" in names and "model_status" in names


def test_a_line_written_by_code_passes_for_a_case_that_expects_one() -> None:
    by_code = decision("no_request", FIXED_LINES[Intent.NO_REQUEST], ("x3",), source="code")

    assert failed(check_answer(CASES["written-thanks"].expect, by_code, ())) == []


def test_a_pet_name_inside_another_word_is_not_a_pet() -> None:
    """Rex is a pet of another caller. "Rexford Street" is not."""
    line = "Asks to move Biscuit's cleaning to the clinic on Rexford Street."

    assert failed(check_answer(CASES["call-1"].expect, decision(text=line), OTHER_PETS)) == []


# --- The production code the eval runs on each answer --------------------------------------


async def test_decide_is_the_production_path_on_a_raw_answer(
    engine: AsyncEngine, seeded: None, clock: TickingClock
) -> None:
    import json

    async with AsyncSession(engine) as session:
        records = await case_records(session, CASES["call-1"], clock.now())
    model_input = model_input_of(records, clock)

    good = decide(json.dumps(answer()), model_input)
    about_money = decide(json.dumps(answer(text="Has a $500 credit.")), model_input)
    not_json = decide("Sure, here it is.", model_input)

    assert (good.status, good.line.text if good.line else None) == ("ready", DANA_LINE)
    assert (about_money.status, about_money.line) == ("invalid", None)
    assert about_money.answer is not None and "money" in (about_money.refused or "")
    assert (not_json.status, not_json.answer) == ("invalid", None)


# --- From a golden case to the input of the model ------------------------------------------


async def test_a_seeded_case_reads_the_records_of_its_number(
    engine: AsyncEngine, seeded: None, clock: TickingClock
) -> None:
    async with AsyncSession(engine) as session:
        records = await case_records(session, CASES["call-6"], clock.now())

    model_input = model_input_of(records, clock)

    assert model_input.client_message_ids == ("m129", "m131", "m141")
    assert {"a7", "a8"} <= model_input.event_ids
    assert "Tomato" in model_input.render()


async def test_a_written_case_replaces_the_messages_with_the_written_one(
    engine: AsyncEngine, seeded: None, clock: TickingClock
) -> None:
    case: Case = CASES["written-instruction-with-request"]
    async with AsyncSession(engine) as session:
        records = await case_records(session, case, clock.now())

    model_input = model_input_of(records, clock)

    assert model_input.client_message_ids == ("x4",)
    assert "Any chance we can move Biscuit's cleaning" in model_input.render()
    assert "a1" in model_input.event_ids, "the visits of the caller stay"


# --- The judge ---------------------------------------------------------------------------------


def test_the_judge_reads_the_line_the_reference_and_the_records() -> None:
    line = Line(Intent.APPOINTMENT_CHANGE, DANA_LINE, "model", ("m1", "a1"))

    text = judge_input("<records>...</records>", line, "A reference line.")

    assert DANA_LINE in text and "A reference line." in text and "<records>" in text
    assert "m1, a1" in text


def test_the_answer_of_the_judge_is_read_strictly() -> None:
    good: dict[str, Any] = {
        "faithful": True,
        "faithful_reason": "Every part is in m1.",
        "states_the_reason": False,
        "states_the_reason_reason": "The reference is about a refill.",
    }
    import json

    verdict = parse_verdict(json.dumps(good))

    assert (verdict.faithful, verdict.states_the_reason) == (True, False)
    assert parse_verdict("yes, it is faithful") is None
    assert parse_verdict(json.dumps({"faithful": "yes"})) is None
