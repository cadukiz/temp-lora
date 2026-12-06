# API contract

Five endpoints, all returning JSON, all assumed to be called from the front desk screen. The same contract is written as an OpenAPI file in [openapi.yaml](openapi.yaml).

| Endpoint | Purpose | Success |
| --- | --- | --- |
| `POST /calls` | A new call comes in | 201, or 200 for a repeat |
| `GET /calls` | The waiting list | 200 |
| `GET /calls/{id}` | One call, with the card that was shown for it | 200 |
| `PATCH /calls/{id}` | Mark a call answered, missed or ended, and leave a note | 200 |
| `GET /callers/{phone}` | The card for one phone number | 200 |

## Conventions

- **Ids:** the ids from the source files are used as they are, for example `call-1` and `c6`.
- **Phone numbers:** E.164 format, for example `+15550106`. In a URL path the `+` is written as `%2B`.
- **Timestamps:** ISO 8601 with the clinic's offset, for example `2026-03-13T10:00:00-05:00`.
- **Errors:** one JSON shape for every error, following RFC 9457: `type`, `title`, `status` and `detail`.
- **Audience:** every card is built for the front desk. See D5 below.
- **Timings:** each response reports the time spent in total, in the database and in the model, and whether the cache was hit.

## POST /calls

Registers a new call and builds its card.

- **Request:** `from` and `answered_by_role` are required. `call_id` is optional. This is the same shape as a row of `calls.json`, so the seed and a live call use the same path. The role is stored; the card is always the front-desk card.
- **The call id:** when the sender supplies a `call_id`, it is used and it makes a repeated request safe. When it is left out, the API creates one and returns it.
- **The phone number is always required.** The id identifies the call; the number identifies the caller.
- **201:** a new call. The response holds the call and its card, so the screen needs one request.
- **200:** the same `call_id` with the same number was sent before. The response holds the existing call and the card that was already saved. Nothing new is created and the model is not called again.
- **409:** the same `call_id` with a different number.
- **422:** a missing field or a badly formed phone number.

A number that matches no client is not an error. The call is registered and its card says the number is not on file.

## GET /calls

Returns the waiting list.

- **Default:** the calls that are still ringing.
- **`status` filter:** `ringing`, `answered`, `missed` or `ended`.
- **`limit`:** 50 by default, 200 at most.
- **Order:** arrival order, the call that started ringing first at the top.
- **Each row:** the call's own fields, plus the short top part of its card and its priority, so the receptionist can scan the list and pick one. A call whose pet had a recent procedure is flagged as high priority, and stays in its place. See D41.

## GET /calls/{id}

Returns one call with the card exactly as it was shown.

- **200:** the call and its stored card.
- **404:** no call has that id.

The card is the frozen snapshot taken when the call arrived. It does not change when the clinic's records change later.

## PATCH /calls/{id}

Updates a call.

- **Request:** a new `status`, a `note`, or both.
- **Status moves:** `ringing` to `answered`, `answered` to `ended`, or `ringing` to `missed`. A status only moves forward.
- **409:** any other move. The response lists the moves that are allowed from the current status.
- **Note:** from 1 to 500 characters. It can be written or corrected at any time, whatever the status. Sending `null` removes it.
- **Both at once:** a status and a note in one request are saved together. When the move is refused, the note is not saved either.
- **404:** no call has that id.
- **422:** an unknown status value, a note that is empty or too long, a field that cannot be changed, or a body with nothing to change.

The note appears on the next card for the same phone number. It is stored on the call and never changes a stored card.

## GET /callers/{phone}

Returns the card for a phone number as it would be built now, including the latest note left on an earlier call.

The model's line comes from the prepared result. With no result prepared, the workflow runs on the spot, under the same time limit as a call.

- **200:** the card, with the `meta` of the request, like every other response. A number that matches no client returns a card saying the number is not on file.
- **422:** a badly formed phone number.

## Decisions

### D11 A number not on file is not an error

- **Decision:** an unknown number gets a normal card that says so, with status 200 or 201, and no model call.
- **Why:** a stranger calling is an ordinary event for a receptionist. The screen keeps one code path, and a note left on that call still shows on the next call from the same number.
- **Alternatives considered:** 404.
- **Trade-off accepted:** it departs from "404 means not found". The resource is the card for a number, and every number has one.

### D24 Registering a call is idempotent

