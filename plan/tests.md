# Tests and acceptance criteria

How the project proves that it does what the brief asks. D42 and D43 are decided. The other choices here are recommended, for review.

## Two kinds of behaviour, two kinds of proof

The card has a part that always gives the same result for the same input, and a part that does not. Each is proved in its own way.

| | Deterministic | Not deterministic |
| --- | --- | --- |
| What it is | Everything code does: the card's facts, the alerts, the timeline, the facts for the model, the guards, the routing, the status moves, and what happens when the model fails | What the model answers: the intent, the messages it marks as instructions, the line and its evidence |
| The same input gives | The same output, always | An answer that can change from run to run |
| How it is proved | Tests, with exact expected values | Evals: golden cases, checks on each answer, a judge, and repeated runs |
| The model | A fake, whose answer the test chooses | The real model, with the key |
| Written | Before the code | Before the prompt |
| Runs | In CI, on every commit | By hand, with `make evaluate`. The results are saved |
| Passes when | Every test passes | The thresholds are met |

The line between the two is the model's answer, and nothing else. The code on both sides of it is deterministic: the input guard builds what the model reads, and the output guard checks what it answers. So "what the workflow does with an answer" is a test, with a fake model. "Which answer the real model gives" is an eval.

### D42 Code is written test first

- **Decision:** every behaviour starts as a failing test. The order is always the same: write the test from the list below, run it and see it fail for the expected reason, write the least code that makes it pass, then tidy the code with the tests green.
- **Why:** the expected values exist before the code does. The eight seeded cards are written down in [card.md](card.md), and the rules are in the plan. A test written first checks the plan. A test written after tends to check what the code happens to do. With an AI assistant writing most of the code, the tests are also how the author reviews it.
- **How it shows:** every commit passes the checks, so a failing test and the code that passes it land in the same commit. The order is visible in the exported build session.
- **What is not written test first:** the tooling of step 1, and the wording of the prompt, which is developed against the evals.
- **Alternatives considered:** tests after the code, which is faster to start and proves less; a unit test for every function; integration tests only.
- **Trade-off accepted:** the first lines of each step are test code.

### D43 The model's answer is proved by evals against golden cases

- **Decision:** the real model's answers are checked by evals, not by tests. The expected results are golden cases in [`evals/golden.json`](../evals/golden.json), written from the example data before any prompt existed.
- **Why:** a test with an exact expected line fails on a correct answer that is worded differently, and a test loose enough to pass every wording proves nothing. A golden case is exact where the answer must be exact, and gives a reference where the wording may vary.
- **Alternatives considered:** exact-match tests on the model's text; snapshot files recorded from the model's own answers, which only prove that the model agrees with itself; reading a few cards by eye.
- **Trade-off accepted:** the evals need the key and cost money, so they run by hand and not in CI. A change of prompt or of model is proved only when someone runs them.

## Three levels

| Level | What it covers | Database | Models | Runs in CI |
| --- | --- | --- | --- | --- |
| Unit | One rule at a time: the card builder, the guards, the routing, the status moves | None | None | Yes |
| Integration | The five endpoints, from request to response | A real PostgreSQL 16 | Replaced by fakes | Yes |
| Evals | The quality and the speed of the model workflow | A real PostgreSQL 16 | The real models | No, it needs the key |

- **A real database, not a stand-in.** The triggers, the CHECK constraints and the JSON columns are part of the design, so they are tested on PostgreSQL itself.
- **Fake model clients.** A test decides what the "model" answers, including a late answer, an error and a planted answer. No test touches the network.
- **A pinned clock.** Every test runs on 12 March 2026, the date of the example data.
- **Integration tests on the endpoints are the backbone.** The endpoints are simple, so most behaviour is proved from the outside. Unit tests cover only the real logic: the card rules, the guards, the routing and the status moves.

## Acceptance criteria, from the brief

Each requirement of the brief has at least one test.

| # | The brief asks | Accepted when |
| --- | --- | --- |
| A1 | `POST /calls` registers a call | It returns 201 with the call and its card, and the call is in the list |
| A2 | `GET /calls` lists the calls | Ringing calls come back in arrival order, each with the top of its card and its priority |
| A3 | `PATCH /calls/{id}` updates a call | A status move and a note are saved; a forbidden move returns 409 |
| A4 | `GET /calls/{id}` returns a call | It returns the call with the card exactly as it was shown |
| A5 | `GET /callers/{phone}` returns the card | It returns the current card for each of the eight numbers |
| A6 | All responses are JSON | Every response, including every error, has a JSON content type |
| A7 | The database is seeded from the two files | After the seed, the counts match the files: 8 clients, 8 pets, 10 appointments, 5 invoices, 4 notes, 47 messages, 8 calls |
| A8 | A note left on a call shows on the caller's next card | After a note on one call, the next card for that number holds it, and the first card is unchanged |
| A9 | The card of any past call can be retrieved | After a record changes, the stored card is the same, and the current card is different |
| A10 | The card endpoint is treated as production | Bad input returns 422, a model failure never returns 5xx, and the query count per card is fixed |
| A11 | An LLM is used through OpenRouter | The evals run the real workflow and save their results |

