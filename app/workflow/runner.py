"""The workflow: the steps, called in order. Plain functions and one small class (D38).

It runs in three parts, so that no database connection is held while a model is
asked:

1. `start`, inside the caller's session: the input guard, the skip check and the
   stored-result check.
2. `finish`, with no session: the model step, the routing and the output guard,
   under a time limit.
3. `save`, inside the caller's session: the record of the model step.
"""

import asyncio
import hashlib
import json
import logging
from dataclasses import dataclass
from datetime import datetime
from time import perf_counter
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app import queries
from app.models import LlmCall, ModelStatus
from app.queries import CallerRecords
from app.timings import Timings
from app.workflow import WORKFLOW_VERSION
from app.workflow.client import Completion, ModelClient, ModelLate
from app.workflow.input_guard import ModelInput, build_input
from app.workflow.intents import Intent
from app.workflow.line import Line, Refused
from app.workflow.model_step import ModelAnswer, ask_model, parse_answer
from app.workflow.output_guard import check_line
from app.workflow.routing import route

logger = logging.getLogger(__name__)

STEP = "likely_reason"
# A stored result with one of these outcomes is used again for the same input.
REUSED = (ModelStatus.READY, ModelStatus.SKIPPED)


@dataclass(frozen=True)
class ModelLog:
    """One run of the model step, as `llm_calls` records it. It holds no input."""

    input_hash: str
    model: str
    outcome: ModelStatus
    latency_ms: int
    client_id: str | None
    input_tokens: int | None = None
    output_tokens: int | None = None
    output: dict[str, Any] | None = None


@dataclass(frozen=True)
class Outcome:
    """What the workflow produced for one card."""

    status: ModelStatus
    line: Line | None = None
    # The ids of the client messages to mark on the card: they seem to give instructions.
    flagged: frozenset[str] = frozenset()
    cache_hit: bool = False
    # The model step to record, when one ran for this card.
    log: ModelLog | None = None


@dataclass(frozen=True)
class Decision:
    """What steps 5 and 6 make of one raw answer of the model."""

    status: ModelStatus
    line: Line | None = None
    # The answer as the model gave it. None when it could not be read.
    answer: ModelAnswer | None = None
    # Why the answer was refused, when it was.
    refused: str | None = None
    # The ids of the client messages to mark on the card.
    flagged: frozenset[str] = frozenset()


def decide(content: str, model_input: ModelInput) -> Decision:
    """Read the raw answer of the model, route it, and check its line.

    The evals run this same function on every answer, so they judge what
    production would show.
    """
    try:
        answer = parse_answer(content)
    except Refused as refused:
        return Decision(ModelStatus.INVALID, refused=str(refused))
    try:
        line = route(answer, model_input)
        if line is not None and line.source == "model":
            check_line(line, model_input)
    except Refused as refused:
        return Decision(ModelStatus.INVALID, answer=answer, refused=str(refused))
    status = ModelStatus.READY if line else ModelStatus.SKIPPED
    return Decision(status, line, answer, flagged=_flagged(answer, model_input))


@dataclass(frozen=True)
class Question:
    """An input with no stored result: the model has to be asked."""

    model_input: ModelInput
    input_hash: str
    client_id: str | None


