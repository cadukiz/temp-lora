"""A fake model for the tests. No test calls a real model or touches the network."""

import asyncio
import json
from typing import Any

from app.workflow.client import Completion


class FakeModel:
    """Answers what the test chose, and keeps every request it received."""

    def __init__(
        self,
        answer: dict[str, Any] | str | None = None,
        *,
        delay: float = 0.0,
        error: Exception | None = None,
    ) -> None:
        self.answer = answer
        self.delay = delay
        self.error = error
        self.requests: list[dict[str, Any]] = []

    async def complete(
        self, *, model: str, system: str, user: str, schema: dict[str, Any], timeout_s: float
    ) -> Completion:
        self.requests.append(
            {
                "model": model,
                "system": system,
                "user": user,
                "schema": schema,
                "timeout_s": timeout_s,
            }
        )
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.error:
            raise self.error
        content = self.answer if isinstance(self.answer, str) else json.dumps(self.answer)
        return Completion(content=content, input_tokens=120, output_tokens=30)


def answer(
    intent: str = "appointment_change",
    text: str | None = "Asks to move Biscuit's dental cleaning of 13 March to the following week.",
    evidence: list[str] | None = None,
    instruction_message_ids: list[str] | None = None,
) -> dict[str, Any]:
    """A well-formed answer of the model. The default suits Dana's call."""
    return {
        "intent": intent,
        "instruction_message_ids": instruction_message_ids or [],
        "text": text,
        "evidence": ["m1", "a1"] if evidence is None else evidence,
    }
