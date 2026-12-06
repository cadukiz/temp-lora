# Planning session: summary

**This is a summary, not a raw export.** It was written by the AI assistant at the end of the planning session, at the author's request. The raw conversation is not included because it holds personal data. The full record of what was decided is the `plan/` folder and the commit history.

## The session in brief

| | |
| --- | --- |
| When | 4 and 5 December 2026 |
| Tool | Claude, in a chat conversation, partly by voice |
| What the assistant could use | Web search, read access to the brief and the two data files, and push access to this repository |
| What came out of it | The `plan/` folder, the first version of the README, `CLAUDE.md`, and 29 commits |
| What it did not do | No application code was written. No model was called. The API key was never given to the assistant |

## How the session worked

1. The assistant read the brief, the two data files and an earlier analysis the author had made.
2. The author and the assistant went through the project area by area: data, API, card, model workflow, standards.
3. For each decision the assistant recorded what was chosen, why, the alternatives and the cost, in a plan file.
4. Each decision was pushed as its own commit, so the history shows how the design changed, including the decisions that were reversed.

## The decisions, in order

1. Scope in three levels, on the stack the brief names.
2. The data model: a schema that follows the files, the files' ids as keys, a frozen card per call, a table of card versions, Alembic, and the ORM for every query.
3. The request flow: the model runs inside the request, under a time limit.
4. The API contract: five endpoints, idempotent registration, forward-only status moves, and a normal card for an unknown number.
5. The waiting list in arrival order, after a priority rule was tried and dropped.
6. Every card is a front-desk card.
7. V1 covers the cases found in the example data, with a written reading of that data.
8. The model's status stored on each saved card.
9. The model workflow: Jev routes, and a small language model writes.
10. The engineering standards, the card's details, the tests and the delivery plan.
11. The result prepared before the call, with three gates that stop a wasted run.
12. Names replaced by variables, and the card as a template filled from the database.
13. Presidio as a second layer of detection, placed in V1.1.
14. A context file for the coding assistant, and an index of every decision.

## Where the author corrected or rejected the assistant

| The assistant proposed | The author chose | Why |
| --- | --- | --- |
| No UI at all | One small demo page, built last | It shows the behaviour to people who do not read JSON |
| Numbered SQL files with a custom runner | Alembic | It is the standard a Python team already knows |
| Plain SQL for every query | The ORM everywhere, with a written fallback | One way of querying, and a clear trigger for the exception |
| A version constant in code for the card layout | A versions table | Any stored card can be matched to its layout |
| A waiting list ordered by the model's reading of urgency | Plain arrival order | Predictable, and independent of the model. A hard-coded rule was added and then dropped as too easy to get wrong |
| The plan's README inside `plan/` | The README at the root | It is the first file a reviewer opens |
| The model's status only in the API response | A status column on the stored card | A past card must still say whether the model's line was there |
| One model call with one prompt | A workflow with guards, a router, a writer and a judge | The input must be limited, the topic checked and the answer verified |
| Leaving out only the client's name | Variables for every name, and the card as a template | No name leaves the system, and a prepared line is filled with current data |
| Preparing results once, after the data load | Preparation on every change the system receives | A note left on a call should be ready for the next call |

The author also set the pace more than once: "we are spending too much time on the data", "I don't want to create complexity", "let's keep that simple".

## Where the assistant pushed back, and the author agreed

- **Presidio was not built into V1.** The author suggested it. The assistant pointed out that the brief asks for an answer to the Legal scenario, not an implementation, and that it would change nothing on the example data. It became V1.1.
- **A language model stays in the product.** Jev returns a choice and writes no text. The assistant kept a language model for the line, because the brief requires an LLM. The author confirmed that as the goal: Jev routes, and the language model handles what needs understanding.
- **Scope.** Late in the session the assistant re-read the brief and flagged its warning about over-engineering. The author's answer was to build V1 first and to add the rest after it.

## What the assistant got wrong

- **A model name.** The author named Jev by voice. The assistant wrote "Claude Haiku" into the plan. The author corrected it, and the assistant then researched the model and rewrote the plan.
- **A list of values.** It described four values for the model's status when the API contract already listed six.
- **A count.** It proposed five kinds of client message without counting them. Asked whether every message fitted, it counted all 47 and corrected the list.
- **A recommendation presented as a fact.** One early table mixed what the data says with what the assistant advised. The author asked which was which, and the plan files now keep facts and interpretation apart.
- **Its first decision log** was weaker than the author's earlier analysis in four places, and was aligned with it.

## What was checked, and what was not

- **Checked on the web, with sources:** that Jev exists on OpenRouter, its model id, its separate endpoint, its price and what is published about its data retention; the current state of Presidio; and the tooling named in the standards.
- **Not checked:** nothing was run. No request was sent to any model, so every latency figure in the plan is a published number and not a measurement. The first step of the build that uses the key tests whether the key allows Jev at all.
