"""The evals script, run with a fake model. No test calls a real model.

The key has a small spending limit, so a fault in the script must be found here
and not in a run that costs money."""

import json
from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest

from app.config import Settings
from app.context import PROMPTS, AppContext, create_context
from evals.cases import load_cases
from scripts.evaluate import (
    Budget,
    evaluate,
    prepare_cases,
    prompt_without_facts,
    summarise,
    timeline_alone,
)
from scripts.key_left import KeyStatus, read_key_status
from tests.conftest import TEST_DATABASE_URL, TickingClock
from tests.fakes import FakeModel, answer

REACHING = [case.id for case in load_cases() if case.reaches_model]
CONFIGURATION = {"label": "T", "reasoning": "off", "facts": True, "max_tokens": 300}


@pytest.fixture
async def ctx(seeded: None, clock: TickingClock) -> AsyncIterator[AppContext]:
    context = create_context(
        Settings(database_url=TEST_DATABASE_URL, openrouter_api_key=""),
        clock=clock,
        model=FakeModel(answer()),
    )
    yield context
    await context.close()


# --- The whole run ---------------------------------------------------------------------------


async def test_a_run_asks_the_model_for_each_case_that_reaches_it(ctx: AppContext) -> None:
    """Two answers for each case. The fake always gives Dana's answer, so call-1
    passes and the other cases fail, which shows that the checks ran."""
    fake = FakeModel(answer())
    items = await prepare_cases(ctx, load_cases())

    result = await evaluate(
        ctx,
        fake,
        "fake/model",
        items,
        runs=2,
        judge=None,
        budget=Budget(),
        configuration=CONFIGURATION,
    )

    assert len(REACHING) >= 10, "the control: there are cases to ask about"
    assert len(fake.requests) == 2 * len(REACHING)
    assert [case["case"] for case in result["cases"]] == [case.id for case in load_cases()]
    assert (result["model"], result["workflow_version"]) == ("fake/model", "w2")
    assert result["configuration"] == CONFIGURATION
    summary = result["summary"]
    assert summary["model_calls"] == 2 * len(REACHING)
    assert "call-1" not in summary["cases_failed"]
    assert "call-4" in summary["cases_failed"], "Dana's answer is wrong for Elliot"
    assert {"call-3", "call-8"} & set(summary["cases_failed"]) == set(), "they stop in code"
    json.dumps(result)  # the result is saved as JSON


async def test_a_run_reports_tokens_and_how_stable_the_answers_are(ctx: AppContext) -> None:
    fake = FakeModel(answer())
    items = await prepare_cases(ctx, load_cases())

    result = await evaluate(
        ctx,
        fake,
        "fake/model",
        items,
        runs=2,
        judge=None,
        budget=Budget(),
        configuration=CONFIGURATION,
    )

    summary = result["summary"]
    calls = 2 * len(REACHING)
    assert summary["tokens"] == {
        "input": {"median": 120, "total": 120 * calls},
        "output": {"median": 30, "total": 30 * calls},
    }
    assert summary["cost"] is None, "the fake names no cost, so none is reported"
    assert summary["stability"] == {"cases": len(REACHING), "stable": len(REACHING), "unstable": []}


async def test_a_run_stops_at_the_cap_on_model_calls(ctx: AppContext) -> None:
    """The control is the first test: with the default cap, the same run finishes."""
    fake = FakeModel(answer())
    items = await prepare_cases(ctx, load_cases())

    with pytest.raises(SystemExit, match="cap"):
        await evaluate(
            ctx,
            fake,
            "fake/model",
            items,
            runs=2,
            judge=None,
            budget=Budget(left=3),
            configuration=CONFIGURATION,
        )

    assert len(fake.requests) == 3


async def test_a_run_without_the_facts_tells_the_model_nothing_about_facts(ctx: AppContext) -> None:
    """Experiment E measures what the facts are worth. So the model gets the
    timeline alone, and a prompt that does not tell it to trust facts it was not
    given, or to leave the dates to them. The control is the same case in a
    normal run."""
    items = await prepare_cases(ctx, [case for case in load_cases() if case.id == "call-6"])
    normal, alone = FakeModel(answer()), FakeModel(answer())

    usual = await evaluate(
        ctx,
        normal,
        "fake/model",
        items,
        runs=1,
        judge=None,
        budget=Budget(),
        configuration=CONFIGURATION,
    )
    result = await evaluate(
        ctx,
        alone,
        "fake/model",
        items,
        runs=1,
        judge=None,
        budget=Budget(),
        configuration={**CONFIGURATION, "facts": False},
    )

    with_facts, without = normal.requests[0], alone.requests[0]
    assert "message_waiting" in with_facts["user"]
    assert "date arithmetic" in with_facts["system"] and "two blocks" in with_facts["system"]
    assert without["user"].endswith("</timeline>")
    assert with_facts["user"].startswith(without["user"]), "the timeline is the same"
    for told in ("<facts>", "the facts", "date arithmetic", "two blocks"):
        assert told not in without["system"], told
    assert "<timeline>" in without["system"], "the rest of the prompt is there"
    assert result["prompt_sha256"] != usual["prompt_sha256"], "the result names the prompt sent"


