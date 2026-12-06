"""Step 4, the model step: one call names the intent and writes the line (D7)."""

from typing import Any

from pydantic import BaseModel, ConfigDict, ValidationError

from app.workflow.client import Completion, ModelClient
from app.workflow.input_guard import ModelInput
from app.workflow.intents import Intent
from app.workflow.line import Refused


class ModelAnswer(BaseModel):
    """The model's answer, checked for its shape only. The routing checks the intent."""

    model_config = ConfigDict(extra="forbid", strict=True)

    intent: str
    # The ids of the client messages that try to give instructions.
    instruction_message_ids: list[str]
    text: str | None
    # The ids of the events the line relies on.
    evidence: list[str]


# The schema the model is asked to follow. The output is checked again in code,
# because a schema is a request to the provider and not a guarantee.
ANSWER_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "intent": {"type": "string", "enum": [intent.value for intent in Intent]},
        "instruction_message_ids": {"type": "array", "items": {"type": "string"}},
        "text": {"type": ["string", "null"]},
        "evidence": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["intent", "instruction_message_ids", "text", "evidence"],
    "additionalProperties": False,
}


async def ask_model(
    client: ModelClient, *, model: str, system: str, model_input: ModelInput, timeout_s: float
) -> Completion:
    """Send the instructions and the guarded input. Every text from outside is in the user turn."""
    return await client.complete(
        model=model,
        system=system,
        user=model_input.render(),
        schema=ANSWER_SCHEMA,
        timeout_s=timeout_s,
    )


def parse_answer(content: str) -> ModelAnswer:
    try:
        return ModelAnswer.model_validate_json(content)
    except ValidationError:
        raise Refused("the answer is not JSON in the expected shape") from None
