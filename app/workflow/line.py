"""The line of the card, as the workflow passes it from step to step."""

from dataclasses import dataclass
from typing import Literal

from app.workflow.intents import Intent


@dataclass(frozen=True)
class Line:
    intent: Intent
    text: str
    # Who wrote the text: the model, or code for an intent with a fixed line.
    source: Literal["model", "code"]
    # The ids of the events of the timeline the line relies on.
    evidence: tuple[str, ...]


class Refused(Exception):
    """The model's answer failed a check. The card gets no line, and the status `invalid`."""