def test_the_run_without_facts_stops_when_the_prompt_or_the_input_changed() -> None:
    """A reworded prompt would otherwise keep its sentence about the facts, and the
    run would measure something else. The control is the real prompt."""
    real = (PROMPTS / "likely_reason.md").read_text()

    assert "the facts" not in prompt_without_facts(real)
    with pytest.raises(ValueError, match="prompt changed"):
        prompt_without_facts(real.replace("The facts are trusted.", "Trust the facts."))
    with pytest.raises(ValueError, match="input changed"):
        timeline_alone("Now: 2026-03-12\n\n<timeline>\n</timeline>")


# --- The summary -----------------------------------------------------------------------------


def run(intent: str, evidence: list[str], cost: float | None = 0.0002) -> dict[str, Any]:
    return {
        "latency_ms": 700,
        "input_tokens": 900,
        "output_tokens": 40,
        "cost": cost,
        "answer": {"intent": intent, "evidence": evidence},
        "checks": [],
        "judge": None,
    }


def test_the_cost_of_one_card_is_the_mean_cost_of_a_model_call() -> None:
    cases = [
        {"case": "a", "runs": [run("other", []), run("other", [])]},
        {"case": "b", "runs": [run("other", []), run("other", [], cost=0.0006)]},
    ]

    cost = summarise(cases)["cost"]

    assert cost == {"total": pytest.approx(0.0012), "per_model_call": pytest.approx(0.0003)}


def test_no_cost_is_reported_when_one_call_did_not_name_its_cost() -> None:
    """A total with a hole in it would look like a cheaper model."""
    cases = [{"case": "a", "runs": [run("other", []), run("other", [], cost=None)]}]

    assert summarise(cases)["cost"] is None


def test_a_case_is_stable_when_every_run_gives_the_same_intent_and_evidence() -> None:
    cases = [
        {"case": "same", "runs": [run("other", ["m1", "a1"]), run("other", ["a1", "m1"])]},
        {"case": "intent-moves", "runs": [run("other", ["m1"]), run("no_request", ["m1"])]},
        {"case": "evidence-moves", "runs": [run("other", ["m1"]), run("other", ["m1", "a1"])]},
        {"case": "one-run", "runs": [run("other", ["m1"])]},
        {"case": "stops-in-code", "runs": [{"checks": []}]},
    ]

    stability = summarise(cases)["stability"]

    assert stability == {
        "cases": 3,
        "stable": 1,
        "unstable": ["evidence-moves", "intent-moves"],
    }


def test_an_answer_that_could_not_be_read_makes_its_case_unstable() -> None:
    unread = {**run("other", []), "answer": "Sure, here it is."}
    cases = [{"case": "a", "runs": [run("other", []), unread]}]

    assert summarise(cases)["stability"]["unstable"] == ["a"]


def test_a_case_with_no_answer_that_could_be_read_is_not_stable() -> None:
    """Three failures are not three answers that agree. The control is the first case."""
    unread = {**run("other", []), "answer": "Sure, here it is."}
    late = {"latency_ms": 30000, "checks": []}
    cases = [
        {"case": "read", "runs": [run("other", []), run("other", [])]},
        {"case": "never-read", "runs": [unread, unread, unread]},
        {"case": "never-answered", "runs": [late, late]},
    ]

    assert summarise(cases)["stability"] == {
        "cases": 3,
        "stable": 1,
        "unstable": ["never-answered", "never-read"],
    }


# --- What is left on the key -----------------------------------------------------------------


async def key_status(response: httpx.Response) -> KeyStatus | None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return response

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        status = await read_key_status(http, "https://openrouter.ai/api/v1", "test-key")
    assert str(seen[0].url) == "https://openrouter.ai/api/v1/key"
    assert seen[0].headers["authorization"] == "Bearer test-key"
    return status


async def test_the_limit_and_what_is_left_are_read_from_the_provider() -> None:
    body = {"data": {"label": "sk-or-...abc", "limit": 5, "usage": 1.25, "limit_remaining": 3.75}}

    status = await key_status(httpx.Response(200, json=body))

    assert status == KeyStatus(limit=5.0, used=1.25, left=3.75)
    assert "abc" not in str(status), "the label of the key is not kept"


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(401, json={"error": {"message": "no auth"}}),
        httpx.Response(200, json={"data": "nothing"}),
        httpx.Response(200, content=b"<html>bad gateway</html>"),
        httpx.Response(503, json={"data": {"limit": 5, "usage": 1, "limit_remaining": 4}}),
    ],
    ids=["401", "another shape", "not JSON", "a failure with a body that looks right"],
)
async def test_a_status_that_cannot_be_read_is_none(response: httpx.Response) -> None:
    assert await key_status(response) is None


async def test_a_key_with_no_limit_has_nothing_to_count_down() -> None:
    body = {"data": {"limit": None, "usage": 2.5, "limit_remaining": None}}

    assert await key_status(httpx.Response(200, json=body)) == KeyStatus(None, 2.5, None)
