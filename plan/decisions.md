# Decisions and trade-offs

Every decision in one list: what was chosen, the options that were on the table, the reason, and what the choice costs.

- Each section names the plan file that holds the detail.
- Ids such as D11 match the index in [overview.md](overview.md). A row without an id is a decision that the plan states without a number.
- A row is decided unless its first column says otherwise.

## Scope and stack

Detail in [scope.md](scope.md).

| Id | Decision | Options on the table | Why this one | What it costs |
| --- | --- | --- | --- | --- |
| D16 | Python 3.12, FastAPI and PostgreSQL 16 | Flask. Another stack, with a justification in the README | The brief names this stack. FastAPI defines the card once as a typed model, which validates it, documents it and exports its structure | Nothing against the brief |
| | Three levels of scope: V1 is the brief, V1.1 is added only if V1 is complete, V2 is written down | Building everything that was designed. Delivering the minimum with no roadmap | The brief says that extra scope earns nothing and that every requirement must be complete | Several designs are shown on paper and not in code |
| D28 | V1 covers the cases found in the example data | Designing for cases the data does not hold | The eight calls and the records behind them define what the card must handle | A kind of case that is not in the data is listed in the roadmap, not built |
| D20 | One static demo page, in V1.1, built last | No UI at all, which is what the brief asks | It shows the behaviour to people who do not read JSON | It earns no points, and is one more thing to keep working |
| D40 | Hiding names from the models is documented, not built. V1 sends pet names and message text as they are | Building it in V1, which was the plan until 5 December. Dropping it from the documentation as well | The brief says that Legal's change is to be answered, not built. It was the most intricate part of the plan | The model writes pet names itself, so a wrong name on line 2 is possible. The evaluation checks for it |

## Data model

Detail in [database.md](database.md).

| Id | Decision | Options on the table | Why this one | What it costs |
| --- | --- | --- | --- | --- |
| D17 | The schema follows the shape of the files: the phone is on the client, and a pet has one client | Join tables for several phones per client and several owners per pet | It models what the data shows. The shared-number card already covers a household on one phone | A pet with two owners on different phones is not modelled |
| D4 | Two clients can share a phone number. The number gets one card that lists both and asks which pet the call is about | One client per phone. Guessing the most recent client | The data has two clients on one number, and a number that matches nobody. The system does not know who is holding the phone | The receptionist has to ask who is calling |
| D21 | The ids of the files, such as `c1` and `m141`, are the primary keys | Numeric or UUID keys, with the original id in a unique column. That would be the choice in a system designed from scratch | Every card lists the records it relied on, so a card can be checked against the file by eye. No translation at load | Text ids do not sort usefully, so nothing is ordered by id |
| | Every timestamp is zone-aware, and the clinic row holds the zone name | Local timestamps without a zone, as in the files | Read as UTC, a message sent on Monday at 21:40 would be reported as Tuesday | Every database connection sets the clinic's time zone |
| D3 | The card of each call is stored as one frozen JSON document. A trigger refuses any update | Rebuilding the card from current data. Normalized card tables | The brief asks to see the card the receptionist saw for any past call. Only a stored copy stays correct after the records change | The snapshot is deliberately not normalized |
| D29 | Each stored card records the model's status, one of six values | Computing the status for the response only. Reading it back from the model log | A past card must say whether the model's line was there, and why not when it was missing | The same fact is also in the model log |
| D22 | A table of card layout versions, with the version id on each stored card. *Under review: a version number on the card is recommended as simpler* | A version constant in code. An active flag on versions | Stored cards are frozen, so old cards keep old layouts, and a reader needs to know which layout a card follows | One more table to keep in step with the code |
| D31 | Each card stores a workflow version | A prompt version and a model name on the card. A table of workflow versions | The line is the product of several parts. A prompt version alone does not identify what produced it | To know which model wrote a line, one reads the workflow definition or the log |
| D23 | The design never depends on how a message arrived | A `channel` column | The data has no channel field. A message could be an SMS, an email, a chat or a voice transcription | No channel on a message, because there is no data to fill it |
| D24, D27 | Registering a call is idempotent on its call id, and the id is optional | A required call id. An id always created by the API. A key built from the number and the time | Phone systems retry. A retry must not create a second card or a second model call | A request sent without a call id cannot be recognised as a repeat |
| D10 | Alembic for migrations | One `schema.sql` applied once. Numbered SQL files with a small custom runner | It is the standard tool in Python teams, with versioned and reversible changes | More setup than one SQL file |
| D10 | The ORM for every query, with plain SQL as a documented fallback for one measured bottleneck | Plain SQL for every query | About ten queries, all indexed lookups. One way of querying keeps the code small | Some ORM overhead per row on the card read |

