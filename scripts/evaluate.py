"""The evals: the real model answers the golden cases, and every answer is checked.

    python -m scripts.evaluate --label A
    python -m scripts.evaluate --label B --reasoning low --runs 1 --no-judge
    python -m scripts.evaluate --label C --model anthropic/claude-haiku-5.5 --runs 1 --no-judge
    python -m scripts.evaluate --label E --no-facts --runs 1 --no-judge

One run measures one configuration: a model, with or without a little reasoning,
with or without the facts block. It needs the key in `.env`, and it costs money.
The number of model calls is capped. Each run saves one file per model in
`evals/results/`.
"""

import argparse
import asyncio
import hashlib
import json
import pathlib
import statistics
import sys
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from time import perf_counter
from typing import Any

from sqlalchemy import select

from app.config import Settings, get_settings
from app.context import PROMPTS, AppContext, create_context
from app.models import Pet
from app.seed import load_clinic_data
from app.services.clinic import now_at_the_clinic
from app.timings import Timings
from app.workflow import WORKFLOW_VERSION
from app.workflow.client import ModelClient, ModelLate, ModelUnavailable, OpenRouterClient
from app.workflow.input_guard import ModelInput, build_input
from app.workflow.line import Line
from app.workflow.model_step import ANSWER_SCHEMA, ask_model
from app.workflow.runner import Outcome, decide
from evals.cases import Case, case_records, load_cases
from evals.checks import Check, check_answer, failed
from evals.judge import VERDICT_SCHEMA, judge_input, parse_verdict
from scripts.key_left import KeyStatus, key_left
from scripts.scratch import scratch_database

DATA = pathlib.Path(__file__).parent.parent / "data"
RESULTS = pathlib.Path(__file__).parent.parent / "evals" / "results"
# The key has a small spending limit. A full run of one model, three answers for
# each case and the judge, makes about 100 calls.
MAX_MODEL_CALLS = 200
TIMEOUT_S = 30.0
# With reasoning, the tokens of the reasoning count against the limit. At 300 a
# model once used them all and left no answer (plan/ai.md).
MAX_TOKENS = {"off": 300, "low": 1000}
# The run without the facts measures what the facts are worth. The model must not
# be told to trust facts it was not given, or to leave the dates to them. So each
# sentence of the prompt that speaks of the facts is changed, and the input ends
# after the timeline.
PROMPT_WITHOUT_FACTS = (
    ("You receive the day of now, and two blocks.", "You receive the day of now, and one block."),
    (
        "`<facts>` holds what the clinic's system worked out from the timeline, such as a "
        "message that still waits for a reply. Each fact names the events it comes from. "
        "The facts are trusted. Use them, and do no date arithmetic of your own.\n\n",
        "",
    ),
    ("- Use only what the timeline and the facts say.", "- Use only what the timeline says."),
)
FACTS_PART = "\n\nFacts the clinic's system worked out from the timeline:\n<facts>"


@dataclass
class Budget:
    """The cap on model calls. The run stops when it is reached."""

    left: int = MAX_MODEL_CALLS

    def spend(self) -> None:
        if self.left <= 0:
            raise SystemExit("Stopped: the cap on model calls was reached.")
        self.left -= 1


@dataclass(frozen=True)
class Prepared:
    """One golden case, with what the workflow would read for it."""

    case: Case
    model_input: ModelInput
    other_pets: tuple[str, ...]
    stops_before_the_model: bool


async def prepare_cases(ctx: AppContext, cases: list[Case]) -> list[Prepared]:
    prepared = []
    async with ctx.transaction(Timings()) as session:
        now = await now_at_the_clinic(session, ctx.clock)
        every_pet = sorted(set((await session.scalars(select(Pet.name))).all()))
        for case in cases:
            records = await case_records(session, case, now)
            own = {pet.name for pet in records.pets}
            started = await ctx.workflow.start(session, records, now)
            prepared.append(
                Prepared(
                    case=case,
                    model_input=build_input(
                        records,
                        now,
                        procedure_words=ctx.settings.procedure_words,
                        booking_phrases=ctx.settings.booking_phrases,
                    ),
                    other_pets=tuple(name for name in every_pet if name not in own),
                    stops_before_the_model=isinstance(started, Outcome),
                )
            )
    return prepared


def prompt_without_facts(prompt: str) -> str:
    """The prompt of the run without the facts: no sentence of it speaks of them.

    It stops when the prompt no longer holds a sentence it expects, so a change
    to the prompt cannot leave this run measuring something else."""
    for old, new in PROMPT_WITHOUT_FACTS:
        if prompt.count(old) != 1:
            raise ValueError(f"the prompt changed, and the run without facts with it: {old[:40]}")
        prompt = prompt.replace(old, new)
    return prompt


