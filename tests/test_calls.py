"""The four call endpoints: register, list, read and update. Tests T6, T7 and T13."""

import asyncio

import pytest
from httpx import AsyncClient

DANA = "+15550101"
LEONA = "+15550106"


async def register(api: AsyncClient, call_id: str | None, phone: str = DANA) -> dict:
    body = {"from": phone, "answered_by_role": "front_desk"}
    if call_id is not None:
        body["call_id"] = call_id
    response = await api.post("/calls", json=body)
    assert response.status_code == 201, response.text
    return response.json()["call"]


def assert_problem(response, status: int) -> dict:
    """Every error has one JSON shape (RFC 9457)."""
    assert response.status_code == status, response.text
    assert response.headers["content-type"] == "application/problem+json"
    problem = response.json()
    assert problem["status"] == status
    assert problem["type"] == "about:blank"
    assert problem["title"]
    assert problem["detail"]
    return problem


# --- POST /calls -------------------------------------------------------------------------


async def test_a_new_call_is_registered_as_ringing(api: AsyncClient) -> None:
    response = await api.post(
        "/calls", json={"call_id": "call-1", "from": DANA, "answered_by_role": "front_desk"}
    )

    assert response.status_code == 201
    assert response.headers["content-type"] == "application/json"
    assert response.headers["location"] == "/calls/call-1"
    assert response.json()["call"] == {
        "id": "call-1",
        "from": DANA,
        "answered_by_role": "front_desk",
        "status": "ringing",
        "note": None,
        "received_at": "2026-03-12T09:00:01-05:00",
        "answered_at": None,
        "ended_at": None,
    }


async def test_a_call_without_an_id_gets_one(api: AsyncClient) -> None:
    first = await register(api, None)
    second = await register(api, None)

    assert first["id"] and second["id"]
    assert first["id"] != second["id"]
    assert (await api.get(f"/calls/{first['id']}")).json()["call"] == first


async def test_registering_twice_with_the_same_id_returns_the_same_call(api: AsyncClient) -> None:
    """T6. A phone system retries. A retry must not create a second call."""
    first = await register(api, "call-1")

    again = await api.post(
        "/calls", json={"call_id": "call-1", "from": DANA, "answered_by_role": "front_desk"}
    )

    assert again.status_code == 200
    assert again.json()["call"] == first
    listed = (await api.get("/calls")).json()["calls"]
    assert [row["call"]["id"] for row in listed] == ["call-1"]


async def test_the_same_id_with_another_number_is_refused(api: AsyncClient) -> None:
    """T6."""
    await register(api, "call-1", DANA)

    response = await api.post(
        "/calls", json={"call_id": "call-1", "from": LEONA, "answered_by_role": "front_desk"}
    )

    problem = assert_problem(response, 409)
    assert "call-1" in problem["detail"]
    assert (await api.get("/calls/call-1")).json()["call"]["from"] == DANA


async def test_two_registrations_at_once_create_one_call(api: AsyncClient) -> None:
    body = {"call_id": "call-1", "from": DANA, "answered_by_role": "front_desk"}

    responses = await asyncio.gather(api.post("/calls", json=body), api.post("/calls", json=body))

    assert sorted(r.status_code for r in responses) == [200, 201]
    assert responses[0].json()["call"] == responses[1].json()["call"]


@pytest.mark.parametrize(
    "body",
    [
        {"answered_by_role": "front_desk"},
        {"from": DANA},
        {"from": "555-0101", "answered_by_role": "front_desk"},
        {"from": "+1555", "answered_by_role": "front_desk"},
        {"from": DANA, "answered_by_role": "janitor"},
        {"call_id": "", "from": DANA, "answered_by_role": "front_desk"},
        {"call_id": "a/b", "from": DANA, "answered_by_role": "front_desk"},
        {"from": DANA, "answered_by_role": "front_desk", "status": "ended"},
    ],
    ids=[
        "no number",
        "no role",
        "number not E.164",
        "number too short",
        "unknown role",
        "empty id",
        "id with a slash",
        "a field that does not exist",
    ],
)
async def test_a_badly_formed_call_is_refused(api: AsyncClient, body: dict) -> None:
    """T13."""
    problem = assert_problem(await api.post("/calls", json=body), 422)

    assert problem["errors"], "the problem says which field is wrong"
    assert (await api.get("/calls")).json()["calls"] == []