## API

Detail in [api.md](api.md).

| Id | Decision | Options on the table | Why this one | What it costs |
| --- | --- | --- | --- | --- |
| D11 | A number not on file gets a normal card that says so, with status 200 and no model call | A 404, with the problem JSON shape | A stranger calling is an ordinary event. The screen keeps one code path, a note left on that call still shows on the next one, and `output.json` must hold all eight numbers | It departs from "404 means not found" |
| | Registering a new client is outside this API. It only reads the clinic's records | A flow that creates a client from an unknown call | The brief asks for five endpoints, and none creates a client | An unknown caller stays unknown until the clinic's own system adds them |
| | A status only moves forward, and each move is one conditional update | Reading the status first and then writing | Two requests at the same moment cannot both answer the same call. One succeeds and the other gets a 409 | None found |
| D5 | Every card is a front-desk card. Vet-only notes are filtered out in the database query | Building the card for the role named in the request | The role arrives in the request body, so anything able to register a call could read vet-only notes by naming itself a vet | The receptionist takes the call without the vet's context, and there is no vet view |
| D8 | The waiting list is in arrival order | Ordering by the model's reading of urgency. One hard-coded rule that moved a caller to the top, which was adopted and then dropped | It is predictable, fair, simple to explain, and independent of the model | An urgent call can sit low in the list |
| D41 | A call whose pet had a procedure in a completed visit of the last 14 days is flagged as high priority, with the details of the procedure. The call is not moved | Asking a model whether a visit was a procedure, which is kept for V2. Ordering the list by priority | The brief asks for a list the receptionist can scan to pick a call. Reading completed visits only avoids matching a visit that just mentions a surgery | A procedure written with a word outside the configured list is missed |
| | `GET /callers/{phone}` with no result prepared runs the workflow on the spot, under the same time limit as a call | Returning the facts at once and marking the line as pending | The read never fails and never waits beyond the limit. No pending state for the screen | A read can make a model call |
| | The card shows the latest note left on any earlier call, read at the moment of the request | Showing only the note of the most recent earlier call | A later call with no note, such as a missed call, must not hide an older note | An old note stays visible until a newer one replaces it |
| D15 | On a shared number, a call does not record which client it was. *Recommended* | A client field on the call | Nothing in the brief needs it, and the note says in words who called | No structured link from a call to one of the two clients |

## The card

Detail in [card.md](card.md).

| Id | Decision | Options on the table | Why this one | What it costs |
| --- | --- | --- | --- | --- |
| D25, D26 | The top has three lines, in this order: who is calling, why they are probably calling, the next appointment. Line 1 shows each pet, with a flag and a date for a pet that died | None weighed | It is what a receptionist can read in two seconds before picking up | Everything else is below the top, for during the call |
| D12 | Money is a fact in the details, never in the top, and never written by a model. *Recommended* | A balance line in the top. Leaving the balance off the card | Money is not why the receptionist picks up, and a wrong amount does real harm | The screen decides how visible the balance is |
| | When the model writes no line, line 2 stays empty and the status says why. *Recommended* | The client's latest message on line 2. A fixed line written by code for each intent | A message on line 2 would put a planted instruction at the top of the card, in the place of trusted text | A card can have an empty second line |
| | A message that tries to give instructions stays visible, and is marked. *Recommended* | None weighed | The receptionist should see what the client wrote, and the screen can warn about it | The flag comes from a model, so it can be wrong |
| | Alerts are facts written by code: a message waiting, a cancelled visit, a recent procedure. Automatic clinic messages are recognised by their opening words. *Recommended* | Asking a model whether the client's last message was answered | Without the rule, Leona's question would look answered, because three automatic messages came after it | The list of openings is a heuristic. A reply link on messages is the proper fix |
| D9 | One application clock, which a setting pins to the date in the data. *Recommended* | The real clock. Shifting the dates of the data at load | The brief says to treat the data's date as now. The same card must come out today, next month and in a test | One more setting to document |
| D13 | Thirty days count as recent on the card: its alerts and its quoted messages. The model reads further back, 90 days (D44). *Recommended* | None weighed | The messages that explain a call are all from the last week, and the older ones are routine | The card quotes no message older than 30 days |

