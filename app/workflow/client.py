"""The client of the model provider. Every model call goes through OpenRouter."""

from dataclasses import dataclass
from typing import Any, Protocol

import httpx


@dataclass(frozen=True)
class Completion:
    content: str
    input_tokens: int | None
    output_tokens: int | None
    # What the provider charged for the call, in its credits, when it says so.
    cost: float | None = None


class ModelUnavailable(Exception):
    """The provider failed, or its answer cannot be read."""


class ModelLate(Exception):
    """The provider did not answer in time."""


class ModelClient(Protocol):
    """What the workflow needs from a model. The tests pass a fake."""

    async def complete(
        self, *, model: str, system: str, user: str, schema: dict[str, Any], timeout_s: float
    ) -> Completion: ...


class OpenRouterClient:
    """OpenRouter's chat completions API, asked for JSON that follows a schema."""

    def __init__(
        self,
        api_key: str,
        base_url: str,
        http: httpx.AsyncClient | None = None,
        *,
        reasoning: bool | str = False,
        max_tokens: int = 300,
    ) -> None:
        """By default the model answers at once, without reasoning first.

        Measured in the build: for this task reasoning doubled the time and the
        cost, and with a small token limit it used every token and left no
        answer. `reasoning` is False for no reasoning, True for the model's own
        default, which the judge of the evals uses, or an effort such as "low",
        which one experiment of the evals uses.
        """
        self._api_key = api_key
        self._url = base_url.rstrip("/") + "/chat/completions"
        self._http = http or httpx.AsyncClient()
        self._reasoning = reasoning
        self._max_tokens = max_tokens

    async def complete(
        self, *, model: str, system: str, user: str, schema: dict[str, Any], timeout_s: float
    ) -> Completion:
        body: dict[str, Any] = {
            "model": model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": 0,
            "max_tokens": self._max_tokens,
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "answer", "strict": True, "schema": schema},
            },
            # Only endpoints that keep no data (plan/ai.md).
            "provider": {"zdr": True},
        }
        if isinstance(self._reasoning, str):
            body["reasoning"] = {"effort": self._reasoning}
        elif not self._reasoning:
            body["reasoning"] = {"enabled": False}
        # The errors below name the status only. They never repeat the request or the
        # provider's text, so the key and the messages cannot reach a log through them.
        try:
            response = await self._http.post(
                self._url,
                json=body,
                headers={"Authorization": f"Bearer {self._api_key}"},
                timeout=timeout_s,
            )
        except httpx.TimeoutException:
            raise ModelLate(f"no answer in {timeout_s:g} s") from None
        except httpx.HTTPError as error:
            raise ModelUnavailable(type(error).__name__) from None
        if response.status_code != 200:
            raise ModelUnavailable(f"the provider answered {response.status_code}")
        try:
            data = response.json()
            choice = data["choices"][0]
            content = choice["message"]["content"]
        except (ValueError, LookupError, TypeError):
            raise ModelUnavailable("the provider's answer has no content") from None
        if not isinstance(content, str):
            # `length` here means the token limit was reached before any content.
            reason = choice.get("finish_reason")
            raise ModelUnavailable(f"the provider's answer has no content (finish: {reason})")
        usage = data.get("usage") or {}
        cost = usage.get("cost")
        return Completion(
            content,
            usage.get("prompt_tokens"),
            usage.get("completion_tokens"),
            float(cost) if isinstance(cost, int | float) else None,
        )

    async def close(self) -> None:
        await self._http.aclose()