async def test_a_body_that_is_not_json_is_refused_as_problem_json(api: AsyncClient) -> None:
    response = await api.post(
        "/calls", content="not json", headers={"content-type": "application/json"}
    )
    assert_problem(response, 422)


# --- GET /calls --------------------------------------------------------------------------


async def test_the_waiting_list_is_in_arrival_order(api: AsyncClient) -> None:
    """A2, D8. The ids are chosen so that sorting by id would give another order."""
    for call_id in ("call-b", "call-c", "call-a"):
        await register(api, call_id)

    response = await api.get("/calls")

    assert response.status_code == 200
    assert [row["call"]["id"] for row in response.json()["calls"]] == ["call-b", "call-c", "call-a"]


async def test_the_list_shows_ringing_calls_unless_asked_otherwise(api: AsyncClient) -> None:
    for call_id in ("call-1", "call-2", "call-3"):
        await register(api, call_id)
    await api.patch("/calls/call-2", json={"status": "answered"})
    await api.patch("/calls/call-3", json={"status": "missed"})

    async def ids(query: str) -> list[str]:
        return [row["call"]["id"] for row in (await api.get(f"/calls{query}")).json()["calls"]]

    assert await ids("") == ["call-1"]
    assert await ids("?status=ringing") == ["call-1"]
    assert await ids("?status=answered") == ["call-2"]
    assert await ids("?status=missed") == ["call-3"]
    assert await ids("?status=ended") == []


async def test_the_list_is_limited(api: AsyncClient) -> None:
    for number in range(3):
        await register(api, f"call-{number}")

    limited = (await api.get("/calls?limit=2")).json()["calls"]

    assert [row["call"]["id"] for row in limited] == ["call-0", "call-1"]


@pytest.mark.parametrize("query", ["?status=paused", "?limit=0", "?limit=201", "?limit=many"])
async def test_a_bad_filter_is_refused(api: AsyncClient, query: str) -> None:
    """T13."""
    assert_problem(await api.get(f"/calls{query}"), 422)


# --- GET /calls/{id} ---------------------------------------------------------------------


async def test_a_call_is_read_by_its_id(api: AsyncClient) -> None:
    registered = await register(api, "call-1")

    response = await api.get("/calls/call-1")

    assert response.status_code == 200
    assert response.json()["call"] == registered


async def test_an_unknown_call_is_not_found(api: AsyncClient) -> None:
    await register(api, "call-1")

    for response in (
        await api.get("/calls/call-9"),
        await api.patch("/calls/call-9", json={"status": "answered"}),
        await api.patch("/calls/call-9", json={"note": "Nobody there."}),
    ):
        problem = assert_problem(response, 404)
        assert "call-9" in problem["detail"]


async def test_an_unknown_path_answers_with_problem_json(api: AsyncClient) -> None:
    """A6. Every response is JSON, also for a path that does not exist."""
    assert_problem(await api.get("/nothing-here"), 404)
    assert_problem(await api.delete("/calls/call-1"), 405)


# --- PATCH /calls/{id} -------------------------------------------------------------------


async def test_a_call_is_answered_then_ended(api: AsyncClient) -> None:
    """T7. Each move sets its own time.

    The test clock moves one second each time it is read. The preparation that
    runs after the first change reads it once, at 09:00:03, so the call ends at
    09:00:04.
    """
    await register(api, "call-1")

    answered = await api.patch("/calls/call-1", json={"status": "answered"})
    ended = await api.patch("/calls/call-1", json={"status": "ended"})

    assert answered.status_code == 200
    assert answered.json()["call"]["status"] == "answered"
    assert answered.json()["call"]["answered_at"] == "2026-03-12T09:00:02-05:00"
    assert answered.json()["call"]["ended_at"] is None
    assert ended.status_code == 200
    assert ended.json()["call"]["status"] == "ended"
    assert ended.json()["call"]["answered_at"] == "2026-03-12T09:00:02-05:00"
    assert ended.json()["call"]["ended_at"] == "2026-03-12T09:00:04-05:00"
    assert (await api.get("/calls/call-1")).json()["call"] == ended.json()["call"]


async def test_a_missed_call_has_an_end_and_no_answer(api: AsyncClient) -> None:
    """T7."""
    await register(api, "call-1")

    missed = (await api.patch("/calls/call-1", json={"status": "missed"})).json()["call"]

    assert missed["status"] == "missed"
    assert missed["answered_at"] is None
    assert missed["ended_at"] == "2026-03-12T09:00:02-05:00"


