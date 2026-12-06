"""The preparation ahead of the call, and the seed. Tests T21, T22 and T23.

The workflow runs before the phone rings: when the data is loaded, and after a
change to a call. A call then finds its line stored and asks no model."""

import json
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.config import Settings
from app.context import AppContext, create_context
from app.services.preparation import prepare, prepare_all
from app.workflow.client import ModelUnavailable
from scripts.seed import seed
from tests.conftest import DATA, TEST_DATABASE_URL, MakeApp, TickingClock, client_for
from tests.fakes import FakeModel, answer
from tests.test_workflow import DANA, DANA_LINE, GRACE, SAM, STRANGER, model_log, register

# An answer that suits any caller: code writes the line, so no evidence is checked.
ANY_CALLER = answer("no_request", None, [])
CALL_IDS = [f"call-{n}" for n in range(1, 9)]


@pytest.fixture
def model() -> FakeModel:
    return FakeModel(answer())


@pytest.fixture
def app(make_app: MakeApp, model: FakeModel) -> FastAPI:
    return make_app(model)


@pytest.fixture
def ctx(app: FastAPI) -> AppContext:
    context: AppContext = app.state.context
    return context


@pytest.fixture
def calls_data() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = json.loads((DATA / "calls.json").read_text())
    return rows


# --- One number (D37) ------------------------------------------------------------------------


async def test_a_prepared_number_asks_no_model_when_it_calls(
    api: AsyncClient, ctx: AppContext, model: FakeModel, engine: AsyncEngine
) -> None:
    """T21."""
    status = await prepare(ctx, DANA)
    asked_by_the_preparation = len(model.requests)

    body = await register(api, "call-1")

    assert status == "ready"
    assert asked_by_the_preparation == 1
    assert len(model.requests) == 1, "the call asked no model"
    assert body["meta"]["model_cache_hit"] is True
    assert body["meta"]["timings_ms"]["model"] == 0
    assert body["card"]["top"]["likely_reason"]["text"] == DANA_LINE
    assert [(row.outcome, row.call_id) for row in await model_log(engine)] == [("ready", None)]


async def test_with_nothing_prepared_a_call_runs_the_workflow_itself(
    api: AsyncClient, model: FakeModel
) -> None:
    """T23. The control of the test above: the same call, with no preparation."""
    body = await register(api, "call-1")

    assert body["meta"]["model_status"] == "ready"
    assert body["meta"]["model_cache_hit"] is False
    assert len(model.requests) == 1


async def test_the_preparation_waits_longer_than_a_call(make_app: MakeApp) -> None:
    """Nobody waits for a preparation, so a slow answer is kept. On a call the same
    model is late."""
    slow = FakeModel(ANY_CALLER, delay=0.2)
    app = make_app(slow, model_time_limit_ms=50)
    ctx: AppContext = app.state.context

    async with client_for(app) as api:
        on_a_call = await register(api, "call-5", SAM)
        prepared = await prepare(ctx, DANA)
        after = await register(api, "call-1", DANA)

    assert on_a_call["meta"]["model_status"] == "late"
    assert prepared == "ready"
    assert after["meta"]["model_status"] == "ready"
    assert after["meta"]["model_cache_hit"] is True


