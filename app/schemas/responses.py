"""The response bodies: a call or a card, with the `meta` of the request."""

from pydantic import BaseModel

from app.schemas.calls import CallOut
from app.schemas.card import Card, CardTop, Priority
from app.schemas.meta import CardMeta, Meta


class CallWithCard(BaseModel):
    """A call with the card that was shown for it. The card is stored once and never changes."""

    call: CallOut
    card: Card
    meta: CardMeta


class CallSummary(BaseModel):
    """One row of the waiting list: the call, the top of its card and its priority."""

    call: CallOut
    top: CardTop
    priority: Priority


class CallList(BaseModel):
    calls: list[CallSummary]
    meta: Meta


class CallerCard(BaseModel):
    """The card of a number as it is now."""

    card: Card
    meta: CardMeta
