"""Step 5, the routing: code decides what happens to the line, from the intent."""

from app.workflow.input_guard import ModelInput
from app.workflow.intents import FIXED_LINES, Intent
from app.workflow.line import Line, Refused
from app.workflow.model_step import ModelAnswer


def route(answer: ModelAnswer, model_input: ModelInput) -> Line | None:
    """The line for this answer, or None when the workflow stops with no line.

    - An intent outside the list is refused.
    - `other` writes no line.
    - `no_request` and `billing_question` get a line written by code. Whatever
      the model returned as its text is dropped. The line cites what the model
      cited, less anything that is not an event of this number.
    - For the four other intents the model's line is used, once the output guard
      has checked it.
    """
    try:
        intent = Intent(answer.intent)
    except ValueError:
        raise Refused("the intent is outside the list") from None
    if intent is Intent.OTHER:
        return None
    if intent in FIXED_LINES:
        cited = tuple(id for id in answer.evidence if id in model_input.event_ids)
        return Line(intent, FIXED_LINES[intent], "code", cited)
    text = (answer.text or "").strip()
    if not text:
        raise Refused("no line for an intent that needs one")
    return Line(intent, text, "model", tuple(answer.evidence))
