"""The `meta` block of a response: facts about the request, not about the caller."""

from pydantic import BaseModel, Field

from app.models import ModelStatus


class TimingsMs(BaseModel):
    total: int = Field(description="The whole request, in milliseconds.")
    database: int = Field(description="The part spent in the database.")
    model: int = Field(description="The part spent waiting for the model. Zero when none ran.")


class Meta(BaseModel):
    timings_ms: TimingsMs


class CardMeta(Meta):
    model_cache_hit: bool | None = Field(
        default=None,
        description=(
            "True when the line came from a stored result, so no model was asked for this "
            "request. Null when a stored card is read."
        ),
    )
    model_status: ModelStatus = Field(
        description=(
            "What happened with the model for this card. It is stored with the card, so a "
            "past call returns the value it had when the card was shown. `ready`: the "
            "model's line is on the card. `skipped`: the workflow stopped on purpose. "
            "`late`: no answer within the time limit. `invalid`: the answer failed the "
            "checks. `error`: the provider failed. `off`: the model is switched off."
        )
    )
