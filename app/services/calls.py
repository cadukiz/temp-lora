"""The rules of a call: registering it with its card, and moving its status forward."""

from dataclasses import dataclass
from datetime import datetime, tzinfo
from uuid import uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from app import queries
from app.context import AppContext
from app.errors import CallIdInUse, CallNotFound, MoveNotAllowed
from app.models import Call, CallCard, CallStatus, ModelStatus
from app.schemas.calls import CallOut, CallUpdate, NewCall
from app.schemas.card import CARD_VERSION, Card
from app.schemas.responses import CallSummary
from app.services import caller_card
from app.services.clinic import now_at_the_clinic
from app.timings import Timings
from app.workflow import WORKFLOW_VERSION

# A status only moves forward.
ALLOWED_MOVES: dict[CallStatus, tuple[CallStatus, ...]] = {
    CallStatus.RINGING: (CallStatus.ANSWERED, CallStatus.MISSED),
    CallStatus.ANSWERED: (CallStatus.ENDED,),
    CallStatus.MISSED: (),
    CallStatus.ENDED: (),
}
# Each status is reached from exactly one other, so a move is one conditional update.
SOURCE_OF = {target: source for source, targets in ALLOWED_MOVES.items() for target in targets}


@dataclass(frozen=True)
class CallView:
    """A call with the card that was stored for it."""

    call: CallOut
    card: Card
    model_status: ModelStatus
    # Whether the line came from a stored result. None when the card itself was stored.
    cache_hit: bool | None = None


@dataclass(frozen=True)
class Registered:
    view: CallView
    created: bool


def call_out(call: Call, zone: tzinfo | None) -> CallOut:
    """The call as the API returns it, with its times in the clinic's zone."""

    def local(value: datetime | None) -> datetime | None:
        return value.astimezone(zone) if value else None

    return CallOut(
        id=call.id,
        from_phone=call.from_phone,
        answered_by_role=call.answered_by_role,
        status=call.status,
        note=call.note,
        received_at=call.received_at.astimezone(zone),
        answered_at=local(call.answered_at),
        ended_at=local(call.ended_at),
    )


def _view(call: Call, stored: CallCard, zone: tzinfo | None) -> CallView:
    return CallView(
        call_out(call, zone), Card.model_validate(stored.card), ModelStatus(stored.model_status)
    )


async def _stored_view(session: AsyncSession, call: Call, zone: tzinfo | None) -> CallView:
    stored = await queries.get_call_card(session, call.id)
    assert stored is not None, "a call and its card are saved in one transaction"
    return _view(call, stored, zone)


async def register_call(ctx: AppContext, timings: Timings, new: NewCall) -> Registered:
    """Register a call as ringing, and store the card that is shown for it.

    A repeat with the same id returns the existing call and its stored card, and
    asks no model. The call and its card are saved together, so a call always has
    a card. No connection is held while the model is asked.
    """
    call_id = new.call_id or f"call-{uuid4().hex[:12]}"
    async with ctx.transaction(timings) as session:
        existing = await _existing(session, ctx, call_id, new.from_phone)
        if existing:
            return Registered(existing, created=False)
        draft = await caller_card.read_draft(session, ctx, new.from_phone)

    built = await caller_card.finish_card(
        ctx, timings, draft, time_limit_ms=ctx.settings.model_time_limit_ms
    )

    async with ctx.transaction(timings) as session:
        call = await queries.insert_call(
            session,
            call_id=call_id,
            from_phone=new.from_phone,
            role=new.answered_by_role,
            received_at=built.now,
        )
        if call is None:
            # The same id was registered while this card was being built.
            existing = await _existing(session, ctx, call_id, new.from_phone)
            assert existing is not None
            return Registered(existing, created=False)
        await queries.insert_call_card(
            session,
            call_id=call_id,
            card_version_id=await queries.card_version_id(
                session, CARD_VERSION, Card.model_json_schema()
            ),
            card=built.card.model_dump(mode="json"),
            model_status=built.model_status,
            workflow_version=WORKFLOW_VERSION,
        )
        await ctx.workflow.save(session, built.outcome, call_id=call_id)
        view = CallView(
            call_out(call, built.now.tzinfo), built.card, built.model_status, built.cache_hit
        )
        return Registered(view, created=True)


async def _existing(
    session: AsyncSession, ctx: AppContext, call_id: str, from_phone: str
) -> CallView | None:
    """The call that already has this id, if there is one (D24)."""
    call = await queries.get_call(session, call_id)
    if call is None:
        return None
    if call.from_phone != from_phone:
        raise CallIdInUse(call_id)
    now = await now_at_the_clinic(session, ctx.clock)
    return await _stored_view(session, call, now.tzinfo)


async def read_call(ctx: AppContext, timings: Timings, call_id: str) -> CallView:
    async with ctx.transaction(timings) as session:
        now = await now_at_the_clinic(session, ctx.clock)
        call = await queries.get_call(session, call_id)
        if call is None:
            raise CallNotFound(call_id)
        return await _stored_view(session, call, now.tzinfo)


async def list_calls(
    ctx: AppContext, timings: Timings, status: CallStatus, limit: int
) -> list[CallSummary]:
    """The waiting list. Each row shows the top of the stored card and its priority."""
    async with ctx.transaction(timings) as session:
        now = await now_at_the_clinic(session, ctx.clock)
        rows = await queries.list_calls(session, status, limit)
    summaries = []
    for call, stored in rows:
        view = _view(call, stored, now.tzinfo)
        summaries.append(
            CallSummary(call=view.call, top=view.card.top, priority=view.card.priority)
        )
    return summaries


async def update_call(
    ctx: AppContext, timings: Timings, call_id: str, change: CallUpdate
) -> CallView:
    """Move the status, leave a note, or both. A refused move saves nothing.

    The stored card is returned as it is: a note never changes it.
    """
    async with ctx.transaction(timings) as session:
        now = await now_at_the_clinic(session, ctx.clock)
        call: Call | None = None
        if change.status is not None:
            call = await queries.move_call(
                session, call_id, source=SOURCE_OF[change.status], target=change.status, at=now
            )
            if call is None:
                current = await queries.get_call(session, call_id)
                if current is None:
                    raise CallNotFound(call_id)
                status = CallStatus(current.status)
                raise MoveNotAllowed(status, change.status, ALLOWED_MOVES[status])
        if "note" in change.model_fields_set:
            call = await queries.set_call_note(session, call_id, change.note)
            if call is None:
                raise CallNotFound(call_id)
        assert call is not None
        return await _stored_view(session, call, now.tzinfo)
