# Engineering standards

How the code, the tests, the documentation and the history of this repository are kept at a high standard. The rule behind every choice: a standard is enforced by a tool, not by memory. If a rule cannot be checked automatically, it is written as a short checklist item.

The stack (Python 3.12, FastAPI, PostgreSQL 16, SQLAlchemy, Alembic) is decided in [scope.md](scope.md) and [database.md](database.md). The tool choices below are recommended and marked for review.

## Tools

| Job | Tool | Why this one |
| --- | --- | --- |
| Python, dependencies, lockfile | uv, with `pyproject.toml` and a committed `uv.lock` | One tool; the lockfile makes every install the same |
| Formatting and linting | Ruff, for both | One fast tool replaces four older ones |
| Type checking | mypy, in strict mode on `app/` | The checker most reviewers know, with mature support for SQLAlchemy 2 and Pydantic 2 |
| Tests | pytest, with coverage reported | The standard; see [tests.md](tests.md) |
| Hooks before a commit | pre-commit | Runs the cheap checks before a commit exists |
| Secret scanning | gitleaks, before each commit and before the bundle | The brief says the API key must be left out of everything |
| Continuous integration | GitHub Actions, one job | Runs on every push; the workflow file travels with the repository |
| Containers | Docker and Docker Compose | One line starts the database and the server |

Newer type checkers exist (ty, Pyrefly, Pyright). mypy is preferred here because a false alarm from a young tool costs time that a short exercise does not have.

## Project layout

```
app/
  main.py          the application, its startup and its error handlers
  config.py        settings, read from the environment
  db.py            the engine and the session
  clock.py         the application clock
  models.py        the ORM models
  queries.py       every database query
  rules.py         the clinic's rules that the card and the model's input share
  schemas/         request and response models
  api/             the routers: calls and callers
  services/        the card builder and the call rules
  workflow/        the model workflow, one module per step
alembic/           migrations
prompts/           the prompt of the model and of the judge
scripts/           seed, output.json, benchmark, evals
tests/             unit and integration tests
evals/             the golden cases and the saved results
data/              clinic.json and calls.json
plan/              the decisions
docs/              what was built, written from the code, with its diagrams
.claude/           the assistant's settings and its guard hook, with tests
```

- A router only reads the request and returns the response. Rules live in `services/` and `workflow/`.
- Each workflow step is one module, so it is tested alone: `input_guard.py`, `model_step.py`, `routing.py` and `output_guard.py`. `runner.py` calls them in order, and `client.py` is the client of OpenRouter. `timeline.py` builds the timeline of a phone number, and `facts.py` works out the facts that need date arithmetic. Both are pure functions.
- **Imports go one way only:** `api/`, then `services/`, then `workflow/`, then `rules.py` and `queries.py`, then `models.py`. A module imports only from what comes after it.
- **The rules that two packages use have one home.** The card builder and the model's input share a few pure rules, such as which visits are shown, which message still waits for a reply, and which visit was a recent procedure. They live in `rules.py`, below both packages. Before 5 December 2026 the input guard imported them from `services/card.py`, so the two packages imported each other.
- **A test checks the direction** where it once went wrong: `tests/test_layers.py` fails when the workflow imports the services or the routers. The rest of the direction is a rule for review.
- **The queries have one home.** The card builder does not query, so every database query lives in `queries.py`.
- **No heavier pattern.** No repository classes, no use-case classes and no dependency-injection container: with five endpoints they add files and no protection.

## Code

- **Types everywhere.** Every function has type hints, and mypy runs in strict mode. `Any` is allowed only where outside data enters.
- **One definition for each list.** Call statuses, model statuses and intents are each defined once as an enum. The database CHECK, the Pydantic model and the OpenAPI file all come from it.
- **Pure functions for rules.** The card builder takes records and a clock, and returns a card. It does not query, and it does not read the time itself. That makes each rule a unit test.
- **Injected dependencies.** The database session, the clock and the model client are passed in. Tests replace them without patching internals.
- **Async for I/O.** Routes, database access and model calls are async. No database connection is held while a model is called.
- **A timeout on every network call.** No call to a model can wait without a limit.
- **Errors in one place.** Domain errors are plain exception classes. One handler turns them into problem JSON (RFC 9457). No bare `except`.
- **Time is zone-aware.** A datetime without a zone is a lint error.
- **Logs are structured.** Each line carries the call id and the step. Message text, client names and the API key never appear in a log.
- **Small functions, clear names.** Comments say why, not what. No dead code and no commented-out code.

### Ruff rules

Line length 100. Ten rule sets: `E`, `F`, `I`, `B`, `UP`, `SIM`, `RUF`, `ASYNC`, `DTZ` and `T20`.

| Rule set | What it protects |
| --- | --- |
| `E`, `F` | Errors and unused code |
| `I` | Sorted imports |
| `B` | Likely bugs |
| `UP`, `SIM` | Current and simple Python |
| `RUF` | Ruff's own checks |
| `ASYNC` | No blocking call inside async code |
| `DTZ` | Zone-aware datetimes |
| `T20` | No `print` left in the code |

