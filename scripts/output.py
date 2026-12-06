"""Writes `output.json`: what the API answers for the eight seeded calls.

    python -m scripts.output

It starts from a scratch database and loads the example data as the seed does.
Then it saves the response of `GET /calls`, and of `GET /callers/{phone}` for
each of the eight numbers. With the key in `.env`, the lines come from the real
model.
"""

import asyncio
import json
import pathlib
from typing import Any
from urllib.parse import quote

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.config import Settings, get_settings
from app.main import create_app
from scripts.scratch import scratch_database
from scripts.seed import seed

ROOT = pathlib.Path(__file__).parent.parent


async def collect(
    app: FastAPI, clinic_data: dict[str, Any], calls: list[dict[str, Any]]
) -> dict[str, Any]:
    """Seed the application, then ask it what a screen would ask."""
    await seed(app.state.context, clinic_data, calls)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://output") as api:
        listed = await api.get("/calls")
        cards = {}
        for call in calls:
            phone = call["from"]
            cards[phone] = (await api.get(f"/callers/{quote(phone, safe='')}")).json()
    return {"GET /calls": listed.json(), "GET /callers/{phone}": cards}


async def main(database_url: str) -> None:
    app = create_app(Settings(database_url=database_url))
    try:
        output = await collect(
            app,
            json.loads((ROOT / "data" / "clinic.json").read_text()),
            json.loads((ROOT / "data" / "calls.json").read_text()),
        )
    finally:
        await app.state.context.close()
    (ROOT / "output.json").write_text(json.dumps(output, indent=2, ensure_ascii=False) + "\n")
    statuses = [card["meta"]["model_status"] for card in output["GET /callers/{phone}"].values()]
    print(f"output.json written: {len(statuses)} cards, model status {sorted(statuses)}")


if __name__ == "__main__":
    asyncio.run(main(scratch_database(get_settings().database_url, "output")))