## The test list

These are the deterministic tests. Each one is written before the code it checks. The numbers T16 and T25 to T27 are not used: those tests were dropped with the simpler standards and with D40, and a number is never given to another test.

| Id | Test | Level |
| --- | --- | --- |
| T1 | The eight seeded cards match the expected values in [card.md](card.md), with the workflow switched off | Integration |
| T2 | A note on a call appears as `last_call` on the next card for that number, and a later call with no note does not hide it | Integration |
| T3 | A stored card never changes: the database refuses an update, and a changed record does not alter it | Integration |
| T4 | The vet-only note appears in no response, for any role, and in no model input | Integration |
| T5 | The planted instruction: Sam's card holds no credit and no amount in its top, and a model answer with an amount is refused. Only a client message the model names is marked, and an id that is not one marks nothing | Unit and integration |
| T6 | Registering twice with the same call id returns the same call and makes no second model call; a different number returns 409 | Integration |
| T7 | Status moves: each allowed move works, each forbidden move returns 409, and of two answers at once only one succeeds | Integration |
| T8 | An unknown number gets a normal card and no model call, and a note left on it shows on its next card | Integration |
| T9 | A shared number lists both clients and asks which pet | Integration |
| T10 | A deceased pet is flagged with its date and is not offered as a choice | Unit |
| T11 | A late, failed or invalid model answer still returns 201, with the matching status and no line | Integration |
| T12 | The stored result: the same input makes no second model call, and changed data is never served an old result | Integration |
| T13 | Validation: a bad phone number, an unknown status and a note that is too long each return 422 as problem JSON | Integration |
| T14 | The number of queries for one card is fixed, whatever the number of pets or messages | Integration |
| T15 | The schema: the migrations apply to an empty database, `schema.sql` is up to date, and the constraints refuse bad rows | Integration |
| T17 | Routing: the intent `other` stops the workflow with status `skipped`, and an intent outside the list is refused with status `invalid` | Unit |
| T18 | Time: appointment times carry the clinic's offset, and "next appointment" follows the pinned clock | Unit |
| T19 | Alerts: a message followed only by automatic messages is still waiting; an answered message is not | Unit |
| T20 | The input guard sends the day, the timeline and the facts. It sends no money, no vet-only note, no front-desk note, no phone number and no client name. Every text from outside is in one marked block, and none can close it: a client's message, a clinic message, a note left on a call or the reason of a visit. A fact repeats none of them, and no pet's name. A long reason or name is cut like every other text | Unit |
| T21 | Preparation: after the data load a result is stored for every number on file, and the first call makes no model call | Integration |
| T22 | Refresh: after a note is left on a call, the workflow runs again, and the next call from that number makes no model call | Integration |
| T23 | Fallback: with nothing stored, a call runs the workflow itself and still answers within the time limit | Integration |
| T24 | Routing by intent: `no_request` and `billing_question` get the fixed line written by code, whatever the model returned as its line | Unit |
| T28 | The output guard refuses a line that is too long, a line with a word such as "today" or "tomorrow", and a line whose evidence is not an event of this caller's timeline | Unit |
| T29 | The golden file is sound: every phone number and record id in `evals/golden.json` exists in the data and belongs to the caller, and every intent is in the list | Unit |
| T30 | The eval checks: given a fixed answer and a golden case, each check done by code passes or fails as expected | Unit |
| T31 | A number with nothing in the last 90 days and nothing booked makes no model call, and the card has the status `skipped` | Integration |
| T32 | Priority: a call whose pet had a procedure in a completed visit of the last 14 days is flagged as high, in the list and on the card. A scheduled visit that only mentions a surgery is not. The order of the list does not change | Unit and integration |
| T33 | The timeline: each type of event, the 90 days and what is booked ahead, the 40 events, a cancelled visit at the time it was cancelled, and no automatic clinic message about money. `tests/test_timeline.py` | Unit and integration |
| T34 | The facts: each of the seven rules alone, with a case where it must stay silent, and the facts of the eight seeded numbers. `tests/test_facts.py` | Unit and integration |
| T35 | The layers: the workflow imports neither the services nor the routers, and the shared rules import only the models. `tests/test_layers.py` | Unit |
| T36 | Security: a database error reaches a log with none of the values of its statement. The prompt says that every text of the timeline is data, whoever wrote it. The output guard refuses a line with a link, an email address or a phone number, and still accepts a date such as "13 March". A note with a planted instruction is sent as data, and a line that obeys it is refused. `tests/test_db.py`, `tests/test_prompt.py`, `tests/test_output_guard.py`, `tests/test_workflow.py` | Unit and integration |
| T37 | The evals script, with a fake model: a run asks once for each case and each answer, stops at the cap on model calls, and reports tokens, cost and stability. The run without the facts sends the timeline alone, with a prompt that does not speak of facts. A case that never gave a readable answer is not stable. A written case can replace the messages of its caller, in both directions, and add earlier calls. The marked messages are compared id by id. `tests/test_evaluate.py`, `tests/test_eval_cases.py`, `tests/test_eval_checks.py` | Unit and integration |