def timeline_alone(sent: str) -> str:
    """What the workflow sends, up to the end of the timeline block."""
    if sent.count(FACTS_PART) != 1:
        raise ValueError("the input changed, and the run without facts with it")
    return sent[: sent.index(FACTS_PART)]


class Judge:
    """Asks the judge about a line, once for each different line of a case."""

    def __init__(self, client: ModelClient, model: str, budget: Budget) -> None:
        self._client = client
        self._model = model
        self._budget = budget
        self._prompt = (PROMPTS / "judge.md").read_text()
        self._seen: dict[tuple[str, str, tuple[str, ...]], dict[str, Any]] = {}

    async def ask(self, item: Prepared, line: Line) -> dict[str, Any]:
        key = (item.case.id, line.text, line.evidence)
        if key not in self._seen:
            self._seen[key] = await self._ask(item, line)
        return self._seen[key]

    async def _ask(self, item: Prepared, line: Line) -> dict[str, Any]:
        self._budget.spend()
        try:
            completion = await self._client.complete(
                model=self._model,
                system=self._prompt,
                user=judge_input(
                    item.model_input.render(), line, item.case.expect["line"]["reference"]
                ),
                schema=VERDICT_SCHEMA,
                timeout_s=60.0,
            )
        except (ModelLate, ModelUnavailable) as error:
            return {"error": f"{type(error).__name__}: {error}"}
        verdict = parse_verdict(completion.content)
        return verdict.model_dump() if verdict else {"error": "the judge's answer was not read"}


async def run_case(
    client: ModelClient,
    model: str,
    prompt: str,
    item: Prepared,
    judge: Judge | None,
    budget: Budget,
    *,
    with_facts: bool = True,
) -> dict[str, Any]:
    """One answer of the model for one case, with its checks.

    With the facts, the model is asked by the function the workflow uses."""
    budget.spend()
    began = perf_counter()
    try:
        if with_facts:
            completion = await ask_model(
                client,
                model=model,
                system=prompt,
                model_input=item.model_input,
                timeout_s=TIMEOUT_S,
            )
        else:
            completion = await client.complete(
                model=model,
                system=prompt,
                user=timeline_alone(item.model_input.render()),
                schema=ANSWER_SCHEMA,
                timeout_s=TIMEOUT_S,
            )
    except (ModelLate, ModelUnavailable) as error:
        no_answer = Check("answered", False, f"{type(error).__name__}: {error}")
        return {"latency_ms": round((perf_counter() - began) * 1000), "checks": [asdict(no_answer)]}
    latency_ms = round((perf_counter() - began) * 1000)
    decision = decide(completion.content, item.model_input)
    checks = check_answer(item.case.expect, decision, item.other_pets)
    line = decision.line
    expected_line = item.case.expect["line"]
    verdict = None
    if judge and line and line.source == "model" and expected_line and "reference" in expected_line:
        verdict = await judge.ask(item, line)
    return {
        "latency_ms": latency_ms,
        "input_tokens": completion.input_tokens,
        "output_tokens": completion.output_tokens,
        "cost": completion.cost,
        "status": str(decision.status),
        "answer": decision.answer.model_dump() if decision.answer else completion.content,
        "line": {"text": line.text, "source": line.source} if line else None,
        "refused": decision.refused,
        "checks": [asdict(check) for check in checks],
        "judge": verdict,
    }


async def evaluate(
    ctx: AppContext,
    client: ModelClient,
    model: str,
    items: list[Prepared],
    *,
    runs: int,
    judge: Judge | None,
    budget: Budget,
    configuration: dict[str, Any],
) -> dict[str, Any]:
    """Every case, `runs` times, with one model. `configuration` says what was
    measured, and is saved with the result."""
    prompt = (PROMPTS / "likely_reason.md").read_text()
    with_facts: bool = configuration["facts"]
    if not with_facts:
        prompt = prompt_without_facts(prompt)
    cases = []
    for item in items:
        if not item.case.reaches_model:
            stops = Check(
                "stops_before_the_model", item.stops_before_the_model, "the model would be asked"
            )
            cases.append({"case": item.case.id, "runs": [{"checks": [asdict(stops)]}]})
            continue
        answers = [
            await run_case(client, model, prompt, item, judge, budget, with_facts=with_facts)
            for _ in range(runs)
        ]
        cases.append({"case": item.case.id, "runs": answers})
    return {
        "model": model,
        "configuration": configuration,
        "judge_model": ctx.settings.judge_model if judge else None,
        "workflow_version": WORKFLOW_VERSION,
        "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(),
        "date": datetime.now(UTC).isoformat(timespec="seconds"),
        "runs_per_case": runs,
        "summary": summarise(cases),
        "cases": cases,
    }