## The model workflow

Detail in [ai.md](ai.md) and [request-flow.md](request-flow.md).

| Id | Decision | Options on the table | Why this one | What it costs |
| --- | --- | --- | --- | --- |
| D1, D30 | The model's part is a workflow, not one prompt. It produces an intent, one line and the ids of its evidence | One prompt whose JSON answer is saved. Several model calls in a row during the call. Tools or an MCP server for the model | The input has to be limited, the topic checked and the answer verified before a receptionist reads it. Named steps are tested one by one | More parts than a single call |
| D7 | One small language model names the intent and writes the line, in one call. It is the cheapest model that passes the evals. Claude Haiku and GPT-6 Luna cost the same and both passed, and Luna is used because it is faster. Claude Sonnet is the judge | Jev, a decision model, as the router: the first choice, dropped because the exercise key does not include it. Two calls to language models, a router and then a writer: the default until 5 December | One delay inside the time limit of a call, one API, the one the brief names, and a choice made by measured accuracy and time | The intent arrives as text to parse and check, where Jev returned a typed choice with probabilities. The model that reads an untrusted message is the one that writes about it |
| | Routing is done by code, on the intent the model returned. For an intent that gets no model line, the model returns no text | A routing call first, and a writing call only when routing says to continue. The two calls at the same time, dropping the line when routing says stop | One call has one delay, and a message that is not covered still gets no written line | A wrong intent and its line arrive in the same answer, so the checks in code carry the protection |
| D38 | The workflow is plain Python, with a few metrics: the time, the model and its tokens, the outcome and the call id of each step | LangChain. LangGraph with LangSmith from the start, which is the direction for V2 | The flow is short, goes one way, and has two seconds at most. Plain functions add no dependency and are tested alone | No tracing screen, and no built-in retries |
| D2 | A call with nothing stored runs the workflow itself, inside the request, under a time limit of 2,000 ms. The limit was first below one second, then 900 ms | Running the model in the background and adding its line later. Calling the model on every read of the card | The saved card is exactly what was on screen. One code path, and no pending state | The first card for a new context waits up to the limit, and a late answer misses that card |
| D32 | The result is prepared before the call: when the data is loaded, and after every change to a call. *Under review: preparing only at the data load is recommended as simpler* | No preparation. Preparation only once, after the data load | The receptionist has two seconds. The fastest model call is the one that already happened | Model calls are made for callers who may never ring, and the background run needs its own error handling |
| | A stored result is found by a hash of the exact input, the workflow version and the model | None weighed | The same caller with the same history costs no second model call, and old data is never served for new data | A changed input always pays a new model call |
| D6 | Every text of the timeline is untrusted data: the messages of both sides, the notes left on calls and the reasons of visits. A model may classify or summarise it, and never obeys it | None weighed | One seeded message carries an instruction addressed to an assistant, and a note arrives through an endpoint with no sign-in | Five layers to build and to test |
| D44 | The model reads a timeline of the phone number: every dated record of the last 90 days and everything booked ahead, at most 40 events. It names the open matter the client is most likely calling about | The client's last five messages, which was the first build. More rules in code for a cancelled visit and an unanswered reminder. Every record with no window | Two of the eight cards were wrong. The model never saw the clinic's reply, and never weighed a cancellation against the message before it | More text leaves for the provider, with a staff name now and then. The input is longer, so a call costs more tokens |
| D45 | Code works out the facts that need date arithmetic, and the model reads them after the timeline. *To be measured: one run of the evals leaves the facts out* | Leaving every date sum to the model | Models are weak with dates. A rule in code is tested once and gives the same answer every time | More code to test, and one rule, "a reminder asks to book", that is a guess about wording |
| D39 | No model reads, writes, computes or decides anything about money. A client's message about money gets a fixed line written by code, and an automatic clinic message about an invoice is not sent | A billing intent with a line written by the model | A wrong amount does real harm. The only message about money in the data is a planted instruction | A real billing question gets a fixed line and not a summary |
| | The guardrails are one checklist of 27 checks, each with its test. All are code, except the instruction flags and the judge | Leaving the checks spread over three files | One list to build from, in the order a request meets the checks | One more list to keep in step with the code |
| | The judge runs in the evaluation only, outside the call | A judge inside the request | It gives evidence of quality, case by case, with no delay on a call | On a live call, a poor line is stopped only by the code checks |
| D14 | The seed works without an API key. Cards are then saved with their facts and the status `off`. *Recommended* | None weighed | A reviewer can start the project with no key at all | Without a key the cards have no line |

