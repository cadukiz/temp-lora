"""The client of OpenRouter, against a transport that answers inside the process.

No request leaves the machine. The tests check what would be sent, and how each
kind of answer is read."""

import json
from typing import Any

import httpx
import pytest

from app.workflow.client import Completion, ModelLate, ModelUnavailable, OpenRouterClient

SCHEMA = {"type": "object", "properties": {"intent": {"type": "string"}}, "required": ["intent"]}
OK = {
    "choices": [{"message": {"content": '{"intent": "other"}'}, "finish_reason": "stop"}],
    "usage": {"prompt_tokens": 252, "completion_tokens": 15},
}


def client_answering(handler: Any) -> OpenRouterClient:
    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return OpenRouterClient("test-key", "https://openrouter.ai/api/v1", http=http)


async def ask(client: OpenRouterClient) -> Completion:
    return await client.complete(
        model="anthropic/claude-haiku-5.5",
        system="The instructions.",
        user="The input.",
        schema=SCHEMA,
        timeout_s=2.0,
    )


async def test_the_request_follows_the_plan() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=OK)

    completion = await ask(client_answering(handler))

    request = seen[0]
    body = json.loads(request.content)
    assert str(request.url) == "https://openrouter.ai/api/v1/chat/completions"
    assert request.headers["authorization"] == "Bearer test-key"
    assert body["model"] == "anthropic/claude-haiku-5.5"
    assert body["messages"] == [
        {"role": "system", "content": "The instructions."},
        {"role": "user", "content": "The input."},
    ]
    assert body["temperature"] == 0
    assert body["response_format"] == {
        "type": "json_schema",
        "json_schema": {"name": "answer", "strict": True, "schema": SCHEMA},
    }
    assert body["provider"] == {"zdr": True}, "only endpoints that keep no data"
    assert body["max_tokens"] <= 400
    assert body["reasoning"] == {"enabled": False}, "the model answers at once"
    assert completion == Completion('{"intent": "other"}', input_tokens=252, output_tokens=15)
    assert completion.cost is None, "this answer names no cost"


async def test_a_client_for_the_judge_may_reason_and_gets_more_room() -> None:
    """The evals ask a larger model, and nobody waits for it."""
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=OK)

    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    client = OpenRouterClient(
        "test-key", "https://openrouter.ai/api/v1", http=http, reasoning=True, max_tokens=2000
    )

    await ask(client)

    body = json.loads(seen[0].content)
    assert "reasoning" not in body, "the model's own default"
    assert body["max_tokens"] == 2000


async def test_a_client_can_ask_for_a_little_reasoning() -> None:
    """One of the experiments: the same model, allowed to think a little first."""
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=OK)

    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    client = OpenRouterClient(
        "test-key", "https://openrouter.ai/api/v1", http=http, reasoning="low", max_tokens=1000
    )

    await ask(client)

    body = json.loads(seen[0].content)
    assert body["reasoning"] == {"effort": "low"}
    assert body["max_tokens"] == 1000


async def test_the_cost_of_a_call_is_read_when_the_provider_gives_it() -> None:
    """The evals add it up. The control is the first test of this file: no cost
    in the answer, and the completion holds none."""
    paid = {**OK, "usage": {"prompt_tokens": 900, "completion_tokens": 40, "cost": 0.000123}}

    completion = await ask(client_answering(lambda request: httpx.Response(200, json=paid)))

    assert completion.cost == 0.000123
    assert (completion.input_tokens, completion.output_tokens) == (900, 40)


async def test_an_answer_cut_at_the_token_limit_says_so() -> None:
    """Seen with the real model: its reasoning used every token, and no content came back."""
    cut = {
        "choices": [{"message": {"content": None, "reasoning": ""}, "finish_reason": "length"}],
        "usage": {"prompt_tokens": 1529, "completion_tokens": 300},
    }

    with pytest.raises(ModelUnavailable, match="length"):
        await ask(client_answering(lambda request: httpx.Response(200, json=cut)))


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(503, json={"error": {"message": "overloaded"}}),
        httpx.Response(401, json={"error": {"message": "no auth"}}),
        httpx.Response(200, json={"error": {"message": "no endpoint found", "code": 404}}),
        httpx.Response(200, json={"choices": []}),
        httpx.Response(200, json={"choices": [{"message": {"content": None}}]}),
        httpx.Response(200, content=b"<html>bad gateway</html>"),
    ],
    ids=["503", "401", "error in a 200", "no choice", "no content", "not JSON"],
)
async def test_a_failure_of_the_provider_is_one_kind_of_error(response: httpx.Response) -> None:
    with pytest.raises(ModelUnavailable):
        await ask(client_answering(lambda request: response))


async def test_a_refused_connection_is_a_failure_of_the_provider() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused")

    with pytest.raises(ModelUnavailable):
        await ask(client_answering(handler))


async def test_no_answer_in_time_is_its_own_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out")

    with pytest.raises(ModelLate):
        await ask(client_answering(handler))


async def test_an_error_never_carries_the_key() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text=f"echo: {request.headers['authorization']}")

    with pytest.raises(ModelUnavailable) as raised:
        await ask(client_answering(handler))

    assert "test-key" not in str(raised.value)
    assert "500" in str(raised.value)