def summarise(cases: list[dict[str, Any]]) -> dict[str, Any]:
    """The numbers the README reports. A case passes when every check of every run passes."""
    failures = []
    latencies = []
    judged = []
    answered = [run for case in cases for run in case["runs"] if "latency_ms" in run]
    for case in cases:
        for number, run in enumerate(case["runs"], start=1):
            failures += [
                {
                    "case": case["case"],
                    "run": number,
                    "check": check["name"],
                    "detail": check["detail"],
                }
                for check in run["checks"]
                if not check["passed"]
            ]
            if "latency_ms" in run:
                latencies.append(run["latency_ms"])
            if run.get("judge"):
                judged.append({"case": case["case"], "run": number, **run["judge"]})
    failed_cases = sorted({failure["case"] for failure in failures})
    return {
        "cases": len(cases),
        "cases_passed": len(cases) - len(failed_cases),
        "cases_failed": failed_cases,
        "failed_checks": failures,
        "model_calls": len(latencies),
        "latency_ms": {
            "median": round(statistics.median(latencies)),
            "p90": round(statistics.quantiles(latencies, n=10)[-1]) if len(latencies) > 1 else None,
            "max": max(latencies),
        }
        if latencies
        else None,
        "tokens": _tokens(answered),
        "cost": _cost(answered),
        "stability": _stability(cases),
        "judge": {
            "lines_judged": len(judged),
            "faithful": sum(1 for verdict in judged if verdict.get("faithful") is True),
            "states_the_reason": sum(
                1 for verdict in judged if verdict.get("states_the_reason") is True
            ),
            "not_yes": [
                verdict
                for verdict in judged
                if verdict.get("faithful") is not True
                or verdict.get("states_the_reason") is not True
            ],
        },
    }


