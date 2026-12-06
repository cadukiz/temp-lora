"""What is left on the key of the exercise: its limit, what was used, what remains.

    python -m scripts.key_left

One request to OpenRouter, and no model call. It prints three numbers and never
the key or its label.
"""

import asyncio
from dataclasses import dataclass

import httpx

from app.config import Settings, get_settings


@dataclass(frozen=True)
class KeyStatus:
    """In the provider's credits. A key with no limit has no `limit` and no `left`."""

    limit: float | None
    used: float | None
    left: float | None


async def read_key_status(http: httpx.AsyncClient, base_url: str, api_key: str) -> KeyStatus | None:
    """Ask the provider. None when it does not answer in the expected shape."""
    try:
        response = await http.get(
            base_url.rstrip("/") + "/key",
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=10.0,
        )
        data = response.json()["data"]
        if response.status_code != 200:
            return None
        return KeyStatus(
            _number(data["limit"]), _number(data["usage"]), _number(data["limit_remaining"])
        )
    except (httpx.HTTPError, ValueError, LookupError, TypeError):
        return None


def _number(value: object) -> float | None:
    return float(value) if isinstance(value, int | float) else None


async def key_left(settings: Settings) -> KeyStatus | None:
    async with httpx.AsyncClient() as http:
        return await read_key_status(
            http, settings.openrouter_base_url, settings.openrouter_api_key
        )


if __name__ == "__main__":
    configured = get_settings()
    if not configured.openrouter_api_key:
        raise SystemExit("No key: set OPENROUTER_API_KEY in .env.")
    status = asyncio.run(key_left(configured))
    if status is None:
        raise SystemExit("The provider did not say what is left on the key.")
    print(f"limit: {status.limit}, used: {status.used}, left: {status.left}")
