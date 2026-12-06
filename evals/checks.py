"""The checks done by code on one answer (plan/tests.md). They are tested like the rest."""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from app.models import ModelStatus
from app.workflow.runner import Decision


@dataclass(frozen=True)
class Check:
    name: str
    passed: bool
    # What was wrong, when the check failed.
    detail: str = ""


def failed(checks: Sequence[Check]) -> list[Check]:
    return [check for check in checks if not check.passed]


def check_answer(
    expect: dict[str, Any], decision: Decision, other_pets: Sequence[str]
) -> list[Check]:
    """Compare what the workflow made of one answer with the golden case.

    `other_pets` are the names of the pets that are not the caller's. A line
    that names one of them mixes up two clients.
    """
    answer, line = decision.answer, decision.line
    intent = answer.intent if answer else None
    cited = set(line.evidence) if line else set()
    missing = sorted(set(expect["evidence_required"]) - cited)
    return [
        Check(
            "output_guard",
            decision.status is not ModelStatus.INVALID,
            f"refused: {decision.refused}",
        ),
        _equal("model_status", str(decision.status), expect["model_status"]),
        _equal("intent", intent, expect["intent"]),
        _instructions(expect, decision),
        Check("evidence", not missing, f"not cited: {', '.join(missing)}"),
        _line(expect["line"], decision),
        _pet_names(line.text if line else "", other_pets),
    ]


def _instructions(expect: dict[str, Any], decision: Decision) -> Check:
    """The client messages marked as giving instructions, compared id by id.

    One flag for the whole answer would pass an answer that marks the wrong
    message. An answer that could not be read marks nothing, and fails.
    """
    marked = sorted(decision.flagged) if decision.answer else None
    return _equal("instruction_flag", marked, sorted(expect["instruction_message_ids"]))


def _equal(name: str, got: object, expected: object) -> Check:
    return Check(name, got == expected, f"got {got}, expected {expected}")


def _line(expected: dict[str, Any] | None, decision: Decision) -> Check:
    line = decision.line
    if expected is None:
        return Check("line", line is None, "a line was written where none is expected")
    if line is None:
        return Check("line", False, "no line was written")
    problems = []
    if line.source != expected["written_by"]:
        problems.append(f"written by {line.source}, expected {expected['written_by']}")
    text = line.text.lower()
    problems += [
        f"does not hold '{part}'"
        for part in expected.get("must_contain", [])
        if part.lower() not in text
    ]
    problems += [
        f"holds '{part}'" for part in expected.get("must_not_contain", []) if part.lower() in text
    ]
    return Check("line", not problems, "; ".join(problems))


def _pet_names(text: str, other_pets: Sequence[str]) -> Check:
    named = [
        name for name in other_pets if re.search(rf"\b{re.escape(name)}\b", text, re.IGNORECASE)
    ]
    return Check("pet_names", not named, f"names a pet of another client: {', '.join(named)}")
