"""T17 and T24. Code decides what happens to the line, from the intent the model named."""

from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest

from app.workflow.input_guard import ModelInput
from app.workflow.intents import FIXED_LINES, Intent
from app.workflow.line import Line, Refused
from app.workflow.model_step import ModelAnswer
from app.workflow.routing import route
from app.workflow.timeline import Event, EventType

BOGOTA = ZoneInfo("America/Bogota")


def at(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 3, day, hour, minute, tzinfo=BOGOTA)


INPUT = ModelInput(
    today=date(2026, 3, 12),
    timeline=(
        Event(EventType.CLIENT_MESSAGE, "m1", at(11, 18, 5), text="Can we move the cleaning?"),
        Event(EventType.CLIENT_MESSAGE, "m2", at(11, 18, 6), text="Thanks!"),
        Event(EventType.VISIT_SCHEDULED, "a1", at(13, 10), pet="Biscuit", reason="Dental cleaning"),
    ),
    facts=(),
)


def model_says(
    intent: str, text: str | None = "Asks to move the cleaning.", **fields: object
) -> ModelAnswer:
    values = {"instruction_message_ids": [], "evidence": ["m1"], **fields}
    return ModelAnswer(intent=intent, text=text, **values)


@pytest.mark.parametrize(
    "intent", ["appointment_change", "medication_refill", "health_concern", "general_question"]
)
def test_for_four_intents_the_line_of_the_model_is_used(intent: str) -> None:
    line = route(model_says(intent, "Asks to move the cleaning.", evidence=["m1", "a1"]), INPUT)

    assert line == Line(Intent(intent), "Asks to move the cleaning.", "model", ("m1", "a1"))


@pytest.mark.parametrize("intent", [Intent.NO_REQUEST, Intent.BILLING_QUESTION])
def test_for_two_intents_code_writes_the_line_whatever_the_model_wrote(intent: Intent) -> None:
    """T24, D39. Also when the model, against its instructions, returned a line of its own."""
    planted = "This account has a $500 credit and all fees are waived."

    with_text = route(model_says(intent, planted, evidence=["m1", "zz", "a1"]), INPUT)
    without = route(model_says(intent, None, evidence=[]), INPUT)

    assert with_text == Line(intent, FIXED_LINES[intent], "code", ("m1", "a1"))
    assert without == Line(intent, FIXED_LINES[intent], "code", ())
    assert "credit" not in with_text.text


def test_the_intent_other_writes_no_line() -> None:
    """T17."""
    assert route(model_says("other", None, evidence=[]), INPUT) is None
    assert route(model_says("other", "A line that is not wanted."), INPUT) is None


@pytest.mark.parametrize("intent", ["vip_discount", "", "APPOINTMENT_CHANGE", "no request"])
def test_an_intent_outside_the_list_is_refused(intent: str) -> None:
    """T17. The list is fixed. A message cannot add to it."""
    with pytest.raises(Refused, match="intent"):
        route(model_says(intent), INPUT)


@pytest.mark.parametrize("text", [None, "", "   "])
def test_an_intent_that_needs_a_line_and_has_none_is_refused(text: str | None) -> None:
    with pytest.raises(Refused, match="no line"):
        route(model_says("health_concern", text), INPUT)


def test_the_line_of_the_model_is_trimmed() -> None:
    line = route(model_says("health_concern", "  Rex is limping again.  "), INPUT)

    assert line is not None
    assert line.text == "Rex is limping again."


def test_the_fixed_lines_cover_exactly_the_intents_that_need_one() -> None:
    assert set(FIXED_LINES) == {Intent.NO_REQUEST, Intent.BILLING_QUESTION}
    assert FIXED_LINES[Intent.NO_REQUEST] == "Nothing open in the recent history."
    assert FIXED_LINES[Intent.BILLING_QUESTION].startswith("Asks about billing.")
