"""The card of a phone number: its facts from the database, and the line of the workflow.

A card is made in three parts, so that no database connection is held while a
model is asked: read, ask, save. `read_draft` and `finish_card` are the first
two. The caller does the third in its own transaction.
"""

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app import queries
from app.context import AppContext
from app.models import ModelStatus
from app.queries import CallerRecords
from app.rules import HISTORY
from app.schemas.card import Card, LikelyReason
from app.services.card import build_card
from app.services.clinic import now_at_the_clinic
from app.timings import Timings
from app.workflow.runner import Outcome, Question


@dataclass(frozen=True)
class Draft:
    """The facts of a card, read from the database. Its line may still be missing."""

    # The clinic's time when the records were read. Its `tzinfo` is the clinic's zone.
    now: datetime
    records: CallerRecords
    started: Outcome | Question


@dataclass(frozen=True)
class BuiltCard:
    card: Card
    model_status: ModelStatus
    cache_hit: bool
    now: datetime
    # What the workflow produced, with the model step still to record.
    outcome: Outcome


async def read_draft(session: AsyncSession, ctx: AppContext, phone: str) -> Draft:
    """Read the records of the number, and look for a stored result of the workflow."""
    now = await now_at_the_clinic(session, ctx.clock)
    records = await queries.load_caller_records(session, phone, since=now - HISTORY)
    started = await ctx.workflow.start(session, records, now)
    return Draft(now, records, started)


async def finish_card(
    ctx: AppContext, timings: Timings, draft: Draft, *, time_limit_ms: int | None
) -> BuiltCard:
    """Ask the model when nothing is stored, then build the card. No session is open here."""
    outcome = await ctx.workflow.finish(draft.started, time_limit_ms=time_limit_ms, timings=timings)
    line = outcome.line
    reason = (
        LikelyReason(
            intent=line.intent, text=line.text, source=line.source, evidence=list(line.evidence)
        )
        if line
        else None
    )
    card = build_card(
        draft.records,
        draft.now,
        procedure_words=ctx.settings.procedure_words,
        reason=reason,
        flagged=outcome.flagged,
    )
    return BuiltCard(card, outcome.status, outcome.cache_hit, draft.now, outcome)


async def card_for_phone(
    ctx: AppContext, timings: Timings, phone: str, *, time_limit_ms: int | None
) -> BuiltCard:
    """The card of the number as it would be built now. No call is registered.

    With nothing stored for the number, the workflow runs here, and its result is
    stored for the next card.
    """
    async with ctx.transaction(timings) as session:
        draft = await read_draft(session, ctx, phone)
    built = await finish_card(ctx, timings, draft, time_limit_ms=time_limit_ms)
    if built.outcome.log is not None:
        async with ctx.transaction(timings) as session:
            await ctx.workflow.save(session, built.outcome, call_id=None)
    return built
