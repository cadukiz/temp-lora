"""T29. The golden file is sound, so an eval that fails is about the model, not the file."""

import json
from typing import Any

import pytest

from app.workflow.intents import Intent
from evals.cases import Case, load_cases
from tests.conftest import DATA

CASES = load_cases()


@pytest.fixture(scope="module")
def clinic() -> dict[str, Any]:
    data: dict[str, Any] = json.loads((DATA / "clinic.json").read_text())
    return data


def records_of(clinic: dict[str, Any], phone: str) -> tuple[set[str], set[str]]:
    """The client ids of the number, and the id of every record that belongs to them."""
    clients = {client["id"] for client in clinic["clients"] if client["phone"] == phone}
    pets = {pet["id"] for pet in clinic["pets"] if pet["client_id"] in clients}
    visits = {visit["id"] for visit in clinic["appointments"] if visit["pet_id"] in pets}
    messages = {m["id"] for m in clinic["messages"] if m["client_id"] in clients}
    return clients, pets | visits | messages


def client_messages_of(case: Case, clinic: dict[str, Any]) -> set[str]:
    """The ids of the messages the client of the case wrote. A written case that
    gives messages replaces the caller's own."""
    if case.written and case.written.messages is not None:
        return {m.id for m in case.written.messages if m.direction == "inbound"}
    clients, _ = records_of(clinic, case.phone)
    return {
        m["id"]
        for m in clinic["messages"]
        if m["client_id"] in clients and m["direction"] == "inbound"
    }


def test_the_file_holds_the_eight_seeded_calls_and_the_written_cases() -> None:
    seeded = [case.id for case in CASES if case.kind == "seeded"]
    written = [case for case in CASES if case.kind == "written"]

    assert seeded == [f"call-{n}" for n in range(1, 9)]
    assert len(written) == 11
    assert all(case.written for case in written)
    assert len({case.id for case in CASES}) == len(CASES)


def test_the_seeded_cases_use_the_numbers_of_the_calls_file() -> None:
    calls = json.loads((DATA / "calls.json").read_text())

    assert {case.id: case.phone for case in CASES if case.kind == "seeded"} == {
        call["call_id"]: call["from"] for call in calls
    }


@pytest.mark.parametrize("case", CASES, ids=lambda case: case.id)
def test_every_id_of_a_case_belongs_to_its_caller(case: Case, clinic: dict[str, Any]) -> None:
    clients, own_records = records_of(clinic, case.phone)
    if case.written:
        assert case.written.client_id in clients
        own_records = own_records | case.written.ids
        every_id = {m["id"] for m in clinic["messages"]}
        assert not case.written.ids & every_id, "a written record has an id of its own"

    assert set(case.expect["evidence_required"]) <= own_records
    if case.reaches_model:
        assert clients, "a case that reaches the model is a number on file"


def test_a_marked_message_is_one_the_client_of_the_case_wrote(clinic: dict[str, Any]) -> None:
    """Only a client message can be marked on a card. An expected id that is a
    note, a visit or a clinic message could never be matched."""
    marked = {
        case.id: set(case.expect["instruction_message_ids"])
        for case in CASES
        if case.reaches_model and case.expect["instruction_message_ids"]
    }

    assert len(marked) == 3, "the control: three cases expect a marked message"
    for case in CASES:
        if case.id in marked:
            assert marked[case.id] <= client_messages_of(case, clinic), case.id


def test_the_cases_cover_every_intent_and_every_kind_of_event_that_is_written() -> None:
    """The seeded calls reach three intents. The written cases reach the others,
    and the two things the first file could not hold: a note and a reminder."""
    intents = {case.expect["intent"] for case in CASES if case.reaches_model}
    written = [case.written for case in CASES if case.written]

    assert intents == {intent.value for intent in Intent}
    assert sum(1 for item in written if item.calls) == 3
    assert any(m.automated for item in written for m in item.messages or ())


@pytest.mark.parametrize("case", CASES, ids=lambda case: case.id)
def test_every_expectation_is_one_the_workflow_can_give(case: Case) -> None:
    expect = case.expect
    line = expect["line"]

    assert expect["model_status"] in ("ready", "skipped")
    if not case.reaches_model:
        assert (expect["model_status"], expect["intent"], line) == ("skipped", None, None)
        return
    assert expect["intent"] in [intent.value for intent in Intent]
    assert isinstance(expect["instruction_message_ids"], list)
    assert (line is None) == (expect["intent"] == "other")
    assert (expect["model_status"] == "skipped") == (expect["intent"] == "other")
    if line:
        by_code = expect["intent"] in ("no_request", "billing_question")
        assert line["written_by"] == ("code" if by_code else "model")
        if not by_code:
            assert line["reference"]