MOVES_TO = {"answered": ["answered"], "missed": ["missed"], "ended": ["answered", "ended"]}


@pytest.mark.parametrize(
    ("current", "target", "allowed"),
    [
        ("ringing", "ended", "answered, missed"),
        ("answered", "answered", "ended"),
        ("answered", "missed", "ended"),
        ("missed", "answered", "none"),
        ("missed", "ended", "none"),
        ("missed", "missed", "none"),
        ("ended", "answered", "none"),
        ("ended", "missed", "none"),
        ("ended", "ended", "none"),
    ],
)
async def test_a_forbidden_move_is_refused_and_changes_nothing(
    api: AsyncClient, current: str, target: str, allowed: str
) -> None:
    """T7. A status only moves forward. The answer lists the moves that are allowed."""
    await register(api, "call-1")
    for step in MOVES_TO.get(current, []):
        assert (await api.patch("/calls/call-1", json={"status": step})).status_code == 200
    before = (await api.get("/calls/call-1")).json()["call"]
    assert before["status"] == current

    response = await api.patch("/calls/call-1", json={"status": target, "note": "Not saved."})

    problem = assert_problem(response, 409)
    assert problem["detail"].endswith(f"Allowed moves from {current}: {allowed}.")
    assert (await api.get("/calls/call-1")).json()["call"] == before


async def test_of_two_answers_at_once_only_one_succeeds(api: AsyncClient) -> None:
    """T7. The move is one conditional update, so two requests cannot both answer."""
    await register(api, "call-1")

    responses = await asyncio.gather(
        api.patch("/calls/call-1", json={"status": "answered"}),
        api.patch("/calls/call-1", json={"status": "answered"}),
    )

    assert sorted(r.status_code for r in responses) == [200, 409]


async def test_a_note_is_left_and_corrected_whatever_the_status(api: AsyncClient) -> None:
    await register(api, "call-1")

    first = await api.patch("/calls/call-1", json={"note": "Wants a morning slot."})
    await api.patch("/calls/call-1", json={"status": "answered"})
    both = await api.patch(
        "/calls/call-1", json={"status": "ended", "note": "Moved the cleaning to 17 March."}
    )
    after = await api.patch("/calls/call-1", json={"note": "Moved the cleaning to 18 March."})

    assert first.json()["call"]["note"] == "Wants a morning slot."
    assert first.json()["call"]["status"] == "ringing"
    assert both.json()["call"]["note"] == "Moved the cleaning to 17 March."
    assert both.json()["call"]["status"] == "ended"
    assert after.json()["call"]["note"] == "Moved the cleaning to 18 March."
    assert after.json()["call"]["status"] == "ended"


async def test_a_status_move_keeps_the_note_and_null_removes_it(api: AsyncClient) -> None:
    await register(api, "call-1")
    await api.patch("/calls/call-1", json={"note": "Wants a morning slot."})

    moved = await api.patch("/calls/call-1", json={"status": "answered"})
    removed = await api.patch("/calls/call-1", json={"note": None})

    assert moved.json()["call"]["note"] == "Wants a morning slot."
    assert removed.status_code == 200
    assert removed.json()["call"]["note"] is None


async def test_a_note_of_500_characters_is_kept_whole(api: AsyncClient) -> None:
    await register(api, "call-1")

    response = await api.patch("/calls/call-1", json={"note": "x" * 500})

    assert response.status_code == 200
    assert response.json()["call"]["note"] == "x" * 500


@pytest.mark.parametrize(
    "body",
    [
        {"note": "x" * 501},
        {"note": ""},
        {"status": "ringing"},
        {"status": "paused"},
        {},
        {"note": 7},
        {"from": "+15550106"},
    ],
    ids=[
        "note too long",
        "empty note",
        "back to ringing",
        "unknown status",
        "nothing to change",
        "note that is not text",
        "a field that cannot change",
    ],
)
async def test_a_badly_formed_update_is_refused(api: AsyncClient, body: dict) -> None:
    """T13."""
    registered = await register(api, "call-1")

    assert_problem(await api.patch("/calls/call-1", json=body), 422)
    assert (await api.get("/calls/call-1")).json()["call"] == registered
