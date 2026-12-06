# Plan overview

This folder is the development plan for the Harbour Street Vets caller card. There is one file per area. Each file lists the decisions made for that area, the reason, the alternatives that were considered, and the trade-off that was accepted.

The plan is written before the code and updated whenever a decision changes, so the git history shows how the design evolved.

## Files

| File | Area | Status |
| --- | --- | --- |
| [decisions.md](decisions.md) | Every decision in one list: what was chosen, the options, the reason and the cost | The summary of the files below |
| [scope.md](scope.md) | What is delivered, what is nice to have, and what is only written down | Decided |
| [data.md](data.md) | What the example data holds: appointments and messages grouped, and the history behind each seeded call | Facts from the files |
| [database.md](database.md) | Tables, constraints, indexes, migrations and the query layer | Decided |
| [request-flow.md](request-flow.md) | How a call becomes a card, and when the model runs | Decided |
| [api.md](api.md) | The five endpoints, status codes and errors | Decided |
| [openapi.yaml](openapi.yaml) | The same contract as an OpenAPI (Swagger) file | Follows api.md and card.md |
| [card.md](card.md) | What the card and the call list show | Top decided; details recommended, for review |
| [ai.md](ai.md) | The model workflow: its steps, the intents, the models and the checks | Decided; some points to confirm |
| [security.md](security.md) | What can go wrong, what the build does about it, and what real use still needs | Checked against the code |
| [anonymization.md](anonymization.md) | The answer to Legal's scenario: how names would be hidden from the models, and the card as a template | Documented, not built in V1 (D40) |
| [tests.md](tests.md) | Tests, acceptance criteria, and the evals of the model's answers | Test first and evals decided; details recommended, for review |
| [architecture.md](architecture.md) | How V1 runs, and what production would look like | V1 decided; production planned, not built |
| [delivery.md](delivery.md) | What is handed in, the build order and the checks before sending | Recommended, for review |
| [standards.md](standards.md) | Code style, documentation, git, CI and security | Recommended, for review |
| [roadmap.md](roadmap.md) | What V1 delivers, what V1.1 adds if time allows, and what is planned for V2 | Decided |

What was built is documented in [`docs/`](../docs/README.md), written from the code and not from this plan. The three diagrams first drawn for the plan were checked against the code on 5 December 2026 and moved to `docs/diagrams/`, so each exists once. The drawing of production, which is not built, stays in `plan/diagrams/`.

The brief of the exercise is kept as it was received, in [files/ai-take-home-exercise.pdf](files/ai-take-home-exercise.pdf). When a plan file says "the brief", that is the document it means.

## Decision index

Every decision, with the file that explains it. "Recommended" means a default that is still open to review.