Which ten are kept is recommended, for review.

## Database

- Table and column names are lower snake case. Datetimes end in `_at`, dates in `_date`.
- Every constraint and index has an explicit name, set by one naming convention on the metadata.
- One migration per change, each with a descriptive name, each reversible. An applied migration is never edited.
- `schema.sql` is generated from the migrations, never written by hand. A test fails if it is out of date.
- Filtering and joining are done in SQL, not in Python.

## API

- Every route declares its response model, its status codes, a summary and a description.
- Every error response is documented, with the problem JSON shape.
- Request and response examples are part of the schema, so `/docs` is usable as it is.
- [openapi.yaml](openapi.yaml) is the contract written in the plan. The served schema is generated from the code, and no test compares the two.

## Documentation

| Where | What it holds |
| --- | --- |
| `README.md` | The eight sections the brief asks for, kept short, with links |
| `plan/` | Every decision, with its reason, its alternatives and its cost |
| Docstrings | Where they say what the name and the types do not: the reason for a rule, or a case that is easy to miss |
| `/docs` | The Swagger page, generated from the code |
| `prompts/` | The prompt of the model and the prompt of the judge, as plain files |
| Commit messages | Why each change was made |

A decision that changes is changed in `plan/` in the same commit as the code.

## Git

- One logical change per commit. The history reads as the build order in [overview.md](overview.md).
- The subject is an imperative sentence of at most 72 characters. The body says why.
- Every commit passes the checks. No "fix lint" commits after the fact.
- Commits made with an AI assistant carry a `Co-Authored-By` line, so the use of AI is visible in the history.
- `.env` is ignored by git. `.env.example` lists every variable without a value.

## Continuous integration

One workflow with one job, on every push and pull request.

| Step | What it runs |
| --- | --- |
| Lint | `ruff check` and `ruff format --check` |
| Types | `mypy` |
| Tests | PostgreSQL 16 as a service, the migrations, then `pytest`, with coverage reported |

- Dependencies are installed from the lockfile, with `uv sync --locked`.
- The tests never call a real model. CI holds no API key.
- The secret scan is not in CI. It runs before each commit, and over the whole history before the bundle.

### No continuous deployment

There is no deployment target: the deliverable is a git bundle. The delivery steps are a checklist with commands, in [delivery.md](delivery.md).

## Security

- The API key lives only in `.env`, which git ignores. It is never printed, logged, committed or pasted.
- gitleaks runs before each commit.
- Before the bundle is made, the whole history is scanned.
- The container runs as a non-root user, from a slim image.
- Only the data a model needs is sent to it. See the input guard in [ai.md](ai.md).

What can go wrong, what answers it, and what real use still needs are on one page: [security.md](security.md).

## Local commands

| Command | What it does |
| --- | --- |
| `docker compose up` | Starts PostgreSQL, applies the migrations, loads the data and starts the server |
| `make check` | Lint, types and tests, the same as CI |
| `make output` | Writes `output.json` |
| `make benchmark` | Times the eight calls with an empty cache, then again |
| `make evaluate` | Runs the evals: the golden cases, three times each, with the checks and the judge |
| `make bundle` | Scans the history for secrets, then creates the git bundle |

## Definition of done, for every commit

1. `make check` passes.
2. New behaviour has a test, written before the code.
3. Public code has types. A docstring is written where it says what the name and the types do not.
4. The plan and the README still say what the code does.
5. No secret, no `print`, no dead code.

## Simple tooling, on purpose

- **Decision:** uv, Ruff with ten rule sets, mypy in strict mode on `app/`, one CI job, and a secret scan before each commit and before the bundle.
- **History of this decision:** the first standards had fifteen rule sets, six CI jobs, a coverage gate, a docstring on every public name, and a test comparing two copies of the API contract.
- **Why:** the reviewer receives a bundle and never sees a CI run. A forced docstring repeats the function's name, and a coverage gate invites tests written for the number.
- **Trade-off accepted:** fewer automatic checks. There is no dependency audit.

## Rules for the AI assistant

The same standards apply to code written with an AI assistant. The assistant's context and rules are in `CLAUDE.md`, at the root of the repository.

- Read `plan/` before writing code, and follow it.
- One build step per commit, and `make check` before each commit.
- Write the test first, and see it fail, before the code. Never edit a golden case to make an eval pass.
- Never read, print or commit `.env`.
- A hook, `.claude/hooks/guard.py`, runs before each tool call. It refuses anything that reads or prints `.env` or the key, and a short list of commands that destroy work or publish it. Its tests run with `make check`.
- A step is done when its checks ran and their output was read. A new test is checked once by breaking the code it covers.
- When the plan and the code disagree, stop and say so. Do not silently change either.
- Every correction made by the author is noted for the README's "AI workflow" section.

## Sources

- [Modern Python Tooling Checklist](https://pydevtools.com/tooling-checklist/)
- [FastAPI Best Practices](https://github.com/zhanymkanov/fastapi-best-practices)
- [Using uv in GitHub Actions](https://docs.astral.sh/uv/guides/integration/github/)