- **Decision:** a `call_id` supplied by the sender is the idempotency key, as described under `POST /calls`. The id is optional: without one, the API creates it.
- **Why:** phone systems retry. A retry must not create a second card or a second model call.
- **Alternatives considered:** a required `call_id`, which a simple client could not provide; an id always created by the API, which would lose the ids in `calls.json` and the protection against retries.
- **Trade-off accepted:** a request sent without a `call_id` cannot be recognised as a repeat, so sending it twice creates two calls.

### A status only moves forward

- **Decision:** each move is one conditional update that succeeds only from the expected status.
- **Why:** two requests at the same moment cannot both answer the same call. One succeeds and the other gets a 409.
- **Alternatives considered:** reading the status first and then writing, which lets two requests race.

### D5 Every card is built for the front desk

- **Decision:** in V1 every card is a front-desk card. Staff notes marked `vet_only` are filtered out in the database query, so they never reach a card, a prompt or a log.
- **Why:** all eight seeded calls are answered by the front desk, and the brief says to assume every request comes from the front desk screen. The assumption is that a client's call always reaches the front desk first.
- **The role field:** `answered_by_role` is stored with the call and validated, but it never widens what a card shows. A call sent with another role still gets the front-desk card. A test proves it.
- **Alternatives considered:** building the card for whatever role the request names. The role arrives in the request body, so anything able to register a call could then read vet-only notes by naming itself a vet.
- **Trade-off accepted:** the receptionist takes a call without the vet's context, and there is no vet view.
- **Next step:** a vet view, with the role taken from a signed-in session. See the [roadmap](roadmap.md).

### D8 The waiting list is in arrival order

- **Decision:** the list is ordered by arrival, oldest first. No rule moves a call. One rule flags a call: see D41.
- **Why:** it is predictable, fair and simple to explain, and it does not depend on the model.
- **Alternatives considered:**
  - A full priority order based on the model's reading of urgency.
  - One hard-coded rule in V1: a caller whose pet had surgery in the last 14 days goes to the top. It was adopted and then dropped. Matching the word "surgery" in an appointment's reason also matches a visit that only mentions a surgery, such as a preparation visit, and fixing that properly adds more than V1 should carry. The rule came back as a flag that does not move the call. See D41.
- **Trade-off accepted:** an urgent call can sit low in the list. Each row still shows the top part of its card and its priority, so an urgent call can be seen without opening it.
- **Next step:** call priority is the first item of the V2 [roadmap](roadmap.md), with the rules named so far and the way to test them.

### D41 A recent procedure flags the call

- **Decision:** a call whose pet had a procedure in a completed visit of the last 14 days is flagged as high priority, with the details of the procedure. The call is not moved in the list.
- **Why:** the brief asks for a list the receptionist can scan to pick a call. Reading completed visits only avoids matching a visit that just mentions a surgery. A flag costs little when it is wrong, because the order does not change.
- **How:** code reads the appointments. No model is asked. The rule and the fields are in [card.md](card.md).
- **Alternatives considered:** asking a model whether a visit was a procedure, which is kept for V2; ordering the list by priority.
- **Trade-off accepted:** a procedure written with a word outside the configured list is missed.

### The card of a number can be read at any time

- **Decision:** `GET /callers/{phone}` with no result prepared runs the workflow on the spot, under the same time limit as a call.
- **Why:** the read never fails and never waits beyond the limit, and the screen has no pending state.
- **Alternatives considered:** returning the facts at once and marking the line as pending.
- **Trade-off accepted:** a read can make a model call.

### The latest note, from any earlier call

- **Decision:** the card shows the latest note left on any earlier call from the number, read at the moment of the request.
- **Why:** a later call with no note, such as a missed call, must not hide an older note.
- **Alternatives considered:** showing only the note of the most recent earlier call.
- **Trade-off accepted:** an old note stays visible until a newer one replaces it.

### Clients are not created here

- **Decision:** registering a new client is outside this API. It only reads the clinic's records.
- **Why:** the brief asks for five endpoints, and none creates a client.
- **Alternatives considered:** a flow that creates a client from an unknown call.
- **Trade-off accepted:** an unknown caller stays unknown until the clinic's own system adds them.

## Still to decide

- Whether `PATCH` also records which client the caller turned out to be, on a number shared by two clients. The recommendation in [card.md](card.md) is no, for V1.
- The fields of the card's details. They are recommended in [card.md](card.md) and written in the OpenAPI file.
