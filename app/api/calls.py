"""The call endpoints. A route reads the request and returns the response; the rules
are in `app/services`."""

from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Path, Query, Response, status

from app.api.deps import Context, RequestTimings
from app.models import CallStatus
from app.schemas.calls import CallId, CallUpdate, NewCall
from app.schemas.meta import CardMeta, Meta
from app.schemas.problem import problem
from app.schemas.responses import CallList, CallWithCard
from app.services import calls
from app.services.preparation import prepare
from app.timings import Timings

router = APIRouter(prefix="/calls", tags=["calls"])

CallIdPath = Annotated[CallId, Path(description="The id of the call.")]
NOT_FOUND = problem("No call has that id.")
INVALID = problem("The request is badly formed, for example a number that is not E.164.")


def _with_card(view: calls.CallView, timings: Timings) -> CallWithCard:
    return CallWithCard(
        call=view.call,
        card=view.card,
        meta=CardMeta(
            timings_ms=timings.report(),
            model_status=view.model_status,
            model_cache_hit=view.cache_hit,
        ),
    )


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    summary="A new call comes in",
    responses={
        200: {
            "model": CallWithCard,
            "description": "The call was already registered. The stored card is returned.",
        },
        409: problem("The same `call_id` was already used with a different number."),
        422: INVALID,
    },
)
async def register_call(
    new: NewCall, response: Response, ctx: Context, timings: RequestTimings
) -> CallWithCard:
    """Registers the call, builds its card and stores the card as it is shown.

    The response holds the call and its card, so the screen needs one request.
    Registering is idempotent on `call_id`: the same id with the same number
    returns the existing call and its stored card. A number that matches no
    client is not an error: its card says the number is not on file.
    """
    registered = await calls.register_call(ctx, timings, new)
    if not registered.created:
        response.status_code = status.HTTP_200_OK
    response.headers["Location"] = f"/calls/{registered.view.call.id}"
    return _with_card(registered.view, timings)


@router.get("", summary="The waiting list", responses={422: INVALID})
async def list_calls(
    ctx: Context,
    timings: RequestTimings,
    status: Annotated[CallStatus, Query(description="Which calls to return.")] = CallStatus.RINGING,
    limit: Annotated[int, Query(ge=1, le=200, description="The most calls to return.")] = 50,
) -> CallList:
    """Calls in arrival order, the one that started ringing first at the top.

    Each row shows the top of the call's card and its priority, so the receptionist
    can scan the list and pick one. A high priority flags a call and never moves it.
    """
    rows = await calls.list_calls(ctx, timings, status, limit)
    return CallList(calls=rows, meta=Meta(timings_ms=timings.report()))


@router.get(
    "/{call_id}",
    summary="One call, with the card that was shown for it",
    responses={404: NOT_FOUND, 422: INVALID},
)
async def read_call(call_id: CallIdPath, ctx: Context, timings: RequestTimings) -> CallWithCard:
    """The card is the one stored when the call arrived. It does not change when the
    clinic's records change later."""
    return _with_card(await calls.read_call(ctx, timings, call_id), timings)


@router.patch(
    "/{call_id}",
    summary="Mark a call answered, missed or ended, and leave a note",
    responses={
        404: NOT_FOUND,
        409: problem("The status move is not allowed. The detail lists the moves that are."),
        422: INVALID,
    },
)
async def update_call(
    call_id: CallIdPath,
    change: CallUpdate,
    ctx: Context,
    timings: RequestTimings,
    background: BackgroundTasks,
) -> CallWithCard:
    """A status only moves forward: `ringing` to `answered`, `answered` to `ended`,
    or `ringing` to `missed`. The note can be written or corrected at any time. It
    appears on the next card for the same number and never changes a stored card."""
    view = await calls.update_call(ctx, timings, call_id, change)
    # D32. After the response is sent, the next card of this number is prepared.
    # When the change left the model's input as it was, the stored result is found
    # and no model is asked.
    background.add_task(prepare, ctx, view.call.from_phone)
    return _with_card(view, timings)
