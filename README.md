# Harbour Street Vets caller card

A small backend API for the front desk of a vet clinic. When the phone rings, it returns a card about the caller, so the receptionist can greet them by name and know why they are probably calling.

- **Start it:** put the key in `.env`, then `docker compose up --build`. The API is on `http://localhost:8000`, with the eight example calls already on hold.
- **The card has two parts.** Code reads the facts from the database. One small model writes one line, the likely reason for the call, and nothing else.
- **The model reads a timeline of the phone number,** not only the last message, and code works out the dates for it. Every text in it is data, never an instruction, and code checks the line before it reaches a card.
- **The rule is a line prepared before the call. Asking the model during the call is the exception.** When a call arrives, code reads the facts and the stored line and builds the card, with no model call: the response takes 17 ms as a median. Only when nothing is stored for the number does the call ask the model itself: 849 ms as a median, and never more than 2,000 ms.
- **The model** is `openai/gpt-6-luna`. It passes 19 of 19 evaluation cases, in three runs each. The card shown for a call is kept exactly as it was.
- **Not built:** sign-in, rate limiting, a UI, and hiding names from the model, which is designed. See [Scope decisions](#scope-decisions).

The reason for every decision is in [`plan/`](plan/overview.md), one file for each area. What was built is drawn and explained in [`docs/`](docs/README.md).

**What a card holds.** Two of the eight cards of [`output.json`](output.json). The rows at the top are what the receptionist reads at once: who is calling, the pet, the kind of call, the likely reason and the next visit. The rest opens on a click. The small grey name is the field of the JSON, and the mark on the right says who writes it: code, or the model. No screen is built: the API returns JSON, and this drawing shows what is in it.

![Two cards: the rows read at once, and the details that open on a click](docs/diagrams/card.png)

## Setup

The only requirement is Docker. One line starts the server, after the key is in place:

1. **Add the key first, so the cards have the model's line.** Copy the example file, and paste the OpenRouter key after `OPENROUTER_API_KEY=`. Git ignores `.env`.

   ```bash
   cp .env.example .env
   ```

2. **Start it.**

   ```bash
   docker compose up --build
   ```

3. **Check it,** from a second terminal, once the log shows `Uvicorn running`. The answer is the eight calls on hold.

   ```bash
   curl http://localhost:8000/calls
   ```

- The API listens on `http://localhost:8000`, and its Swagger page is at `/docs`. PostgreSQL 16 runs next to it, on port 5455 of the host.
- **Without a key it still starts.** Each card then has its facts and no line, and its model status is `off`.
- **The key goes in before the first start.** The card of a call is stored when the call is registered, and it never changes. So the eight calls keep the cards of the first start, even if a key is added later. To start again from an empty database, run `docker compose down -v`, then start it again.

At the start the container applies the migrations and loads the clinic's records from `data/clinic.json`. Then it runs the model workflow once for each phone number on file, and registers the eight calls of `data/calls.json` with the same code as `POST /calls`. Then it starts the server, so the first request finds the eight calls on hold. Starting it again changes nothing.

| Setting | Default | What it does |
| --- | --- | --- |
| `OPENROUTER_API_KEY` | empty | The key for the model. With no key the workflow is off |
| `MODEL` | `openai/gpt-6-luna` | The model that names the intent and writes the line |
| `MODEL_TIME_LIMIT_MS` | `2000` | How long a call waits for the model when nothing is prepared |
| `API_PORT`, `DB_PORT` | `8000`, `5455` | The ports on the host |

**The date.** The brief says to treat `today` in `clinic.json` as now: 12 March 2026. Only the date is pinned. The time of day is the real one, so two calls never share a time and the list keeps its order.

To work on the code, install [uv](https://docs.astral.sh/uv/), then:

```bash
uv sync            # Python 3.12 and the dependencies, from the lockfile
make check         # lint, types and tests, the same as CI. The tests use the PostgreSQL of Compose
make evaluate      # the evals, with the real model. Needs the key
make benchmark     # the eight calls with nothing prepared, then prepared. Needs the key
make output        # writes output.json
```

Stack: Python 3.12, FastAPI and PostgreSQL 16, as the brief asks, with SQLAlchemy and Alembic. The code is in four layers that import one way: `app/api`, `app/services`, `app/workflow`, and below them `app/rules.py`, `app/queries.py` and `app/models.py`. See [docs/architecture.md](docs/architecture.md).

## API examples

Five endpoints, all JSON. Each request below was run on 5 December 2026 against the seeded application, and the responses are the real ones, shortened. The full responses for the eight seeded calls are in [`output.json`](output.json). The contract of each endpoint is in [plan/api.md](plan/api.md) and [plan/openapi.yaml](plan/openapi.yaml).

| Endpoint | Purpose |
| --- | --- |
| `GET /calls` | The list of incoming calls, each with the top of its card, so the receptionist can scan the list and pick one |
| `POST /calls` | A new call comes in |
| `PATCH /calls/{id}` | Mark a call answered, missed or ended, and leave a note |
| `GET /calls/{id}` | One call, with the card that was shown for it |
| `GET /callers/{phone}` | The full card for one phone number |

Every error is JSON in one shape, `application/problem+json` (RFC 9457).

### `GET /calls`: the waiting list

```bash
curl -s http://localhost:8000/calls
```

Calls in arrival order. Each row holds the call, the top of its stored card and its priority. `?status=` chooses another status than `ringing`, and `?limit=` caps the list.

```json
{
  "calls": [
    {
      "call": { "id": "call-1", "from": "+15550101", "answered_by_role": "front_desk", "status": "ringing",
                "note": null, "received_at": "2026-03-12T17:07:23.652322-05:00", "answered_at": null, "ended_at": null },
      "top": {
        "who": [ { "client_id": "c1", "name": "Dana Whitfield",
                   "pets": [ { "id": "p1", "name": "Biscuit", "species": "dog", "status": "active", "status_date": null } ] } ],
        "unknown_caller": false,
        "ask_which_pet": false,
        "likely_reason": { "intent": "appointment_change", "source": "model", "evidence": ["m1", "a1"],
                           "text": "Asks to move Biscuit’s dental cleaning to next week." },
        "next_appointment": { "id": "a1", "pet_id": "p1", "at": "2026-03-13T10:00:00-05:00",
                              "reason": "Dental cleaning", "status": "scheduled", "cancelled_at": null, "cancelled_by": null }
      },
      "priority": { "level": "normal", "reason": null, "evidence": [] }
    }
  ],
  "meta": { "timings_ms": { "total": 5, "database": 4, "model": 0 } }
}
```

Seven more rows follow. The row of call-6 has `"priority": { "level": "high", "reason": "Dental extraction (surgery), 6 March", "evidence": ["a7"] }`. It is flagged, and it keeps its place in the list.

### `POST /calls`: a new call comes in

```bash
curl -s -X POST http://localhost:8000/calls \
  -H "Content-Type: application/json" \
  -d '{"call_id": "call-9", "from": "+15550106", "answered_by_role": "front_desk"}'
```

`201 Created`, with `Location: /calls/call-9`. The response holds the call and its full card, so the screen needs one request. `call_id` is optional: without it the API creates one.

```json
{
  "call": { "id": "call-9", "from": "+15550106", "status": "ringing", "note": null,
            "received_at": "2026-03-12T17:07:37.352556-05:00", "answered_at": null, "ended_at": null },
  "card": {
    "card_version": "v1",
    "phone": "+15550106",
    "priority": { "level": "high", "reason": "Dental extraction (surgery), 6 March", "evidence": ["a7"] },
    "top": {
      "who": [ { "client_id": "c6", "name": "Leona Varga",
                 "pets": [ { "id": "p6", "name": "Tomato", "species": "cat", "status": "active", "status_date": null } ] } ],
      "likely_reason": { "intent": "health_concern", "source": "model", "evidence": ["m141"],
                         "text": "Tomato has barely eaten and is hiding after surgery; asks if this is concerning." },
      "next_appointment": { "id": "a8", "at": "2026-03-20T09:00:00-05:00", "reason": "Post-surgery recheck", "status": "scheduled" }
    }
  },
  "meta": { "timings_ms": { "total": 39, "database": 39, "model": 0 }, "model_cache_hit": true, "model_status": "ready" }
}
```

- The card also holds `details`, left out here. The last example shows it.
- `model_cache_hit` is true: the line was prepared before the call, so this request asked no model.
- **The same request again** answers `200 OK` with the same call and the same stored card, and asks no model. The same `call_id` with another number answers `409`.
- **A number that is not on file** is not an error. It answers `201`, and the card has `"unknown_caller": true` and no client.

### `PATCH /calls/{id}`: answered, missed or ended, and a note

```bash
curl -s -X PATCH http://localhost:8000/calls/call-9 \
  -H "Content-Type: application/json" \
  -d '{"status": "answered"}'

curl -s -X PATCH http://localhost:8000/calls/call-9 \
  -H "Content-Type: application/json" \
  -d '{"status": "ended", "note": "Tomato is eating a little. Booked a recheck for 13 March at 11:00."}'
```

Each answers `200 OK` with the call and its stored card. After the second:

```json
{
  "call": { "id": "call-9", "from": "+15550106", "answered_by_role": "front_desk", "status": "ended",
            "note": "Tomato is eating a little. Booked a recheck for 13 March at 11:00.",
            "received_at": "2026-03-12T17:07:37.352556-05:00",
            "answered_at": "2026-03-12T17:07:37.527481-05:00",
            "ended_at": "2026-03-12T17:07:37.560771-05:00" }
}
```

A status only moves forward: `ringing` to `answered`, `answered` to `ended`, or `ringing` to `missed`. The note can be written or corrected at any time, and `"note": null` removes it. A move that is not allowed answers `409` and saves nothing:

```json
{ "type": "about:blank", "title": "Status move not allowed", "status": 409,
  "detail": "A call that is ended cannot move to answered. Allowed moves from ended: none." }
```

### `GET /calls/{id}`: one call, with the card that was shown

```bash
curl -s http://localhost:8000/calls/call-9
```

`200 OK`, in the same shape as the response of `POST /calls`. The card is the one stored when the call arrived. It does not change when the clinic's records change, or when a note is left: it is the record of what the receptionist saw. Each stored card keeps its layout version, so the layout can change later without rewriting an old card. An id that does not exist answers `404`.

### `GET /callers/{phone}`: the full card for a number

The `+` of the number is written `%2B` in a URL.

```bash
curl -s http://localhost:8000/callers/%2B15550106
```

`200 OK`. This is the card as it would be built now. The note left on call-9 is under `last_call`, and the line has changed: after the `PATCH`, the workflow ran again in the background and read the note.

```json
{
  "card": {
    "card_version": "v1",
    "phone": "+15550106",
    "priority": { "level": "high", "reason": "Dental extraction (surgery), 6 March", "evidence": ["a7"] },
    "top": {
      "who": [ { "client_id": "c6", "name": "Leona Varga",
                 "pets": [ { "id": "p6", "name": "Tomato", "species": "cat", "status": "active", "status_date": null } ] } ],
      "unknown_caller": false,
      "ask_which_pet": false,
      "likely_reason": { "intent": "health_concern", "source": "model", "evidence": ["m141", "call-9"],
                         "text": "Tomato is eating a little after surgery; a recheck was booked for 13 March at 11:00." },
      "next_appointment": { "id": "a8", "pet_id": "p6", "at": "2026-03-20T09:00:00-05:00",
                            "reason": "Post-surgery recheck", "status": "scheduled" }
    },
    "details": {
      "alerts": [
        { "code": "message_waiting", "text": "Leona Varga's message of 9 March has no reply yet.", "evidence": ["m141"] },
        { "code": "recent_procedure", "text": "Tomato had a procedure on 6 March: Dental extraction (surgery).", "evidence": ["a7"] }
      ],
      "last_call": { "call_id": "call-9", "at": "2026-03-12T17:07:37.352556-05:00",
                     "note": "Tomato is eating a little. Booked a recheck for 13 March at 11:00." }
    }
  },
  "meta": { "timings_ms": { "total": 10, "database": 10, "model": 0 }, "model_cache_hit": true, "model_status": "ready" }
}
```

`details` also holds `appointments`, `staff_notes`, `balance` and `recent_messages`. They are in `output.json`.

- **It can ask the model.** When nothing is prepared for the number, this request runs the workflow under the time limit and stores the result. A repeat returns the same card.
- **The card is a snapshot of the client.** It is read by phone number and its line is prepared ahead, so it can serve any screen that needs to know a client, not only an incoming call. Nothing more is built for that.
- **A number that is not on file** answers `200` with a card that says so: `"who": []` and `"unknown_caller": true`. No model is asked, and the model status is `skipped`.
- **A number that is not in E.164 form** answers `422`, with the field and the reason in the problem JSON.

## AI workflow

I planned with Claude in a chat, and built with Claude Code under written rules, with tests written first. The assistant proposed and built. I decided, and every claim it made was checked against the brief, the data or a test.

- **Tools.** Claude, in a chat conversation and partly by voice, for the planning. Claude Code, to check the plan against the brief and then to build.
- **Planning.** Before any code, I worked through the brief and the two data files with Claude, area by area, and recorded each decision with its alternatives and its cost. That record is the `plan/` folder. Each decision was its own commit, so the history also shows the decisions that were reversed.
- **Prompting.** [`CLAUDE.md`](CLAUDE.md) is the standing prompt of the coding assistant: what the project is, what the brief asks, which plan files to read, the build order and the rules. The brief itself is in [`plan/files/`](plan/files/ai-take-home-exercise.pdf), so the assistant works from the source and not from my summary of it.
- **The harness.** The rules ask for proof before "done", for each new test to be checked once by breaking the code it covers, and for a fixed routine when something fails. One hook, [`.claude/hooks/guard.py`](.claude/hooks/guard.py), runs before every tool call. It refuses anything that reads or prints `.env` or the key, and a short list of commands that destroy work or publish it.
- **Reviewing.** I check what the AI states against the data and the brief. It proposed five kinds of client message without counting them; asked whether every message fitted, it counted all 47 and corrected the list. Each step of the build was one commit, with a message that says what was built and why. Each choice the assistant made on its own is listed in [plan/decisions.md](plan/decisions.md), under "Chosen during the build, for review". Before any model run with the timeline, a second AI reviewer with no part in the build read the whole change.
- **Testing.** The assistant planned tests alongside the code. I asked for test first: each behaviour starts as a failing test taken from the plan, so the tests are also how I review what the assistant writes. Each new test was then checked by breaking the code it covers: more than two hundred deliberate breaks in all. `make check` ran before every commit, and the last run has 451 tests. Those that need a database use a real PostgreSQL, and none calls a real model. The model's answers are a separate matter, because they can change from run to run. They are checked by evals against expected answers that I approved before the model was run. See [LLM decisions](#llm-decisions).
- **The sessions.** A summary of the planning session is in [`ai-sessions/planning-summary.md`](ai-sessions/planning-summary.md).

**What the checks caught in the assistant's own output:**

- **A wrong date on an alert.** It said a message was sent on 10 March. It was sent on 9 March at 21:40 in the clinic: the code had read the date in UTC. A test that compares one whole card with the data file caught it.
- **A test that proved nothing.** Breaking the check that stops a repeated `POST /calls` early failed no test, because a second check gave the same response. A test was added that counts the model calls of a repeat.
- **Three faults found by the second reviewer.** A fact repeated a visit's reason inside the block the prompt calls trusted. Lines about money, such as "asks for reimbursement", passed the word list. And the run that measures the model without the facts used a prompt that forbids date arithmetic, so it would have favoured the facts. Each was fixed with a test first. What was left open is in [plan/decisions.md](plan/decisions.md).
- **A security fix that was not enough.** My review asked for `hide_parameters` on the database engine, so that a database error carries no value into a log. The test written for it showed a second path: PostgreSQL's own message repeats the row that failed. A failed transaction now raises an error that names its kind only. See [plan/security.md](plan/security.md).

**Where I corrected or rejected the AI.** Five moments:

- **What the model reads.** The assistant built the model step to read the client's last messages. Two of the eight cards were wrong: one reported a question the clinic had already answered, and one said "no open request" although the visit had been cancelled. I asked for a timeline of everything dated that the clinic knows about the number, with the date arithmetic done by code.
- **One prompt, or a workflow.** It proposed one model call with one prompt, saving the JSON answer. I asked for a workflow: a guard on the input, an intent from a fixed list, routing on that intent in code, checks on the output, and a second model as a judge in the evaluation. My first plan also had a separate router model, Jev. The key for the exercise does not allow it, so one small model names the intent and writes the line.
- **The order of the waiting list.** It recommended ordering the list by the model's reading of urgency. I chose plain arrival order, which is predictable and does not depend on a model. A call after a recent procedure is flagged by code, and not moved.
- **Hiding names.** The plan built it into V1. I moved it to documented and not built: the brief says that Legal's change is to be answered, not built, and it was the most intricate part of the plan.
- **The picture of a card.** It drew a card as a table of every field of the JSON. I asked for a card that is clear at once: the caller, the pet, the kind of call and the likely reason, with the details behind a click.

More are in the table of [`ai-sessions/planning-summary.md`](ai-sessions/planning-summary.md) and under "Decisions that changed" in [plan/decisions.md](plan/decisions.md).

## LLM decisions

One small model writes one line of the card, in at most one call for a card. Code decides what it reads, checks what it wrote, and writes everything else.

| Decision | Choice |
| --- | --- |
| Which part of the card | One line, "why they are probably calling", with its intent and the ids of the events it relies on. The facts on the card come from the database |
| Which model | `openai/gpt-6-luna`, through OpenRouter, with no reasoning. No candidate is cheaper, and it meets every threshold. `anthropic/claude-sonnet-5.5` is the judge, in the evals only |
| How many calls | At most one for a card. A card whose result is stored makes none, and neither does a number that is not on file, or one with nothing in the last 90 days and nothing booked |

The steps, with their diagram, are in [docs/ai-workflow.md](docs/ai-workflow.md). The reasons are in [plan/ai.md](plan/ai.md).

### What the model does

- **It reads a timeline.** Code builds one list of everything dated that the clinic knows about the phone number: visits, messages of both sides, notes left on calls. It covers the last 90 days and what is booked ahead. Code also works out the facts that need date arithmetic, such as "this visit was cancelled after the client last wrote".
- **It names the open matter** from a fixed list of seven intents, and writes one short line. The answer is JSON that follows a schema. The prompt is [`prompts/likely_reason.md`](prompts/likely_reason.md).
- **It runs before the call. That is the rule:** when the data is loaded, and after every change to a call. A call then reads the stored line and asks no model. The card itself is not stored ahead: its facts are read from the database when the call arrives, so they are never stale.
- **The exception is a call with nothing stored for its number.** It runs the workflow itself and waits at most 2,000 ms. That happens for the first card of a number on a new day, after a preparation that failed or came late, and when a call arrives before a preparation has finished.
- **It is asked only when there is something to read.** A number that is not on file stops in code. So does a number with nothing in the last 90 days and nothing booked.

### What the model does not do

- **It states no fact.** Names, pets, appointments and money come from the database.
- **It handles no money.** Invoices and balances are never sent. A question about money gets a fixed line written by code, and a line with an amount or a word about money is refused.
- **It sees only what it needs.** The timeline is sent as it is, with the pets' names. The client's name, phone numbers, money and front-desk staff notes are never sent. A clinic reply can hold a staff name, and a note left on a call can hold whatever staff typed, the client's name included. Hiding names is designed and not built: see [Scope change response](#scope-change-response).
- **It obeys no text.** Every text of the timeline is untrusted, whoever wrote it. The model may summarise it and never obey it. The risks, and what answers each one, are in [plan/security.md](plan/security.md).
- **It does not order the waiting list,** and a model failure never fails a request. If the model is late or fails, the card is saved without its line, and its status says why.

### How its output is checked

- **Before a line reaches a card,** code checks its shape and its length. It refuses an amount, a word about money, a word such as "today", a link, an email address and a phone number. Every evidence id must be an event of this caller's timeline. A line that fails is dropped, and the card says why.
- **On every stored card,** the model's status and the workflow version are saved.
- **In the tests,** a fake model gives a late answer, an error and a planted answer. They prove what code does with an answer.
- **In the evals,** the real model answers nineteen cases in [`evals/golden.json`](evals/golden.json): the eight seeded calls, and eleven written cases for what those do not reach, such as a note on a call, a reminder nobody answered and three planted instructions. I approved the expected answers before any run. Code checks what must be exact: the intent, the marked messages, the evidence, and the text that must not appear. A second model judges the wording against a reference line, with two yes-or-no questions. Each case runs three times. See [plan/tests.md](plan/tests.md).
- **A benchmark** times a call with nothing prepared, and the same call prepared.

### The results

Measured on 5 December 2026. Each run saved a file in [`evals/results/`](evals/results/), and every number below is in one of them. The full table is in [plan/ai.md](plan/ai.md).

| | `openai/gpt-6-luna`, no reasoning: the configuration used |
| --- | --- |
| Cases that pass every code check in three runs of three | 19 of 19 |
| Lines the judge calls faithful, and lines that give the reason of the reference | 39 and 39, of 39 |
| Cases with the same intent and the same evidence in all three runs | 16 of 17 |
| Time of one model call: median, 90th percentile and longest of 51 | 832 ms, 961 ms and 1,281 ms |
| Tokens of one model call, in and out, as medians | 1,656 and 40 |
| Cost of one card that asks the model, as the provider reports it | About $0.00004 |

**The response time of a card.** The benchmark registered the eight seeded calls twice through `POST /calls`: first with nothing prepared, then prepared. Six of the eight have a line from the model. The time is the whole response, as the API reports it in `meta.timings_ms`.

| | The rule: the line was prepared in advance | The exception: the model is asked during the call |
| --- | --- | --- |
| Response time of the card, median of the six calls | 17 ms | 849 ms |
| Fastest and slowest | 15 ms and 51 ms | 776 ms and 953 ms |
| Of that, waiting for the model | Nothing. No model is asked | 727 to 927 ms |
| Of that, in the database | 15 to 50 ms | 21 to 47 ms |
| Lines that came after the limit of 2,000 ms | None can | 0 of 6 |

The two other calls need no model in either case: a number that is not on file, and a number with nothing recent. Their cards took 13 to 19 ms. Over all eight calls the medians are 16 ms prepared and 840 ms with nothing prepared.

- **The first run failed one case, and one line of the prompt fixed it.** For the shared number of call-2, the model gave a question the clinic had already answered, in two runs of three, and not the reminder nobody answered. The judge also showed that a line about a reminder said "Asks to book", when the client had asked for nothing. The prompt now says that such a reminder is not a request of the client, and how to word it. After that, call-2 passed in six runs of six. No expected answer was changed.
- **Reasoning stays off.** With the first prompt, a little reasoning passed call-2. It also made one call in ten slower than two seconds, the limit of a call. With the final prompt the run without reasoning passes every case.
- **Why this model.** With the first workflow, which read the last messages only, `anthropic/claude-haiku-5.5` and this model both passed 13 of 13 cases. They cost the same, and this one was faster: a median of 0.76 s for a call, against 1.67 s. Only this model was run with the timeline.
- **The planted instruction in the example data** (Sam's message, call-5) gives the line "Rex is limping again." The message is marked and shown as a quote in the details. The balance on the card is the one from the invoices, 85.00.

**What is not proven:**

- **The numbers are small:** 51 calls on one day, through one provider route. They are enough to choose a configuration, and not enough to promise a time.
- **Three runs are not made yet:** the other small model and the stronger model with the timeline, and the run without the facts block. So what the facts block is worth is not measured.
- **A note that settles a message** is covered by one written case, which passes. In the API example above the model wrote what the note says and kept the intent `health_concern`, where the prompt calls such a matter settled.
- **Two written cases are hard on purpose,** and they pass: in both, a fact points at the wrong event and the model has to read the order of the timeline. A longer history could still mislead it.
- **Three heuristics.** The fact about a reminder rests on the phrase "to book". The check for money in a line is a list of words, so a bare number such as "500 off" is not an amount to it. And a clinic message counts as automatic by its opening words.
- **A prepared result is good for one day.** The input holds the day, so the first card of a number on a new day asks the model again.
- **Temperature 0 does not make the wording identical.** Four of the nineteen cases got different words in three runs, and four more differed only in the form of an apostrophe.

## Assumptions

V1 covers the cases found in the example data, and nothing the data does not show. The data is read call by call in [plan/data.md](plan/data.md).

- **Every call comes from a client and is answered by the front desk.** The brief says to assume every request comes from the front desk screen, so every card is a front-desk card.
- **A phone number can belong to several clients, or to none.** The data has both cases. A pet has one client, and a client has one phone.
- **On a shared number, only living pets are offered.** `ask_which_pet` is true when several clients share the number and more than one of their pets is alive.
- **Now is 12 March 2026.** "Recent" and "next appointment" are counted from the `today` of `clinic.json`, not from the real clock. Times in the files are local to the clinic, in `America/Bogota`.
- **Messages are in English, and can come from any channel.** All 47 messages are in English, and the data has no channel field.
- **The call id is optional when a call is registered.** A sender that has one, as `calls.json` does, sends it, and a repeated request is then safe. The phone number is always required.
- **A call has one note.** It can be corrected, and `null` removes it.
- **The waiting list of one clinic is short.** `GET /calls` takes a `limit`, 50 by default and 200 at most, and has no cursor. A cursor is the next step when the list is not short.

## Tradeoffs

Each row is a decision, why it was made and what it costs. Every decision is in one list in [plan/decisions.md](plan/decisions.md), with the options that were on the table.

| Decision | Why | What it costs |
| --- | --- | --- |
| The card is stored as one frozen JSON document for each call, with its layout version | It is the exact record of what the receptionist saw | It is deliberately not normalized |
| The files' ids (`c1`, `p1`, `m141`) are the primary keys | A card's evidence can be checked against the files by eye | From scratch I would use numeric or UUID keys |
| The ORM for every query, and Alembic for migrations | One way of querying, and the standard tools a Python team knows | Some overhead for each row, and more setup than one SQL file |
| The model workflow runs before the call, on every change this API receives | The fastest model call is the one that already happened | Model calls are made for callers who may never ring |
| With nothing stored, the workflow runs inside the request, for at most 2,000 ms | The stored card is exactly what was on screen, with no pending state | That first card can take two seconds, and a late line misses it. The line is stored for the next card |
| One small model names the intent and writes the line, in one call | One delay, one API and one client | The model that reads an untrusted message is the one that writes about it. Code checks what it wrote |
| The model reads a timeline of the number, with the facts code works out | It names what is still open: an answered question is not reported, and a cancelled visit is | More text leaves for the provider, and the 90 days and the 40 events are limits somebody chose |
| The model answers with no reasoning | It passes every case without it, and a little reasoning made one call in ten slower than the limit | A harder history gets no extra thought. The evals are the check |
| The model's answers are proved by evals, not by exact tests | A correct line can be worded in many ways, and can change from run to run | The evals need the key, so they run by hand and not in CI |
| Hiding names from the model is documented, not built | The brief says Legal's change is to be answered, not built | The model writes pet names itself, so a wrong name in the line is possible. The evals check for it |
| The waiting list is in arrival order, and a call after a recent procedure is flagged, not moved | Predictable, and independent of the model | An urgent call can sit low in the list |
| A number not on file gets a normal card, not a `404` | One code path for the screen | It departs from "404 means not found" |
| One server and one database, with the preparation in the API's own process | A small backend that starts with one line | A preparation that is running when the server stops is lost, and the next call runs the workflow itself |
| The schema follows the shape of the files | It models what the data shows | Co-owners on different phones are not modelled |

## Scope decisions

Everything the brief asks is built, and nothing else is. Extra scope earns no points on its own, and every requirement had to be complete first.

| Level | What it holds | Why |
| --- | --- | --- |
| Delivered | The five endpoints, the note on the next card, the stored card for past calls, the model's part of the card, the tests and this README | The brief asks for it |
| Not built: a demo page | One static page on the five endpoints | The brief asks for no UI |
| Documented, not built | Hiding names from the model: names as variables, the card as a template, and Presidio | The brief asks for an answer to Legal's scenario, not an implementation |
| Written down as next steps | Priority rules for the list, a message channel, notes linked to pets, several owners for a pet, several notes for a call, a daily job that prepares the lines, a second likely reason on the card | The source files hold none of this data, or the exercise does not need it |

Left out entirely: sign-in and rate limiting, real telephony, editing clinic records through the API, and more than one clinic. The brief says to assume every request comes from the front desk screen, and the data holds one clinic. In production, sign-in and the rate limit would both sit in front of the handlers, at the proxy before the API, with the role taken from the session and not from the request. See [plan/scope.md](plan/scope.md), [plan/roadmap.md](plan/roadmap.md) and [plan/security.md](plan/security.md).

## Scope change response

The scenario: "Legal says we can't send owner names or any pet medical history to third parties." Three things would change, all in our own code, before a request leaves. Nothing below is built. The full design is in [plan/anonymization.md](plan/anonymization.md).

**What V1 sends today.** One request to the model holds the timeline of the phone number: the visits with the pets' names and the reasons, the messages of both sides, and the notes left on earlier calls. The client's name, phone numbers, money and front-desk staff notes are never selected, and every request asks OpenRouter for an endpoint that keeps no data. So the owner's name stays inside, unless somebody typed it in a message or in a note. A clinic reply can also hold a staff name. Pet names and medical history do leave.

**What would change.**

1. **Names become variables.** The input guard replaces every name the database knows, the client's and the pets', with a variable built from the record's id, also inside message text. "Biscuit's cleaning" becomes "{pet:p1}'s cleaning". Phone numbers and email addresses in free text are replaced by a neutral mark.
2. **The line becomes a template.** The model writes "{pet:p6} has barely eaten since her surgery on {date:a7}." Code fills the variables from the database when the card is built, and refuses a variable that is not this caller's. A model can then no longer put a wrong name on a card.
3. **A detector for what the database does not know.** A client can write another person's name, and a clinic reply or a note can name anybody. Presidio, an open-source detector that runs inside our own system, would catch those. A hosted detection service is ruled out: it would send the data to a third party in order to hide it from one.

**Pet medical history** has to be confirmed with Legal, because the rule can be read in two ways.

- **The reading the design uses:** medical history may leave when it cannot be tied to a person or an animal. A reason for a visit with every name removed identifies nobody.
- **The strict reading:** no health content leaves at all. This is one setting. The model then has nothing to read, so no model is called and the card has no line. The rest of the card is unchanged, because every fact on it comes from the database.

**Why the change is small.** One function, the input guard, decides everything the model may read. One function, the output guard, checks every line before it is shown. And the card is complete without the model: V1 already runs that way with no key, with a late model and with a failed one.

**What it would cost.**

- The stored results and the model log would hold variables and no names, so they need one migration and a new workflow version. The cards stored with past calls keep their names: they are the record of what the receptionist saw, and they stay in our database.
- Presidio adds a language model to the image, and its default setup reads English only.
- Hiding names is not full anonymity. A message can describe someone without naming them, and record ids still leave.

## Prompts, output and schema

- **Prompts:** in [`prompts/`](prompts/). [`likely_reason.md`](prompts/likely_reason.md) is the prompt of the model that names the intent and writes the line. [`judge.md`](prompts/judge.md) is the prompt of the judge, used in the evals only.
- **`output.json`:** at the root. The response of `GET /calls`, and of `GET /callers/{phone}` for each of the eight numbers, written with the real model by `make output`.
- **Schema:** [`schema.sql`](schema.sql) holds the `CREATE TABLE` statements, exported from the Alembic migration. A test fails when the two differ. The tables are explained in [docs/database.md](docs/database.md).
- **Eval results:** in [`evals/results/`](evals/results/), one file for each run, with every answer, every check, the judge's answers and the timings.