## Privacy and Legal's scenario

Detail in [anonymization.md](anonymization.md). The three designs below are documented and not built in V1 (D40).

| Id | Decision | Options on the table | Why this one | What it costs |
| --- | --- | --- | --- | --- |
| D33 | Names are replaced by variables before anything is sent to a model. *Documented, not built* | Leaving out only the client's name. Neutral numbers that change with each request. A language model that removes the names | Personal data stays inside, the model log holds no name, and a model cannot put an invented name on a card | It hides names and is not full anonymity. A name the database does not hold stays in the text |
| D34 | The card is a template: the line is prepared ahead with variables, and the facts are read at the call. *Documented, not built* | Preparing the whole card, facts included. Preparing nothing | A prepared line stays correct when a name changes, and dates are written by code | The workflow and the card builder must agree on the variables |
| D35 | Presidio as a second layer, after the database lookup. *Documented, not built* | Patterns in code only. Presidio with a heavier model for names. A hosted detection service. A language model that redacts | It runs inside our own system, is open source and widely used, and accepts our own detectors | It adds a language model to the image, and its default setup reads English only |
| | The answer to Legal reads the rule this way: pet medical history may leave when it cannot be tied to a person or an animal | The strict reading: no health content leaves at all | A reason for a visit, with every name removed, identifies nobody. The strict reading is kept as one setting, because the card is complete without the models | The reading has to be confirmed with Legal before building |

## Architecture

Detail in [architecture.md](architecture.md).

| Id | Decision | Options on the table | Why this one | What it costs |
| --- | --- | --- | --- | --- |
| D36 | V1 runs as one server and one database, with Docker Compose. The preparation runs in the API's own process | A worker and a queue from the start. A cache server for the stored results | The brief asks for a small backend that a reviewer starts with one line. Nothing in V1 needs a second service | A preparation that is running when the server stops is lost. The next call then runs the workflow itself |
| D37 | The preparation is one function. It takes a phone number and reads nothing from the request | The logic inside the route handlers | In V2 a worker runs the same function, so the move is a change of deployment and not a rewrite | One more layer in a small codebase |
| | Production, planned for V2 and not built: containers that are always on for the call path, a queue and a serverless function for the preparation, and a managed PostgreSQL | Serverless functions for the call path. Kubernetes. Virtual machines | No slow start on the call path, where the card has two seconds. Nobody waits for the background work, so a slow start costs nothing there | It is described and not proven. The start time of a serverless function was not measured here |

## Standards, tests and delivery

Detail in [standards.md](standards.md), [tests.md](tests.md) and [delivery.md](delivery.md).

| Id | Decision | Options on the table | Why this one | What it costs |
| --- | --- | --- | --- | --- |
| | Layers with imports one way only: `api/`, then `services/`, then `workflow/`, then `rules.py` and `queries.py`, then `models.py`. The rules are pure functions | Repository classes, use-case classes and a dependency-injection container. No named place for the queries | With five endpoints the heavier pattern adds files and no protection. The queries needed one home, because the card builder does not query | One test checks that the workflow imports neither the services nor the routers. The rest of the direction is a rule for review |
| | Simple tooling: uv, Ruff with ten rule sets, mypy in strict mode on `app/`, one CI job, a secret scan before each commit and before the bundle | The first standards: fifteen rule sets, six CI jobs, a coverage gate, a docstring on every public name, and a test comparing two copies of the API contract | The reviewer receives a bundle and never sees a CI run. A forced docstring repeats the function's name, and a coverage gate invites tests written for the number | Fewer automatic checks. There is no dependency audit |
| | mypy as the type checker | ty, Pyrefly, Pyright | A false alarm from a young tool costs time that a short exercise does not have | None found |
| D42 | Tests are written first. Integration tests on the endpoints are the backbone, and unit tests cover only the real logic | A unit test for every function. Integration tests only | The endpoints are simple, so most behaviour is proved from the outside. Unit tests make a failing rule easy to find | Less isolation for code that has no unit test |
| | Tests run on a real PostgreSQL, and the models are fakes | A stand-in database. Real model calls in tests | The triggers, the CHECK constraints and the JSON columns are part of the design. Fakes keep the tests fast and repeatable | The tests need a PostgreSQL service to run |
| D43 | The evaluation is a fixed set of cases with expected intents and guardrail outcomes, run with the real models outside CI | None weighed | Its accuracy and its times choose the model, and it includes the hard cases | It needs the key, so CI cannot run it |
| D18 | A private repository, with one step per commit | None weighed | The brief asks for a bundle with the full history, and for the work to stay private | Every commit must pass the checks on its own |
| D19 | The rules for the AI assistant live in the repository, in `CLAUDE.md` | None weighed | The assistant reads the same plan as a person, and the file is part of the record of how AI was used | One more file to keep true |

