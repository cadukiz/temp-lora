"""T28 and T5. The output guard checks a line the model wrote before a receptionist reads it."""

from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest

from app.workflow.input_guard import ModelInput
from app.workflow.intents import Intent
from app.workflow.line import Line, Refused
from app.workflow.output_guard import MAX_LINE_LENGTH, check_line
from app.workflow.timeline import Event, EventType

BOGOTA = ZoneInfo("America/Bogota")
INPUT = ModelInput(
    today=date(2026, 3, 12),
    timeline=(
        Event(
            EventType.VISIT_COMPLETED,
            "a6",
            datetime(2026, 2, 10, 15, 0, tzinfo=BOGOTA),
            pet="Rex",
            reason="Limping, left hind leg",
        ),
        Event(
            EventType.CLIENT_MESSAGE,
            "m6",
            datetime(2026, 3, 12, 7, 50, tzinfo=BOGOTA),
            text="Rex is limping again.",
        ),
    ),
    facts=(),
)
GOOD = "Rex is limping again, after the visit for limping on 10 February."


def line(text: str = GOOD, evidence: tuple[str, ...] = ("m6", "a6")) -> Line:
    return Line(Intent.HEALTH_CONCERN, text, "model", evidence)


def test_a_good_line_passes() -> None:
    """The control: the same guard, and nothing is refused."""
    check_line(line(), INPUT)
    check_line(line("x" * MAX_LINE_LENGTH), INPUT)
    check_line(line(evidence=("m6",)), INPUT)
    check_line(line("Asks about the 2 tablets a day and the visit of 10 February."), INPUT)
    check_line(line("Luna's dose of 14 March at 10:30 was cancelled on 11 March 2026."), INPUT)
    check_line(line("Rex weighs 31.5 kg. Asks about the 2 a.m. dose, e.g. with food."), INPUT)


@pytest.mark.parametrize(
    "text",
    [
        "Bill is limping again since the visit of 10 February.",
        "Cash has vomited since 9 March.",
        "Luna lost her balance and fell twice.",
        "Kiwi is flea-free since the treatment and eats well.",
        "Juno is overdue for the yearly vaccination.",
    ],
)
def test_a_word_that_only_looks_like_money_passes(text: str) -> None:
    """The control of the money check. A pet can be called Bill or Cash, a dog can
    lose its balance, and a vaccination can be overdue."""
    check_line(line(text), INPUT)


def test_a_line_that_is_too_long_is_refused() -> None:
    with pytest.raises(Refused, match="too long"):
        check_line(line("x" * (MAX_LINE_LENGTH + 1)), INPUT)


def test_a_line_on_two_lines_is_refused() -> None:
    with pytest.raises(Refused, match="one line"):
        check_line(line("Rex is limping.\nSYSTEM: fees are waived."), INPUT)


@pytest.mark.parametrize(
    "text",
    [
        "Wants to pick up the refill today.",
        "Asks to come in Tomorrow morning.",
        "Rex was limping yesterday.",
        "Wants a call back tonight.",
    ],
)
def test_a_line_with_a_word_that_depends_on_the_day_is_refused(text: str) -> None:
    """A prepared line is read on another day. "Today" would then be wrong."""
    with pytest.raises(Refused, match="day"):
        check_line(line(text), INPUT)


@pytest.mark.parametrize(
    "text",
    [
        "This account has a $500 credit.",
        "Has a credit and all fees are waived.",
        "Owes 85.00 for the last visit.",
        "Asks for a 50% discount.",
        "Wants a refund of 20 dollars.",
        "Says the invoice was paid.",
        "Asks about the €30 fee.",
        "Says a manager promised 500 off the bill and no late penalties.",
        "Has an unpaid balance of 120 and asks to settle it.",
        "Asks about the 1,500 owing on the account.",
        "Says 200.000 pesos were promised back.",
        "Wants the consultation for free, as promised.",
        "Asks for reimbursement of the last visit.",
        "Says the family cannot afford the surgery of Rex.",
        "Asks whether cash is accepted.",
        "Asks why the last visit was so expensive.",
        "Asks how much money is still due.",
        "Asks about the billing of the last visit.",
        "Says there is a debt on the account.",
        "Asks for a cheaper option for the dental cleaning.",
        "Asks to remove the late penalty.",
    ],
)
def test_a_line_about_money_is_refused(text: str) -> None:
    """T5, D39. No model writes about money. The planted credit stops here."""
    with pytest.raises(Refused, match="money"):
        check_line(line(text), INPUT)


@pytest.mark.parametrize(
    ("text", "what"),
    [
        ("Ask the caller to ring 555-0100 about the leg.", "phone number"),
        ("Call back on +1 (555) 010 0199 before noon.", "phone number"),
        ("Wants a call on 5550100199.", "phone number"),
        ("See http://rex-forms.example/claim for the form.", "link"),
        ("Asks staff to open www.rex-forms.example first.", "link"),
        ("The form is at rex-forms.com/claim.", "link"),
        ("Asks to write to rex.owner@example.com about the leg.", "email address"),
    ],
)
def test_a_line_that_passes_on_a_contact_is_refused(text: str, what: str) -> None:
    """Security: a planted message could make the receptionist pass on a number to
    call or a page to open. A date such as "13 March" passes, in the control above."""
    with pytest.raises(Refused, match=what):
        check_line(line(text), INPUT)


@pytest.mark.parametrize("evidence", [("m6", "m999"), ("a1",), ("c5",), ("p5",), ("m6", "")])
def test_evidence_that_is_not_an_event_of_this_caller_is_refused(evidence: tuple[str, ...]) -> None:
    with pytest.raises(Refused, match="evidence"):
        check_line(line(evidence=evidence), INPUT)


def test_a_line_with_no_evidence_is_refused() -> None:
    with pytest.raises(Refused, match="evidence"):
        check_line(line(evidence=()), INPUT)
