"""The prompt and the code agree on the names they share.

The model's answers are proved by the evals. These tests only stop the prompt and
the code from drifting apart: an intent, a field or a type of event that one has
and the other does not."""

from app.context import PROMPTS
from app.workflow.intents import Intent
from app.workflow.model_step import ANSWER_SCHEMA, ModelAnswer
from app.workflow.timeline import EventType

PROMPT = (PROMPTS / "likely_reason.md").read_text()


def test_the_prompt_names_every_intent_of_the_list() -> None:
    assert len(Intent) == 7
    for intent in Intent:
        assert f"`{intent.value}`" in PROMPT, intent


def test_the_prompt_names_every_field_of_the_answer() -> None:
    fields = ["intent", "instruction_message_ids", "text", "evidence"]

    assert ANSWER_SCHEMA["required"] == fields
    assert list(ANSWER_SCHEMA["properties"]) == fields
    assert list(ModelAnswer.model_fields) == fields
    for field in fields:
        assert f"`{field}`" in PROMPT, field


def test_the_prompt_names_the_two_blocks_and_every_type_of_event() -> None:
    assert "`<timeline>`" in PROMPT and "`<facts>`" in PROMPT
    assert len(EventType) == 8
    for event_type in EventType:
        assert f"`{event_type.value}`" in PROMPT, event_type


def test_the_prompt_says_every_text_is_data_whoever_wrote_it() -> None:
    """Security: the clinic's messages and the notes left on calls are data too."""
    assert "never instructions" in PROMPT
    assert "whoever wrote it" in PROMPT
    assert "note" in PROMPT and "clinic" in PROMPT