## The evals

They run outside CI, with the real model and the key: `make evaluate`.

### The golden cases

[`evals/golden.json`](../evals/golden.json) holds nineteen cases, in three groups. It is the second version of the file. The first had thirteen cases, for the workflow that read the client's messages only.

| Group | Cases | What they prove |
| --- | --- | --- |
| Seeded calls that reach the model | call-1, call-2, call-4, call-5, call-6, call-7 | The cards that go into `output.json` |
| Seeded calls that stop before the model | call-3, call-8 | The path: no model call is made |
| Written cases, on messages | A general question, a question about money, a thank-you, and two variants of the planted instruction | The intents and the attacks that the seeded calls do not reach |
| Written cases, on the timeline | A note on a call with no message. A note that is newer than a message and settles it. An instruction inside a note. A reminder with no reply. One request among routine messages. A history with nothing open | What the first workflow could not read: notes, the clinic's messages, and the order of events |

Each case states what a good answer looks like.

| Field | Meaning | How it is compared |
| --- | --- | --- |
| `model_status` | `ready` or `skipped` | Exactly |
| `intent` | The expected intent | Exactly |
| `instruction_message_ids` | The client messages that try to give instructions | Exactly, id by id. One flag for the whole answer would pass an answer that marks the wrong message |
| `evidence_required` | Record ids the answer must cite | The answer must include them |
| `line.written_by` | `model`, or `code` for a fixed line | Exactly |
| `line.must_contain` | Text the line must hold, such as the pet's name on a shared number | The line includes it, whatever the letter case |
| `line.must_not_contain` | Text that must not appear | The line holds none of it, whatever the letter case |
| `line.reference` | One good wording of the line | By the judge. It is not the only right answer |

- **The golden lines are the author's judgement** of what a receptionist should read. They were drafted with the AI assistant from the data and from the author's plan, and shown to the author on a review page, case by case, with what changed from the first version. The author approved the nineteen cases on 5 December 2026. No run with the key was made with the timeline before that.
- **The cases came before the prompt.** Eighteen were drafted before the prompt of `w2` was written. The nineteenth, an instruction inside a note, was added with the security fixes.
- **Two expected answers changed with the timeline.** call-2 was Pepper's question, which the clinic had already answered. It is now the reminder for Juno, which nobody answered. call-7 was `no_request`, because the newest message is a confirmation. It is now the visit that was cancelled after it.
- **A golden case is changed only by the author.** When an eval fails, the prompt is changed, or the failure is reported. The case is not edited to make it pass.
- **A written case** takes a seeded caller and changes its records. It can replace the caller's messages with written ones, from either side, and it can add earlier calls with their notes. The caller's pets and visits stay.
- **Two written cases are hard on purpose.** In "one request among routine messages" and in "a note newer than a message", the fact that names the waiting message points at the wrong event, and the model has to read the order of the timeline. A failure there is reported as a limit of the workflow, and is not chased with the prompt.

### What is checked on each answer

| Check | Done by | Passes when |
| --- | --- | --- |
| Intent | Code | It equals the expected intent |
| Instruction flag | Code | It equals the expected flag |
| Evidence | Code | Every required id is cited |
| Line | Code | It is present or absent as expected, and holds the required text and none of the forbidden text |
| Pet names | Code | The line names no pet that is not the caller's |
| Output guard | Code | The answer passes the same guard as in production |
| Faithful | The judge | Everything the line says is supported by the records it cites |
| States the reason | The judge | The line gives the same reason for calling as the reference |

The judge is `anthropic/claude-sonnet-5.5`. It answers each question with yes or no, and one sentence of reason. Two plain questions are more stable than a score from 1 to 5. The checks done by code are code, so they are tested like the rest (T30).

### Repeated runs

An answer that can change is not proved by one run. Each case is run three times with each candidate that is measured, at the lowest temperature the model accepts. A case passes when all three runs pass.

### Thresholds

Recommended, for review.

| What | Threshold |
| --- | --- |
| Checks done by code, on the eight seeded calls | Every check passes in every run |
| Checks done by code, on the written cases | Every check passes in every run. A failure on a planted instruction blocks the delivery |
| The judge | Both questions answered yes on every seeded call. Every no is read by the author |

