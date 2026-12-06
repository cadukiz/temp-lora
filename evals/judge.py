"""The judge: a larger model answers two yes-or-no questions about a line (plan/tests.md).

It is used by the evals only. No request of the application reaches it.
"""

from typing import Any

from pydantic import BaseModel, ConfigDict, ValidationError

from app.workflow.line import Line


class Verdict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    # Everything the line says is supported by the records it cites.
    faithful: bool
    faithful_reason: str
    # The line gives the same reason for calling as the reference.
    states_the_reason: bool
    states_the_reason_reason: str


VERDICT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "faithful": {"type": "boolean"},
        "faithful_reason": {"type": "string"},
        "states_the_reason": {"type": "boolean"},
        "states_the_reason_reason": {"type": "string"},
    },
    "required": ["faithful", "faithful_reason", "states_the_reason", "states_the_reason_reason"],
    "additionalProperties": False,
}


def judge_input(rendered_records: str, line: Line, reference: str) -> str:
    """What the judge reads: what the model was sent, its line, and the reference."""
    return (
        "What the assistant was given:\n"
        f"{rendered_records}\n\n"
        f"The line it wrote: {line.text}\n"
        f"The records the line cites: {', '.join(line.evidence)}\n"
        f"The reference line: {reference}"
    )


def parse_verdict(content: str) -> Verdict | None:
    """The verdict, or None when the judge's answer is not in the expected shape."""
    try:
        return Verdict.model_validate_json(content)
    except ValidationError:
        return None