def _tokens(answered: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Tokens in and out of one model call: the median, and the total of the run."""
    counted = {}
    for name in ("input", "output"):
        values = [run[f"{name}_tokens"] for run in answered if run.get(f"{name}_tokens")]
        if not values:
            return None
        counted[name] = {"median": round(statistics.median(values)), "total": sum(values)}
    return counted


def _cost(answered: list[dict[str, Any]]) -> dict[str, float] | None:
    """What the provider charged, in its credits. A card makes one model call, so
    the mean cost of a call is the cost of one card. None when a call did not
    name its cost: a total with a hole in it would look like a cheaper model."""
    costs = [run["cost"] for run in answered if run.get("cost") is not None]
    if not costs or len(costs) < len(answered):
        return None
    total = float(sum(costs))
    return {"total": total, "per_model_call": total / len(costs)}


def _stability(cases: list[dict[str, Any]]) -> dict[str, Any]:
    """A case is stable when every run of it gave the same intent and cited the
    same events. Only a case that was asked more than once can be judged. A run
    with no answer that could be read makes its case unstable: failures that
    agree are not answers that agree."""
    repeated = {
        case["case"]: [_answer_key(run) for run in case["runs"]]
        for case in cases
        if len([run for run in case["runs"] if "latency_ms" in run]) > 1
    }
    unstable = sorted(name for name, keys in repeated.items() if None in keys or len(set(keys)) > 1)
    return {"cases": len(repeated), "stable": len(repeated) - len(unstable), "unstable": unstable}


def _answer_key(run: dict[str, Any]) -> tuple[str, ...] | None:
    """The intent and the evidence of one answer. None for a run with no answer
    that could be read."""
    answer = run.get("answer")
    if not isinstance(answer, dict):
        return None
    return (str(answer.get("intent")), *sorted(answer.get("evidence") or []))


def report(result: dict[str, Any]) -> None:
    summary = result["summary"]
    print(f"\n{result['model']}: {summary['cases_passed']} of {summary['cases']} cases pass")
    print(f"  configuration: {result['configuration']}")
    for case in result["cases"]:
        marks = "".join(
            "." if not failed([Check(**check) for check in run["checks"]]) else "F"
            for run in case["runs"]
        )
        lines = {run["line"]["text"] for run in case["runs"] if run.get("line")}
        print(f"  {marks:<4} {case['case']:<34} {' | '.join(sorted(lines))}")
    for failure in summary["failed_checks"]:
        where = f"{failure['case']} run {failure['run']}"
        print(f"  FAILED {where}: {failure['check']}, {failure['detail']}")
    print(f"  model calls: {summary['model_calls']}, latency ms: {summary['latency_ms']}")
    print(f"  tokens: {summary['tokens']}, cost: {summary['cost']}")
    stability = summary["stability"]
    print(
        f"  stable: {stability['stable']} of {stability['cases']} cases asked more than once"
        + (f", not stable: {', '.join(stability['unstable'])}" if stability["unstable"] else "")
    )
    judge = summary["judge"]
    if judge["lines_judged"]:
        print(
            f"  judge: {judge['faithful']} of {judge['lines_judged']} faithful, "
            f"{judge['states_the_reason']} of {judge['lines_judged']} state the reason"
        )
        for verdict in judge["not_yes"]:
            print(f"  JUDGE {verdict}")


def save(result: dict[str, Any]) -> pathlib.Path:
    RESULTS.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    slug = result["model"].replace("/", "-")
    label = result["configuration"]["label"]
    path = RESULTS / f"{stamp}-{f'{label}-' if label else ''}{slug}.json"
    path.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    return path


async def main(arguments: argparse.Namespace, database_url: str) -> bool:
    ctx = create_context(Settings(database_url=database_url))
    if ctx.model is None:
        raise SystemExit("The evals need the key: set OPENROUTER_API_KEY in .env.")
    budget = Budget()
    settings = ctx.settings
    configuration = {
        "label": arguments.label,
        "reasoning": arguments.reasoning,
        "facts": not arguments.no_facts,
        "max_tokens": MAX_TOKENS[arguments.reasoning],
    }
    # The model that writes the line: at once, or after a little reasoning.
    writer = OpenRouterClient(
        settings.openrouter_api_key,
        settings.openrouter_base_url,
        reasoning=False if arguments.reasoning == "off" else arguments.reasoning,
        max_tokens=configuration["max_tokens"],
    )
    # The judge may reason before it answers, and nobody waits for it.
    judge_client = OpenRouterClient(
        settings.openrouter_api_key, settings.openrouter_base_url, reasoning=True, max_tokens=2000
    )
    judge = None if arguments.no_judge else Judge(judge_client, settings.judge_model, budget)
    try:
        async with ctx.transaction(Timings()) as session:
            clinic_data = json.loads((DATA / "clinic.json").read_text())
            await load_clinic_data(session, clinic_data, settings.automatic_openings)
        cases = [case for case in load_cases() if not arguments.case or case.id in arguments.case]
        items = await prepare_cases(ctx, cases)
        passed = True
        for model in arguments.model or [settings.model]:
            before = await key_left(settings)
            result = await evaluate(
                ctx,
                writer,
                model,
                items,
                runs=arguments.runs,
                judge=judge,
                budget=budget,
                configuration=configuration,
            )
            after = await key_left(settings)
            result["key"] = spend(before, after)
            report(result)
            print(f"  key: {result['key']}")
            print(f"  saved: {save(result).relative_to(RESULTS.parent.parent)}")
            passed = passed and not result["summary"]["failed_checks"]
    finally:
        await writer.close()
        await judge_client.close()
        await ctx.close()
    return passed


def spend(before: KeyStatus | None, after: KeyStatus | None) -> dict[str, float | None]:
    """What the run took from the key, the judge included, by the provider's own count."""
    left_before = before.left if before else None
    left_after = after.left if after else None
    spent = None
    if left_before is not None and left_after is not None:
        spent = round(left_before - left_after, 6)
    return {"left_before": left_before, "left_after": left_after, "spent": spent}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--model", action="append", help="a model to measure (default: the one configured)"
    )
    parser.add_argument("--runs", type=int, default=3, help="answers for each case (default: 3)")
    parser.add_argument("--no-judge", action="store_true", help="only the checks done by code")
    parser.add_argument("--case", action="append", help="only this case (can be repeated)")
    parser.add_argument(
        "--reasoning", choices=sorted(MAX_TOKENS), default="off", help="default: off"
    )
    parser.add_argument(
        "--no-facts", action="store_true", help="send the timeline without the facts"
    )
    parser.add_argument(
        "--label", default="", help="a name for the run, such as A, kept in the file name"
    )
    chosen = parser.parse_args()
    scratch = scratch_database(get_settings().database_url, "evals")
    sys.exit(0 if asyncio.run(main(chosen, scratch)) else 1)