async def test_a_preparation_that_fails_raises_nothing(
    ctx: AppContext, model: FakeModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The background run has nobody to report to. A failure is logged, and the
    next call runs the workflow itself."""
    model.error = ModelUnavailable("the provider answered 503")
    with_a_failing_model = await prepare(ctx, DANA)

    async def broken(*args: Any, **kwargs: Any) -> None:
        raise RuntimeError("the database went away")

    monkeypatch.setattr(ctx.workflow, "finish", broken)
    with_a_bug = await prepare(ctx, DANA)

    assert with_a_failing_model == "error"
    assert with_a_bug == "error"


# --- Every number on file ---------------------------------------------------------------------


async def test_every_number_on_file_is_prepared(ctx: AppContext, model: FakeModel) -> None:
    """T21. Seven numbers are on file. Grace wrote nothing lately, so six are sent."""
    model.answer = ANY_CALLER

    statuses = await prepare_all(ctx)
    asked = len(model.requests)
    again = await prepare_all(ctx)

    assert len(statuses) == 7
    assert STRANGER not in statuses
    assert statuses[GRACE] == "skipped"
    assert sorted(status for phone, status in statuses.items() if phone != GRACE) == ["ready"] * 6
    assert asked == 6
    assert again == statuses
    assert len(model.requests) == 6, "a number that is prepared is not asked again"


async def test_one_failure_does_not_stop_the_other_numbers(
    ctx: AppContext, model: FakeModel
) -> None:
    """Dana's answer is refused for every other caller: its evidence is not theirs."""
    statuses = await prepare_all(ctx)

    assert statuses[DANA] == "ready"
    assert statuses[SAM] == "invalid"
    assert len(model.requests) == 6


# --- The seed ----------------------------------------------------------------------------------


def context_on_an_empty_database(clock: TickingClock, model: FakeModel | None) -> AppContext:
    return create_context(
        Settings(database_url=TEST_DATABASE_URL, openrouter_api_key=""), clock=clock, model=model
    )


async def test_the_seed_loads_the_data_prepares_the_numbers_and_registers_the_calls(
    engine: AsyncEngine,
    clock: TickingClock,
    clinic_data: dict[str, Any],
    calls_data: list[dict[str, Any]],
) -> None:
    """T21, from an empty database, as `python -m scripts.seed` runs it."""
    model = FakeModel(ANY_CALLER)
    ctx = context_on_an_empty_database(clock, model)
    try:
        report = await seed(ctx, clinic_data, calls_data)
        asked_by_the_first_run = len(model.requests)
        again = await seed(ctx, clinic_data, calls_data)
    finally:
        await ctx.close()

    assert list(report.calls) == CALL_IDS
    assert report.calls == {
        "call-1": "ready",
        "call-2": "ready",
        "call-3": "skipped",
        "call-4": "ready",
        "call-5": "ready",
        "call-6": "ready",
        "call-7": "ready",
        "call-8": "skipped",
    }
    assert len(report.prepared) == 7
    assert asked_by_the_first_run == 6
    rows = await model_log(engine)
    assert [row.call_id for row in rows] == [None] * 6, "every model call was made ahead"
    assert again.calls == report.calls
    assert len(model.requests) == 6, "the seed run twice asks nothing new"
    async with engine.connect() as connection:
        listed = (
            await connection.execute(text("SELECT id, status FROM calls ORDER BY received_at, id"))
        ).all()
        cards = await connection.scalar(text("SELECT count(*) FROM call_cards"))
        clients = await connection.scalar(text("SELECT count(*) FROM clients"))
    assert [tuple(row) for row in listed] == [(call_id, "ringing") for call_id in CALL_IDS]
    assert cards == 8
    assert clients == len(clinic_data["clients"])


async def test_the_seed_works_without_a_key(
    engine: AsyncEngine,
    clock: TickingClock,
    clinic_data: dict[str, Any],
    calls_data: list[dict[str, Any]],
) -> None:
    """A reviewer can start the project with no key. Each card has its facts."""
    ctx = context_on_an_empty_database(clock, None)
    try:
        report = await seed(ctx, clinic_data, calls_data)
    finally:
        await ctx.close()

    assert report.calls == dict.fromkeys(CALL_IDS, "off")
    assert await model_log(engine) == []
    async with engine.connect() as connection:
        who = await connection.scalar(
            text("SELECT card #>> '{top,who,0,name}' FROM call_cards WHERE call_id = 'call-6'")
        )
    assert who == "Leona Varga"


async def test_the_output_file_holds_the_list_and_the_card_of_each_number(
    make_app: MakeApp, clinic_data: dict[str, Any], calls_data: list[dict[str, Any]]
) -> None:
    """What `python -m scripts.output` writes to `output.json`."""
    from scripts.output import collect

    output = await collect(make_app(FakeModel(ANY_CALLER)), clinic_data, calls_data)

    assert list(output) == ["GET /calls", "GET /callers/{phone}"]
    listed = output["GET /calls"]["calls"]
    assert [row["call"]["id"] for row in listed] == CALL_IDS
    assert listed[5]["priority"]["level"] == "high"
    cards = output["GET /callers/{phone}"]
    assert list(cards) == [call["from"] for call in calls_data]
    assert cards[STRANGER]["card"]["top"]["unknown_caller"] is True
    assert cards[DANA]["card"]["top"]["who"][0]["name"] == "Dana Whitfield"
    assert cards[DANA]["meta"]["model_status"] == "ready"
    assert cards[DANA]["meta"]["model_cache_hit"] is True


# --- After a change to a call (T22) ------------------------------------------------------------


async def test_a_note_on_a_call_prepares_the_next_card(api: AsyncClient, model: FakeModel) -> None:
    """T22. The note changes what the model reads, so the change itself runs the
    workflow. The next call from the number then asks no model."""
    await register(api, "call-1")
    model.answer = ANY_CALLER

    patched = await api.patch("/calls/call-1", json={"note": "Moved the cleaning to 17 March."})
    asked_after_the_note = len(model.requests)
    second = await register(api, "call-2")

    assert patched.status_code == 200
    assert asked_after_the_note == 2, "the change ran the workflow"
    assert "Moved the cleaning to 17 March." in model.requests[1]["user"]
    assert len(model.requests) == 2, "the next call asked no model"
    assert second["meta"]["model_cache_hit"] is True
    assert second["card"]["top"]["likely_reason"]["source"] == "code"
    assert second["card"]["details"]["last_call"]["note"] == "Moved the cleaning to 17 March."


async def test_a_change_of_status_alone_asks_no_model(api: AsyncClient, model: FakeModel) -> None:
    """The status is not part of what the model reads, so the stored result still holds."""
    await register(api, "call-1")

    response = await api.patch("/calls/call-1", json={"status": "answered"})

    assert response.status_code == 200
    assert len(model.requests) == 1


async def test_a_failed_preparation_never_fails_the_change(
    api: AsyncClient, ctx: AppContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    await register(api, "call-1")

    async def broken(*args: Any, **kwargs: Any) -> None:
        raise RuntimeError("the database went away")

    monkeypatch.setattr(ctx.workflow, "finish", broken)

    response = await api.patch("/calls/call-1", json={"note": "Called back."})

    assert response.status_code == 200
    assert response.json()["call"]["note"] == "Called back."