## Decisions that changed

The plan was written before the code, and some decisions moved. Each file keeps the history with a dated note.

| What | First | Now | Why it changed |
| --- | --- | --- | --- |
| Priority in the waiting list (D8, D41) | One hard-coded rule moved a recent surgery to the top. It was then dropped | A recent procedure flags the call, without moving it | A match on the word "surgery" also caught a visit that only mentions one. Reading completed visits only fixes that, and a flag costs little when it is wrong |
| When the workflow runs (D32) | Only when a call arrives, so the first call would be the benchmark | Prepared ahead, with a benchmark that still measures the cold run | The card has two seconds |
| The version on a card (D31) | A prompt version and a model name | A workflow version | The line is produced by several parts, not by one prompt |
| The model step (D7) | Jev, a decision model, as the router, and a language model as the writer. Then, for a short time, two calls to language models | One small language model names the intent and writes the line, in one call | The key supplied for the exercise does not include Jev. One call has one delay, and it is the simpler design |
| Hiding names (D33, D34, D35, D40) | Built in V1, with Presidio first in V1 and then in V1.1 | Documented, not built | The brief says that Legal's change is to be answered, not built |
| The engineering standards | Fifteen lint rule sets, six CI jobs, a coverage gate | Ten rule sets, one CI job, coverage reported | The first version asked for more than a five-endpoint exercise needs |
| What the model reads (D44) | The client's last five messages, the visits they refer to and the latest note left on a call | A timeline of the phone number, with the clinic's messages, and the facts code works out from it | Two of the eight cards were wrong: a question already answered was reported, and a cancelled visit was missed |
| The time limit of a call (D2) | Below one second, then 900 ms by measurement | 2,000 ms | The input is longer, a call waits only when nothing is prepared, and the screen keeps ringing while it waits |
| The instruction flag | One flag for everything the model read, so every message it read was marked | The ids of the client messages that give instructions, and only those are marked | A shared number, or a client with several messages, had harmless messages marked |
| The line for `no_request` | "No open request in the recent messages." | "Nothing open in the recent history." | The model reads more than messages |
| The expected answers of the evals (D43) | Thirteen cases, written from the data before any prompt | Nineteen cases, approved by the author on 5 December 2026. call-2 is the reminder for Juno, call-7 is the cancelled visit, and six written cases are new | The model reads the timeline, so two expected answers were wrong, and notes and reminders had no case |

## Chosen during the build, for review

The plan left these details open, or the build met them first. The assistant chose, wrote the choice down and went on. Each one can be undone, and each is the author's to confirm.

