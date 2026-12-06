"""The preparation: the workflow runs ahead of the call (D32).

It runs when the data is loaded and after a change to a call. A call then finds
its line stored, and asks no model.
"""

import asyncio
import logging

from app import queries
from app.context import AppContext
from app.models import ModelStatus
from app.services import caller_card
from app.timings import Timings

logger = logging.getLogger(__name__)

# How many numbers are prepared at the same moment after the data load.
MAX_AT_ONCE = 4


async def prepare(ctx: AppContext, phone: str) -> ModelStatus:
    """Work out the card of the number now, so that its line is stored.

    It takes a phone number and reads nothing from a request (D37), so a worker
    could run the same function. Nobody waits for it: the only time limit is the
    one of the model call itself. It never raises. When it fails, the next call
    from the number runs the workflow itself.
    """
    try:
        built = await caller_card.card_for_phone(ctx, Timings(), phone, time_limit_ms=None)
    except Exception as error:
        # Only the kind of error: a database error can carry a phone number.
        logger.warning("a preparation failed: %s", type(error).__name__)
        return ModelStatus.ERROR
    return built.model_status


async def prepare_all(ctx: AppContext) -> dict[str, ModelStatus]:
    """Prepare every number on file, a few at a time. The model status of each is returned."""
    async with ctx.transaction(Timings()) as session:
        phones = await queries.list_phones(session)
    gate = asyncio.Semaphore(MAX_AT_ONCE)

    async def one(phone: str) -> ModelStatus:
        async with gate:
            return await prepare(ctx, phone)

    statuses = await asyncio.gather(*(one(phone) for phone in phones))
    return dict(zip(phones, statuses, strict=True))
