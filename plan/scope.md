# Scope and definition of done

The build delivers every requirement in the brief, on the brief's stack, plus one demo page that is outside the brief and labelled as such.

## What the brief requires

| Requirement | Source in the brief |
| --- | --- |
| `GET /calls`: incoming calls, with enough on each to scan the list and pick one | What to build |
| `POST /calls`: a new call comes in | What to build |
| `PATCH /calls/{id}`: mark answered, missed or ended, plus a short note | What to build |
| `GET /calls/{id}`: one call, including the card that was shown for it | What to build |
| `GET /callers/{phone}`: the full card for one phone number | What to build |
| Seed the database from `clinic.json` and `calls.json` | What to build |
| A note left on a call shows up on that caller's next card | What to build |
| The card the receptionist saw can be retrieved for any past call | What to build |
| The card endpoint is treated like a production endpoint | What to build |
| The solution uses an LLM through OpenRouter | Requirements |
| README, prompts, `output.json`, `CREATE TABLE` statements, git bundle | Submit your work |

## Decisions

### D16 Stack: Python, FastAPI, PostgreSQL

- **Decision:** Python 3.12, FastAPI and PostgreSQL 16.
- **Why:** the brief names Python with FastAPI or Flask, and PostgreSQL. FastAPI defines the card once as a typed model, which validates it, documents it and exports its structure.
- **Alternatives considered:** Flask; another stack with a README justification.
- **Trade-off accepted:** none against the brief.

### Scope in three levels

| Level | What it holds |
| --- | --- |
| **To deliver** | The five endpoints, the note on the next card, the stored card for past calls, the model's part of the card, the tests and the README deliverables |
| **V1.1: added once V1 is complete, if time allows** | The demo page (D20) |
| **Written down only, as next steps** | A message channel, notes linked to pets, a category, date and author on staff notes, several owners per pet, several notes per call, partitioning and archiving of old data, and showing the facts before the model's line arrives |

The first level is V1. The second is V1.1. The third is the V2 roadmap. All three are described in [roadmap.md](roadmap.md).

- **Documented, not built:** hiding names from the models, with names as variables, the card as a template and Presidio (D33, D34, D35). It is designed in [anonymization.md](anonymization.md) as the answer to Legal's scenario. See D40 below.

- **Out of scope entirely:** sign-in and rate limiting, real telephony, editing clinic records through the API, more than one clinic. In production, sign-in and the rate limit would both sit in front of the handlers. See [security.md](security.md), under "Not built, and needed before real use".
- **Why:** the brief states that extra scope earns nothing and that every requirement must be complete. Everything in the first level is finished before anything in the second is started.

### D20 Demo page

- **Decision:** one static page that simulates an incoming call, then shows the card and the time taken.
- **Why:** it shows the behaviour to people who do not read JSON, technical or not.
- **Alternatives considered:** no UI at all, which is what the brief asks for.
- **Trade-off accepted:** it earns no points and is one more thing to keep working.
- **Limits that protect the required work:**
  - One static HTML file served by the API, with no framework and no build step.
  - It calls only the five required endpoints, so it adds no backend code.
  - It displays timings that the API already returns.
  - It is built last, after the tests pass, and the README labels it as outside the brief.

### D40 Hiding names from the models is documented, not built

- **Decision:** V1 sends the timeline of the number to the model as it is: the pets' names, the messages of both sides and the notes left on calls. The design that hides names, with names as variables, the card as a template and Presidio as a second layer, stays in [anonymization.md](anonymization.md) as the answer to Legal's scenario. None of it is built.
- **Why:** the brief says that Legal's change is to be answered, not built. It was the most intricate part of the plan, and the brief warns against over-engineering.
- **History of this decision:** until 5 December 2026 the plan built it in V1, with Presidio first in V1 and then in V1.1.
- **What V1 still does:** the input guard selects only what the model needs. The client's name, phone numbers, money and front-desk staff notes are not selected, and vet-only notes are filtered out in the database query. A clinic reply can hold a staff name, and a note left on a call can hold whatever staff typed. See [ai.md](ai.md).
- **Alternatives considered:** building it in V1; dropping it from the documentation as well.
- **Trade-off accepted:** the model writes pet names itself, so a wrong name on line 2 is possible. The evals check for it.

## Definition of done

- Every row of the requirements table has a passing test.
- The README covers setup, a one-line start, a curl example per endpoint, AI workflow, LLM decisions, assumptions, tradeoffs, scope decisions and the scope-change answer.
- `output.json` holds the `GET /calls` response and `GET /callers/{phone}` for each of the eight numbers.
- No API key appears anywhere in the repository or its history.