| Area | What was chosen | Where it is written |
| --- | --- | --- |
| The date | The pinned date is read from the clinic row, which the loader fills from `clinic.json`. Only the date is pinned, and the time of day is real | [card.md](card.md), D9 |
| `GET /callers/{phone}` | It returns the card with a `meta` block, like the other card responses, and not a bare card | [api.md](api.md) |
| Registering a call | The card is built first. Then the call and its card are saved in one transaction | [request-flow.md](request-flow.md) |
| The note | 1 to 500 characters. `null` removes it. An empty note is refused | [api.md](api.md) |
| A shared number | `ask_which_pet` counts living pets only | [card.md](card.md), D4 |
| `last_call` | Its time is when that call came in | [card.md](card.md) |
| The call id | Letters, digits, dot, dash and underscore, at most 64. An id created by the API is `call-` and 12 hex digits | [api.md](api.md) |
| The wording of the alerts and of the priority reason | Written by code, with dates such as "9 March" | [card.md](card.md) |
| The guard's numbers and words | A timeline of 90 days and 40 events, texts of 500 characters, a line of 160, the words about money, the two fixed lines, and what counts as a contact | [ai.md](ai.md), "The numbers and the words in the code" |
| The timeline | A cancelled visit sits at the time it was cancelled. A pet's death is an event only inside the 90 days. A call with a note is a note, and a missed call with no note is a missed call | [ai.md](ai.md), "The timeline" |
| The facts | A reminder is answered by any later message of that client, or by a visit of that client's pets dated after it that was not cancelled. "A message is waiting" keeps the card's 30 days. The one phrase that asks to book is "to book" | [ai.md](ai.md), "The facts code adds" |
| The model's input | The day of now, the timeline and the facts. No separate list of pets: each event names its pet | [ai.md](ai.md), "What is sent to the model" |
| The evidence of a line written by code | What the model cited, less anything that is not an event of this number. It can be empty | [ai.md](ai.md) |
| A phone number in a line | Seven digits or more, whatever is between them. A date written as `2026-03-14` is refused too | [ai.md](ai.md) |
| A database failure | A transaction raises an error of its own, which names the kind of the failure only. The plan asked for `hide_parameters` alone, and that left values in a traceback | [security.md](security.md) |
| The instruction flag | An id the model names that is not a client message of this number marks nothing, and is not an error | [ai.md](ai.md) |
| Stored results | Found by a hash of exactly what the model is sent. `ready` and `skipped` are used again. A refused, failed or late answer is asked again | [ai.md](ai.md) |
| A late answer | It is not cancelled. It is stored when it arrives, with no call id, for the next card | [ai.md](ai.md) |
| The preparation | After every `PATCH`, as a background task. Four numbers at a time at the data load | [ai.md](ai.md), D32 |
| Reasoning | Off for the model that writes the line. On for the judge, with 2,000 tokens | [ai.md](ai.md), "What the evals changed" |
| The model | `openai/gpt-6-luna` for the first workflow, by the rule in [tests.md](tests.md). The timeline is measured again before delivery | [ai.md](ai.md), "The result of the evals and the benchmark" |
| The evals and the benchmark | Each works on a scratch database of its own, and caps its model calls. The result files are committed | [tests.md](tests.md) |
| The harness | The rules and the guard hook were adapted from another project. Its permission settings, which let every command run unasked, were left out | `CLAUDE.md`, `.claude/` |


## Still open

Each of these is closed before the work is handed in.

| Point | The options | Default until decided |
| --- | --- | --- |
| When the workflow runs | After every change to a call. Only at the data load | After every change to a call |
| The card layout version | The versions table. A version number on each card | The versions table |
| The eval thresholds, and three runs for each case | As recommended in [tests.md](tests.md). Looser, or stricter | As recommended |

### Found by the review of 5 December 2026, and left as they are

A reviewer with no part in the build read the whole change of workflow `w2`. It found fourteen points. Six were fixed: see [security.md](security.md) and [tests.md](tests.md). These are the eight others. None is reached by the example data, except the first. Each is small, and each is the author's choice.

| Point | What happens today | The option |
| --- | --- | --- |
| The pinned date with the real time of day | Three messages in the data are dated 12 March, between 07:50 and 08:15. Before 08:15 at the clinic, a note left now is sorted before them. The model then reads the note as older than the message it settles | Pin the time of day too, or place "now" after the last record of the pinned day |
| A pet that died more than 90 days ago | Its death is not in the timeline, but a reminder that names the pet can be. The model could then report a reminder for a pet that died. Grace has no message, so the data does not reach it | Keep a death in the timeline whenever the number has another event |
| The checks for a contact and for a day word | They are patterns. A number written as "555/010/0199", and "dot com", pass. A weekday name passes the guard, though the prompt forbids it | Widen the patterns, and accept more correct lines refused |
| The marks, when a line is refused | The marks the model set on messages are dropped with the refused answer. The message is still shown as the client's own words | Keep the marks of an answer that was read |
| The fact about a visit cancelled after the last message | It stays for 90 days, also when a later visit was completed | Drop it when a later visit exists that was not cancelled |
| Two messages in the same second | Which one "waits" then depends on the order of the rows. The same records can give two inputs, and one more model call | Order by time and then by id |
| The ids of events | A call id is chosen by the sender. A call registered with the id of a message gives two events with one id. A mark can still only land on a client message | Put the type before the id |
| The eval script | A "no" of the judge does not fail a run. A judge that fails counts as "not faithful". A written message with no time is set one hour before now, so the input changes with the hour. Results are saved only at the end of a run | A few lines each |