class Workflow:
    def __init__(
        self,
        *,
        client: ModelClient | None,
        model: str,
        system_prompt: str,
        sessions: async_sessionmaker[AsyncSession],
        hard_limit_s: float,
        procedure_words: tuple[str, ...],
        booking_phrases: tuple[str, ...],
    ) -> None:
        self._client = client
        self._model = model
        self._system_prompt = system_prompt
        self._sessions = sessions
        # The two word lists the facts need (app/config.py).
        self._procedure_words = procedure_words
        self._booking_phrases = booking_phrases
        # No call to the model waits longer than this, whoever is waiting.
        self._hard_limit_s = hard_limit_s
        self._background: set[asyncio.Task[None]] = set()

    async def start(
        self, session: AsyncSession, records: CallerRecords, now: datetime
    ) -> Outcome | Question:
        """Steps 1 to 3. Most cards are decided here, without a model call."""
        if self._client is None:
            return Outcome(ModelStatus.OFF)
        model_input = build_input(
            records,
            now,
            procedure_words=self._procedure_words,
            booking_phrases=self._booking_phrases,
        )
        if not model_input.timeline:
            # Nothing to read: the number is not on file, or it has nothing in the
            # last ninety days and nothing booked.
            return Outcome(ModelStatus.SKIPPED)
        input_hash = self._hash(model_input)
        stored = await queries.find_stored_result(session, input_hash, REUSED)
        if stored is not None:
            return _from_stored(stored)
        only_client = records.clients[0].id if len(records.clients) == 1 else None
        return Question(model_input, input_hash, only_client)

    async def finish(
        self,
        started: Outcome | Question,
        *,
        time_limit_ms: int | None,
        timings: Timings | None = None,
    ) -> Outcome:
        """Steps 4 to 6, when the model has to be asked. Waits at most the time limit.

        A late answer does not hold the card. It is kept when it arrives, so the
        next card for the same input has it. With no time limit, as in a
        preparation, only the model call's own limit applies.
        """
        if isinstance(started, Outcome):
            return started
        began = perf_counter()
        task = asyncio.create_task(self._model_steps(started))
        wait_s = None if time_limit_ms is None else time_limit_ms / 1000
        done, _ = await asyncio.wait({task}, timeout=wait_s)
        waited_ms = round((perf_counter() - began) * 1000)
        if timings is not None:
            timings.model_ms += waited_ms
        if done:
            return task.result()
        self._keep(asyncio.create_task(self._save_when_it_arrives(task)))
        late = ModelLog(
            started.input_hash, self._model, ModelStatus.LATE, waited_ms, started.client_id
        )
        return Outcome(ModelStatus.LATE, log=late)

    async def save(self, session: AsyncSession, outcome: Outcome, *, call_id: str | None) -> None:
        """Step 7. Record the model step, when one ran. The line itself goes on the card."""
        log = outcome.log
        if log is None:
            return
        await queries.insert_llm_call(
            session,
            call_id=call_id,
            client_id=log.client_id,
            step=STEP,
            input_hash=log.input_hash,
            model=log.model,
            workflow_version=WORKFLOW_VERSION,
            outcome=log.outcome,
            latency_ms=log.latency_ms,
            input_tokens=log.input_tokens,
            output_tokens=log.output_tokens,
            output=log.output,
        )

    async def drain(self) -> None:
        """Wait for the late answers that are still on their way. Used at shutdown."""
        while self._background:
            await asyncio.gather(*self._background, return_exceptions=True)

    async def _model_steps(self, question: Question) -> Outcome:
        """Ask the model, route its answer and check its line. It never raises:
        a model failure gives a status, not an error (plan/request-flow.md)."""
        assert self._client is not None
        began = perf_counter()

        def log(
            outcome: ModelStatus,
            completion: Completion | None = None,
            output: dict[str, Any] | None = None,
        ) -> ModelLog:
            return ModelLog(
                input_hash=question.input_hash,
                model=self._model,
                outcome=outcome,
                latency_ms=round((perf_counter() - began) * 1000),
                client_id=question.client_id,
                input_tokens=completion.input_tokens if completion else None,
                output_tokens=completion.output_tokens if completion else None,
                output=output,
            )

        try:
            completion = await ask_model(
                self._client,
                model=self._model,
                system=self._system_prompt,
                model_input=question.model_input,
                timeout_s=self._hard_limit_s,
            )
        except ModelLate:
            return Outcome(ModelStatus.LATE, log=log(ModelStatus.LATE))
        except Exception as error:
            # The provider failed, or the client has a bug. Either way the card is
            # saved without its line. Only the kind of error is recorded.
            logger.warning("model step failed: %s", type(error).__name__)
            failed = log(ModelStatus.ERROR, output={"error": type(error).__name__})
            return Outcome(ModelStatus.ERROR, log=failed)

        decision = decide(completion.content, question.model_input)
        if decision.answer is None or decision.status is ModelStatus.INVALID:
            invalid = log(ModelStatus.INVALID, completion, {"refused": decision.refused})
            return Outcome(ModelStatus.INVALID, log=invalid)
        line, status = decision.line, decision.status
        stored = {
            "intent": line.intent if line else Intent.OTHER,
            "instruction_message_ids": sorted(decision.flagged),
            "text": line.text if line else None,
            "source": line.source if line else None,
            "evidence": list(line.evidence) if line else [],
        }
        return Outcome(status, line, decision.flagged, log=log(status, completion, stored))

    async def _save_when_it_arrives(self, task: asyncio.Task[Outcome]) -> None:
        """Keep an answer that came after the time limit. It belongs to no call."""
        outcome = await task
        try:
            async with self._sessions() as session, session.begin():
                await self.save(session, outcome, call_id=None)
        except Exception as error:
            # Only the kind of error: a database error can repeat the row that failed,
            # and this row holds the line.
            logger.warning("a late answer could not be saved: %s", type(error).__name__)

    def _keep(self, task: asyncio.Task[None]) -> None:
        self._background.add(task)
        task.add_done_callback(self._background.discard)

    def _hash(self, model_input: ModelInput) -> str:
        """A hash of exactly what the model would be sent, with the workflow version.

        So a result is used again only for the same instructions, the same input
        and the same model. A new event in the timeline changes the hash, and so
        does a new day.
        """
        sent = {
            "workflow": WORKFLOW_VERSION,
            "model": self._model,
            "system": self._system_prompt,
            "user": model_input.render(),
        }
        return hashlib.sha256(json.dumps(sent, sort_keys=True).encode()).hexdigest()


def _from_stored(stored: LlmCall) -> Outcome:
    output = stored.output or {}
    line = None
    if output.get("text"):
        line = Line(
            Intent(output["intent"]), output["text"], output["source"], tuple(output["evidence"])
        )
    flagged = frozenset(output.get("instruction_message_ids", []))
    return Outcome(ModelStatus(stored.outcome), line, flagged, cache_hit=True)


def _flagged(answer: ModelAnswer, model_input: ModelInput) -> frozenset[str]:
    """The messages the model named, and only messages that clients of this number wrote.

    An id of anything else marks nothing: a mark can only land on a message of this caller.
    """
    return frozenset(answer.instruction_message_ids) & frozenset(model_input.client_message_ids)