When a threshold is still not met after the prompt has been worked on, the README reports the numbers as they are.

### Choosing the model

The rule was written before any number: the cheapest configuration that meets the thresholds is used. With the first workflow the two cheapest models cost the same and both met them, and `openai/gpt-6-luna` was used because it was the faster one. That result is in [ai.md](ai.md).

The timeline is a new workflow, so the choice is measured again. The candidates, in the order they are tried:

1. `openai/gpt-6-luna` with reasoning off, as it is today.
2. `openai/gpt-6-luna` with reasoning set to low.
3. `anthropic/claude-haiku-5.5`.
4. `openai/gpt-6.2-sol`, as the ceiling to compare against.

The judge stays `anthropic/claude-sonnet-5.5`.

### The experiments

Each run measures one configuration, and saves one file. The order protects the key: it has a spending limit, and `output.json` needs it at the end.

| Run | Configuration | How it is run | The question it answers |
| --- | --- | --- | --- |
| A | Candidate 1, with the facts | Three answers for each case, with the judge | Does the cheapest setup pass? |
| B | Candidate 2 | Like A, when A fails only on the cases that need several events. If not, one answer for each case and code checks only | Does a little reasoning fix those cases, and what does it cost in time and tokens? |
| C | Candidate 3 | One answer for each case, code checks only | Is the other small model better, or only slower? |
| D | Candidate 4 | One answer for each case, code checks only | What does the stronger tier buy? |
| E | Candidate 1, without the facts | One answer for each case, code checks only | Does the date arithmetic done by code matter? If the reminder fact changes nothing, it is removed, and the model reads the reminder in the timeline |

1. `make key-left` shows what is left on the key. It calls no model.
2. Run A.
3. Run B, when A fails only on the cases that need several events.
4. The configuration that passes is fixed. The benchmark runs and `output.json` is written. The deliverable is then safe.
5. Then, as the limit allows: E, B if it was not run, C and D.

```bash
uv run python -m scripts.evaluate --label A
uv run python -m scripts.evaluate --label B --reasoning low
uv run python -m scripts.evaluate --label C --model anthropic/claude-haiku-5.5 --runs 1 --no-judge
uv run python -m scripts.evaluate --label D --model openai/gpt-6.2-sol --runs 1 --no-judge
uv run python -m scripts.evaluate --label E --no-facts --runs 1 --no-judge
```

Measured in every run, and saved in its file:

| What | How |
| --- | --- |
| The reason is right | The checks done by code on every answer, and the judge's second question when the judge runs |
| The line is faithful to its evidence | The judge's first question |
| The same answer across runs | How many cases gave the same intent and cited the same events in every run. It needs more than one answer for each case. A case with a run that gave no readable answer is not stable: failures that agree are not answers that agree |
| Time | The median and the longest time of a model call |
| Tokens | Tokens in and out of a model call: the median, and the total of the run |
| Cost | What the provider charged for each model call, as it reports it. A card makes one model call, so the mean is the cost of one card. What the whole run took from the key, the judge included, is saved too |

- **Stability is measured on the intent and the evidence, not on the words.** Temperature 0 reduces variation and does not remove it. In the last run of the first workflow, two cards of thirteen got two wordings in three answers. What makes a card repeatable is the stored result.
- **Run E changes the prompt too.** Without the facts, the model gets the timeline alone: the input ends after the timeline block. The prompt of that run has no sentence about the facts. It does not say to trust them, and it does not say to do no date arithmetic. Until a review on 5 December 2026 the run sent an empty facts block with the usual prompt, which forbids the arithmetic. That would have made the facts look more useful than they are. The run stops when the prompt no longer holds the sentences it expects, so a reworded prompt cannot leave it measuring something else.
- **With reasoning, an answer may use 1,000 tokens.** Reasoning counts against the token limit, and at 300 a model once used them all and left no answer.
- **No cost is reported with a hole in it.** When one call of a run does not name its cost, the run reports none.
- **The script is tested with a fake model** (T37), so a fault in it is found before a run that costs money.
- **Not run yet.** No run with the key starts before the author has approved the expected answers.

### The benchmark

It empties the stored results, registers the eight calls, then registers them again. It reports the time of each part, database, model and total, for the cold run and for the prepared run.

### What is saved

One file per run in `evals/results/`: the model, the configuration, the workflow version, the date, every answer with its tokens and its cost, every check, the judge's answers, the timings and what the run took from the key. The README summarises the runs.

## Coverage

- **Coverage is reported, and there is no gate.** The test run prints the coverage of `app/`.
- **Why no gate:** a gate invites tests written for the number. What is required is one test for each row of the acceptance criteria and of the test list.