| Id | Decision | File | Status |
| --- | --- | --- | --- |
| D1 | The model workflow produces an intent, one line and the ids of its evidence | [ai.md](ai.md) | Decided |
| D2 | A call with no stored result runs the workflow itself, under a time limit of 2,000 ms | [request-flow.md](request-flow.md) | Decided; the limit was raised with the timeline |
| D3 | The card of each call is stored as a frozen snapshot | [database.md](database.md) | Decided |
| D4 | A shared phone number gets one card, which asks which pet the call is about | [database.md](database.md), [card.md](card.md) | Decided |
| D5 | Every card is a front-desk card; vet-only notes are filtered in the query | [api.md](api.md) | Decided |
| D6 | Every text of the timeline is untrusted data | [ai.md](ai.md), [security.md](security.md) | Decided |
| D7 | One small language model names the intent and writes the line, in one call | [ai.md](ai.md) | Decided; changed when the key did not allow Jev |
| D8 | The waiting list is in arrival order | [api.md](api.md) | Decided |
| D9 | The application clock can be pinned to a date | [card.md](card.md) | Recommended |
| D10 | Alembic for migrations; the ORM for every query, with plain SQL as a documented fallback | [database.md](database.md) | Decided |
| D11 | A number that is not on file gets a normal card, not an error | [api.md](api.md) | Decided |
| D12 | Money is a fact in the card's details, never in its top and never from a model | [card.md](card.md) | Recommended |
| D13 | Thirty days count as recent on the card | [card.md](card.md) | Recommended |
| D14 | The seed works without an API key; cards are then saved with the status `off` | [delivery.md](delivery.md) | Recommended |
| D15 | A call does not record which client it was, on a shared number | [card.md](card.md) | Recommended |
| D16 | Python 3.12, FastAPI and PostgreSQL 16 | [scope.md](scope.md) | Decided |
| D17 | The schema follows the shape of the files | [database.md](database.md) | Decided |
| D18 | A private repository, with one step per commit | [standards.md](standards.md), [delivery.md](delivery.md) | Decided |
| D19 | The rules for the AI assistant live in the repository | `CLAUDE.md`, [standards.md](standards.md) | Decided |
| D20 | A demo page, in V1.1 | [scope.md](scope.md) | Decided |
| D21 | The files' ids are the primary keys | [database.md](database.md) | Decided |
| D22 | A table of card layout versions | [database.md](database.md) | Decided; under review |
| D23 | Messages can come from any channel | [database.md](database.md) | Decided |
| D24 | Registering a call is idempotent on its call id | [api.md](api.md) | Decided |
| D25 | The top of the card has three lines | [card.md](card.md) | Decided |
| D26 | Line 1 shows the client and each pet, with a flag for a pet that died | [card.md](card.md) | Decided |
| D27 | The call id is optional when a call is registered | [api.md](api.md) | Decided |
| D28 | V1 covers the cases found in the example data | [data.md](data.md), README | Decided |
| D29 | Each stored card records the model's status | [database.md](database.md) | Decided |
| D30 | The model's part is a workflow, not one prompt | [ai.md](ai.md) | Decided |
| D31 | A workflow version on each card | [ai.md](ai.md) | Decided |
| D32 | The result is prepared before the call | [ai.md](ai.md) | Decided; under review |
| D33 | Names are replaced by variables before anything is sent to a model | [anonymization.md](anonymization.md) | Documented, not built (D40) |
| D34 | The card is a template filled at the moment of the call | [anonymization.md](anonymization.md) | Documented, not built (D40) |
| D35 | Presidio as a second layer of name detection | [anonymization.md](anonymization.md) | Documented, not built (D40) |
| D36 | V1 runs as one server and one database, with Docker Compose | [architecture.md](architecture.md) | Decided |
| D37 | The preparation is one function, which takes a phone number | [architecture.md](architecture.md) | Decided |
| D38 | The workflow is plain Python, with a few metrics | [ai.md](ai.md) | Decided |
| D39 | No model reads, writes, computes or decides anything about money | [ai.md](ai.md) | Decided |
| D40 | Hiding names from the models is documented, not built | [scope.md](scope.md), [anonymization.md](anonymization.md) | Decided |
| D41 | A recent procedure flags a call as high priority, without moving it | [api.md](api.md), [card.md](card.md) | Decided |
| D42 | Code is written test first | [tests.md](tests.md) | Decided |
| D43 | The model's answers are proved by evals against golden cases | [tests.md](tests.md) | Decided; thresholds recommended |
| D44 | The model reads a timeline of the phone number | [ai.md](ai.md) | Decided |
| D45 | Code works out the facts that need date arithmetic | [ai.md](ai.md) | Decided; to be measured |

Some decisions were changed along the way, and the files keep the history. The list, with what each one was first and why it moved, is in [decisions.md](decisions.md#decisions-that-changed).

## How a decision is recorded

Every decision has the same four parts:

- **Decision:** what was chosen.
- **Why:** the reason, tied to the brief or to the data.
- **Alternatives considered:** what else was on the table.
- **Trade-off accepted:** what the choice costs.

Decision ids such as `D2` or `D10` are stable. A decision that changes keeps its id and gains a dated note.

## Build order

One step per commit, so the history reads as the plan. The twelve steps, each with its exit condition, are in [delivery.md](delivery.md). Every commit follows [standards.md](standards.md).
