# Delivery

What is handed in, in which order it is built, and what is checked before it is sent. The choices here are recommended, for review.

## What the brief asks to receive

| Item | Where it is | Status |
| --- | --- | --- |
| The code | `app/`, `alembic/`, `scripts/`, `tests/`, `evals/` | Built, steps 1 to 10 |
| README: setup, with one line that starts the server | `README.md` | Written |
| README: one example request per endpoint | `README.md` | Written. Each request was run |
| README: AI workflow, with one or two corrections of the AI | `README.md` | Written. The author adds how the generated code was reviewed |
| README: LLM decisions | `README.md` | Written, with the measurements |
| README: assumptions, tradeoffs and scope decisions | `README.md` | Written |
| README: the answer to the scope change from Legal | `README.md` | Written |
| The prompts | `prompts/` | Written |
| `output.json` | Repository root | Generated with `make output` |
| The `CREATE TABLE` statements | `schema.sql`, generated from the migrations | Generated |
| A git bundle with the full history | Sent through the application form | Last step |
| An export of the AI sessions, optional | `ai-sessions/` | The planning summary is written. The build session is exported by the author, with `/export` |

## Build order

One step per commit, so the history reads as the plan. Each commit passes `make check`. Within a step, the test is written before the code.

| # | Step | Done when |
| --- | --- | --- |
| 1 | Tooling: `pyproject.toml`, lockfile, Ruff, mypy, pre-commit, CI, Dockerfile, Compose, `.env.example` | `docker compose up` starts an empty app, and CI is green |
| 2 | One test request to each candidate model with the key | Each candidate is known to keep to the JSON schema, or is dropped |
| 3 | ORM models, the first migration and `schema.sql` | The migrations apply to an empty database |
| 4 | Seed of the clinic data | The counts match the files |
| 5 | The call endpoints: register, list, get, update | Tests T6, T7 and T13 pass |
| 6 | The card facts, the priority flag and `GET /callers/{phone}` | The eight cards are correct with the workflow switched off, and tests T1 and T32 pass |
| 7 | The stored card and the note on the next card | Tests T2 and T3 pass |
| 8 | The model workflow: guards, the model step, routing, stored results and statuses | Tests T5, T11, T12, T17, T20, T24, T28 and T31 pass with fake models |
| 9 | Preparation: after the data load and after a change to a call. Then the seed of the eight calls, through the same path as `POST /calls` | Tests T21, T22 and T23 pass, and the eight calls are in the list |
| 10 | The evals against the golden cases, and the benchmark, with the real models | The thresholds are met, or the README says what failed, and the results are saved |
| 11 | README and `output.json` | Every section the brief asks for is written |
| 12 | V1.1, only when everything above is finished: the demo page | It leaves the checks green |

Step 2 comes early on purpose. It takes minutes, and its answer decides how step 8 asks the model for JSON.

## The seed

- The clinic data is loaded from `data/clinic.json`. Loading twice changes nothing.
- The workflow then runs once for every phone number on file, and stores each result.
- The command is `python -m scripts.seed`. Compose runs it after the migrations and before the server, so the first request already finds the eight calls. It prints counts only.
- The eight calls of `data/calls.json` are registered through the same code as `POST /calls`, so each gets its card, from the stored results.
- **Without a key the seed still works.** The cards are saved with their facts, and their model status is `off`. A reviewer can start the project with no key at all.

## output.json

- `make output` starts from a scratch database, loads the data as the seed does, and saves the response of `GET /calls` and of `GET /callers/{phone}` for the eight numbers.
- It is generated with the real models, so it shows the cards as a receptionist would see them.
- It is generated once, at the end, and committed.

## Time budget

The brief expects four to six hours of building.

| Block | Steps | Time |
| --- | --- | --- |
| Foundation | 1 to 4 | 75 minutes |
| Calls and cards | 5 to 7 | 105 minutes |
| Model workflow | 8 to 10 | 90 minutes |
| README and output | 11 | 45 minutes |
| Reserve | | 30 minutes |

V1.1 is outside the budget. It is started only when everything above is finished.

## The AI sessions

The brief makes this optional, and asks for secrets and personal data to be removed.

| File | What it is | When |
| --- | --- | --- |
| `ai-sessions/planning-summary.md` | A summary of the planning session, labelled as a summary. The raw conversation holds personal data, so it is not included | Written |
| `ai-sessions/build-session.txt` | The export of the build session, made with `/export` in Claude Code | At step 11 |

Before the export is committed, it is searched for the key's prefix, for `.env` content and for personal data, and read once.

## Checks before sending

1. **A clean copy works.** Clone the bundle into an empty folder, add a key, run the one line from the README, and run the tests.
2. **No key anywhere.** Scan the whole history with gitleaks, and search it for the key's prefix. Check that `.env` was never committed.
3. **`output.json` is current.** It was generated from the final code.
4. **`schema.sql` is current.** It matches the migrations.
5. **The README is complete.** Every section the brief names is present, and each example request was run.
6. **The repository is private.**
7. **The bundle is complete.** Create it with `git bundle create <name>.bundle --all`, then run `git bundle verify` on it.

## Still to confirm

- The file name of the bundle, which the brief asks to be the author's name.
