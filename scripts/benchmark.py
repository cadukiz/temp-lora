"""The benchmark: the eight calls with nothing prepared, then the same eight prepared (D32).

    python -m scripts.benchmark
    python -m scripts.benchmark --model openai/gpt-6-luna --time-limit-ms 1500

It needs the key in `.env`. A run asks the model at most twelve times. Six
seeded numbers have something in their timeline, and each is asked once. A
number whose first answer was refused, failed or never came is asked once more
in the prepared run. It works on a scratch database, so the stored results are
empty at the start.
"""

import argparse
import asyncio
import json
import pathlib
import statistics
from datetime import UTC, datetime
from typing import Any

from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.config import Settings, get_settings
from app.main import create_app
from app.seed import load_clinic_data
from app.timings import Timings
from app.workflow import WORKFLOW_VERSION
from scripts.scratch import scratch_database

DATA = pathlib.Path(__file__).parent.parent / "data"
RESULTS = pathlib.Path(__file__).parent.parent / "evals" / "results"


async def register_all(api: AsyncClient, run: str, calls: list[dict[str, Any]]) -> list[Any]:
    """Register the eight calls one after the other, and keep what each response reports."""
    rows = []
    for call in calls:
        response = await api.post(
            "/calls",
            json={
                "call_id": f"{run}-{call['call_id']}",
                "from": call["from"],
                "answered_by_role": call["answered_by_role"],
            },
        )
        response.raise_for_status()
        meta = response.json()["meta"]
        rows.append(
            {
                "call": call["call_id"],
                "model_status": meta["model_status"],
                "stored_result": meta["model_cache_hit"],
                **meta["timings_ms"],
            }
        )
    return rows


async def benchmark(settings: Settings) -> dict[str, Any]:
    app = create_app(settings)
    ctx = app.state.context
    if ctx.model is None:
        raise SystemExit("The benchmark needs the key: set OPENROUTER_API_KEY in .env.")
    calls = json.loads((DATA / "calls.json").read_text())
    try:
        async with ctx.transaction(Timings()) as session:
            clinic_data = json.loads((DATA / "clinic.json").read_text())
            await load_clinic_data(session, clinic_data, settings.automatic_openings)
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://bench") as api:
            cold = await register_all(api, "cold", calls)
            # An answer that came after the time limit is stored when it arrives.
            await ctx.workflow.drain()
            prepared = await register_all(api, "prepared", calls)
        async with ctx.transaction(Timings()) as session:
            logged = await session.execute(
                text(
                    "SELECT outcome, latency_ms, input_tokens, output_tokens, call_id "
                    "FROM llm_calls ORDER BY id"
                )
            )
            model_steps = [dict(row._mapping) for row in logged]
    finally:
        await ctx.close()
    return {
        "model": settings.model,
        "workflow_version": WORKFLOW_VERSION,
        "time_limit_ms": settings.model_time_limit_ms,
        "date": datetime.now(UTC).isoformat(timespec="seconds"),
        "cold": cold,
        "prepared": prepared,
        "model_steps": model_steps,
        "summary": {
            "cold": _medians(cold),
            "prepared": _medians(prepared),
            "cold_cards_with_a_late_line": sum(row["model_status"] == "late" for row in cold),
            # The time of each real answer, late or not.
            "model_answer_ms": sorted(
                step["latency_ms"] for step in model_steps if step["outcome"] != "late"
            ),
        },
    }


def _medians(rows: list[dict[str, Any]]) -> dict[str, float]:
    return {
        part: round(statistics.median(row[part] for row in rows))
        for part in ("total", "database", "model")
    }


def report(result: dict[str, Any]) -> None:
    print(f"\n{result['model']}, time limit {result['time_limit_ms']} ms")
    for run in ("cold", "prepared"):
        for row in result[run]:
            stored = "stored result" if row["stored_result"] else ""
            print(
                f"  {run:<9} {row['call']:<7} {row['model_status']:<8} total {row['total']:>5} ms"
                f"  database {row['database']:>4} ms  model {row['model']:>5} ms  {stored}"
            )
    summary = result["summary"]
    print(f"  median of the cold run:     {summary['cold']}")
    print(f"  median of the prepared run: {summary['prepared']}")
    print(f"  cold cards whose line came late: {summary['cold_cards_with_a_late_line']}")
    print(f"  time of each model answer, ms:   {summary['model_answer_ms']}")


def save(result: dict[str, Any]) -> pathlib.Path:
    RESULTS.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    path = RESULTS / f"{stamp}-benchmark-{result['model'].replace('/', '-')}.json"
    path.write_text(json.dumps(result, indent=2) + "\n")
    return path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--model", help="the model to measure (default: the configured one)")
    parser.add_argument("--time-limit-ms", type=int, help="how long a call waits for the model")
    chosen = parser.parse_args()
    changes: dict[str, Any] = {}
    if chosen.model:
        changes["model"] = chosen.model
    if chosen.time_limit_ms:
        changes["model_time_limit_ms"] = chosen.time_limit_ms
    scratch = scratch_database(get_settings().database_url, "benchmark")
    measured = asyncio.run(benchmark(Settings(database_url=scratch, **changes)))
    report(measured)
    print(f"  saved: {save(measured).relative_to(RESULTS.parent.parent)}")
