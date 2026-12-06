"""The card of a phone number."""

from typing import Annotated

from fastapi import APIRouter, Path

from app.api.deps import Context, RequestTimings
from app.schemas.calls import Phone
from app.schemas.meta import CardMeta
from app.schemas.problem import problem
from app.schemas.responses import CallerCard
from app.services import caller_card

router = APIRouter(prefix="/callers", tags=["callers"])


@router.get(
    "/{phone}",
    summary="The card for one phone number",
    responses={422: problem("The number is not in E.164 format.")},
)
async def read_caller_card(
    phone: Annotated[Phone, Path(description="In E.164 format. Write `+` as `%2B`.")],
    ctx: Context,
    timings: RequestTimings,
) -> CallerCard:
    """The card as it would be built now, with the latest note left on an earlier call.

    A number that matches no client is not an error: its card says the number is
    not on file.
    """
    built = await caller_card.card_for_phone(
        ctx, timings, phone, time_limit_ms=ctx.settings.model_time_limit_ms
    )
    return CallerCard(
        card=built.card,
        meta=CardMeta(
            timings_ms=timings.report(),
            model_status=built.model_status,
            model_cache_hit=built.cache_hit,
        ),
    )
