"""Loads the example data: the clinic's records, then the eight calls that are on hold.

    python -m scripts.seed

Running it twice changes nothing. Without a key it still works: each card is saved
with its facts, and its model status is `off`.
"""

import asyncio
import json
import pathlib
from collections import Counter
from dataclasses import dataclass
from typing import Any

from app.context import AppContext, create_context
from app.models import ModelStatus
from app.schemas.calls import NewCall
from app.seed import load_clinic_data
from app.services.calls import register_call
from app.services.preparation import prepare_all
from app.timings import Timings

DATA = pathlib.Path(__file__).parent.parent / "data"


@dataclass(frozen=True)
class SeedReport:
    # The model status of the preparation of each number on file.
    prepared: dict[str, ModelStatus]
    # The model status of the card stored for each call, in the order of the file.
    calls: dict[str, ModelStatus]


async def seed(
    ctx: AppContext, clinic_data: dict[str, Any], calls: list[dict[str, Any]]
) -> SeedReport:
    """Three steps, in the order a real day has them.

    1. The clinic's records are loaded.
    2. The workflow runs for every number on file, before any call (D32).
    3. Each call is registered with the function `POST /calls` uses, one after
       the other, so the waiting list keeps the order of the file.
    """
    async with ctx.transaction(Timings()) as session:
        await load_clinic_data(session, clinic_data, ctx.settings.automatic_openings)
    prepared = await prepare_all(ctx)
    registered: dict[str, ModelStatus] = {}
    for row in calls:
        result = await register_call(ctx, Timings(), NewCall.model_validate(row))
        registered[result.view.call.id] = result.view.model_status
    return SeedReport(prepared, registered)


def _counts(statuses: dict[str, ModelStatus]) -> str:
    counted = Counter(str(status) for status in statuses.values())
    return ", ".join(f"{count} {status}" for status, count in sorted(counted.items()))


async def main() -> None:
    ctx = create_context()
    try:
        report = await seed(
            ctx,
            json.loads((DATA / "clinic.json").read_text()),
            json.loads((DATA / "calls.json").read_text()),
        )
    finally:
        await ctx.close()
    # Counts only. No name, number or message is printed.
    print(f"Numbers prepared: {len(report.prepared)} ({_counts(report.prepared)}).")
    print(f"Calls registered: {len(report.calls)} ({_counts(report.calls)}).")


if __name__ == "__main__":
    asyncio.run(main())
