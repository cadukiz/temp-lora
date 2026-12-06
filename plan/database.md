# Database

The schema mirrors the two source files and adds four tables for what the API creates: calls, the stored card, card versions and a log of model calls.

![Data model](../docs/diagrams/data-model.svg)

The diagram was checked against `app/models.py` on 5 December 2026 and moved to `docs/diagrams/`, so there is one copy. Its source is [data-model.mmd](../docs/diagrams/data-model.mmd). Solid lines are foreign keys. The dashed line from clients to calls is a match on the phone number, not a key. The single-row `clinic` table has no relations and is left out of the picture.

## Source data

These are the entities exactly as the files provide them.

| Entity | Fields | Rows |
| --- | --- | --- |
| clinic (top level of `clinic.json`) | `today`, `clinic.name`, `clinic.timezone` | 1 |
| `clients` | `id`, `name`, `phone`, `client_since` | 8 |
| `pets` | `id`, `client_id`, `name`, `species`, `status`, `status_date` | 8 |
| `appointments` | `id`, `pet_id`, `date`, `time`, `reason`, `status`, `cancelled_at`, `cancelled_by` | 10 |
| `invoices` | `id`, `client_id`, `issued`, `total_cents`, `paid_cents` | 5 |
| `staff_notes` | `id`, `client_id`, `visibility`, `text` | 4 |
| `messages` | `id`, `client_id`, `direction`, `sent_at`, `text` | 47 |
| calls (`calls.json`) | `call_id`, `from`, `answered_by_role` | 8 |

## Tables

| Table | Columns | Constraints |
| --- | --- | --- |
| `clinic` | name, timezone, today | Single row |
| `clients` | id, name, phone, client_since | Phone indexed and not unique; E.164 format check |
| `pets` | id, client_id, name, species, status, status_date | Status is `active` or `deceased`; `status_date` required when deceased |
| `appointments` | id, pet_id, scheduled_at, reason, status, cancelled_at, cancelled_by | Status is `scheduled`, `completed` or `cancelled`; cancellation fields set only when cancelled |
| `invoices` | id, client_id, issued, total_cents, paid_cents | Integers; `0 <= paid_cents <= total_cents` |
| `staff_notes` | id, client_id, visibility, body | Visibility is `front_desk` or `vet_only` |
| `messages` | id, client_id, direction, sent_at, body | Direction is `inbound` or `outbound` |
| `calls` | id, from_phone, answered_by_role, status, note, received_at, answered_at, ended_at | Status is `ringing`, `answered`, `missed` or `ended`, tied to its timestamps by one CHECK; note is at most 500 characters |
| `call_cards` | call_id, card_version_id, card, model_status, workflow_version, audience, created_at | One row per call; `card` is JSONB; `model_status` is one of six values; a trigger refuses updates |
| `card_versions` | id, name, structure, created_at | Name is unique; `structure` is the card's JSON Schema |
| `llm_calls` | id, call_id, client_id, step, input_hash, model, workflow_version, outcome, latency_ms, input_tokens, output_tokens, output, created_at | Append-only; cache, metrics and audit log; stores no prompt text |

Two columns wait for confirmation in [card.md](card.md): `messages.automated`, which the loader sets from a list of known openings, and `calls.client_id` (D15), which is recommended for V2. The diagram shows both.

## Decisions

### D4 Two clients can share one phone number

- **Decision:** `clients.phone` is indexed and not unique. A call stores the number it came from and has no required link to a client.
- **Why:** in the data, Marcus and Priya Oyelaran are two clients with the same number and different pets. A number can also match nobody. The card shows every client on the number, each with their own pets.
- **Alternatives considered:** one client per phone; guessing the most recent client.
- **Trade-off accepted:** the receptionist has to ask who is calling.

### D17 Ownership follows the files

- **Decision:** the phone is a field on the client, and a pet has exactly one client.
- **Why:** that is what the data shows, and the shared-number card already covers a household on one phone.
- **Alternatives considered:** join tables for several phones per client and several owners per pet.
- **Trade-off accepted:** a pet with two owners on different phones is not modelled.

### D21 The files' ids are the primary keys

- **Decision:** ids such as `c1`, `p1`, `m141` and `call-1` are kept as text primary keys.
- **Why:** every card lists the records it relied on, so a card can be checked against `clinic.json` by eye. No translation step is needed at load.
- **Alternatives considered:** numeric or UUID keys, with the original id in a unique column. In a system designed from scratch that would be the choice.
- **Trade-off accepted:** text ids do not sort usefully, so nothing is ordered by id.

### Timestamps are zone-aware

- **Decision:** every timestamp is stored as `timestamptz`. The clinic row holds the zone name, `America/Bogota`. An appointment's separate `date` and `time` become one `scheduled_at`.
- **Why:** times in the files have no zone. Read as UTC, a message sent on Monday at 21:40 would be reported as Tuesday. An offset alone does not identify a place, so the zone name is stored once on the clinic.
- **Alternatives considered:** local timestamps without a zone, as in the files.
- **Trade-off accepted:** every time is converted to the clinic's zone when a response is built. The first plan set the zone on each database connection. That would change nothing: the driver, asyncpg, returns every `timestamptz` in UTC whatever the session's zone. So the conversion is one function in the card builder, and a test reads a card whose message was sent late on a Monday evening.

### D3 The card is stored as a frozen snapshot

- **Decision:** when a call arrives, the full card is stored in `call_cards` as one JSON document. It is never updated; a database trigger refuses any update.
- **Why:** the brief requires that the card the receptionist saw can be retrieved for any past call. Only a stored copy stays correct after the records change.
- **Alternatives considered:** rebuilding the card from current data; normalized card tables.
- **Trade-off accepted:** the snapshot is deliberately not normalized. The card is read-only; what the receptionist writes is the note, which is stored on the call.

### D29 Each stored card records the model's status

- **Decision:** `call_cards` has a `model_status` column, written once together with the card. A CHECK limits it to six values.

  | Value | Meaning |
  | --- | --- |
  | `ready` | The model's line is on the card |
  | `skipped` | The workflow stopped on purpose: there was nothing to read, or the topic is not covered |
  | `late` | The model did not answer within the time limit |
  | `invalid` | The model's answer failed the checks |
  | `error` | The provider failed |
  | `off` | The model is switched off |

- **Why:** a past card must say whether the model's line was there, and why not when it was missing. Without the column that could only be worked out from the model log.
- **Where it shows:** the API returns it as `meta.model_status`, for a new call and for a past call alike.
- **Alternatives considered:** computing the status for the response only, which is lost once the response is sent; reading it back from `llm_calls`, which needs a second query and gives no answer for a card that made no model call.
- **Trade-off accepted:** the status is also visible in the model log as `outcome`, so the same fact sits in two places. The card's column is the record of what was shown; the log is the detail behind it.
- **Next step:** a `processing` value, for a call that arrives while a preparation is still running. See the [roadmap](roadmap.md).

### D22 Card versions

- **Decision:** `card_versions` holds each card layout (id, name, structure). Every stored card references its version. New cards always use the latest version, which is the highest id.
- **Under review:** a version number on each card is recommended as simpler. Until it is decided, the versions table stays.
- **Why:** stored cards are frozen, so old cards keep old layouts. A reader of a past card needs to know which layout it follows.
- **Alternatives considered:** a version constant in code; an active flag on versions.
- **Trade-off accepted:** one more table. The structure is exported from the card's typed model, and a test fails if the table and the code disagree.
- **Not to be confused with:** `workflow_version`, which records which version of the model workflow wrote the card's line. See D31 in [ai.md](ai.md).

### D24 Idempotency and trace

- **Decision:** the `call_id` sent with a new call is the idempotency key. The same id with the same number returns the existing call and creates nothing. The same id with a different number is refused with 409.
- **Why:** phone systems retry. Without this, a retry would create a second card and a second model call.
- **Trace:** every row in `llm_calls` records the `call_id` that triggered it and a `step` naming the node, so a flow with several model steps can be followed.
- **Alternatives considered:** generating ids on the server; a key built from the number and the time.
- **The id is optional:** a sender that has no id leaves it out, and the API creates one.
- **Trade-off accepted:** a request sent without a `call_id` cannot be recognised as a repeat.

### D23 Messages can come from any channel

- **Decision:** the design never depends on how a message arrived.
- **Why:** the brief calls them text messages, and the data has no channel field. A message could be an SMS, an email, a chat or a voice transcription.
- **Consequences:** message text is always untrusted input; each message is capped in length before it is sent to the model; the card says "message".
- **Trade-off accepted:** no `channel` column, because there is no data to fill it.

### Notes

- **Call note:** one note per call, stored on the call. It appears on the next card for that number, including for a number that matches no client.
- **Staff notes:** read-only seed data, linked to a client. Front-desk notes are shown word for word and are never classified, because they carry no category.

## Integrity rules

- Every closed value set has a CHECK constraint, so the database refuses a value the code should never send.
- Money is stored as integer cents, with `0 <= paid_cents <= total_cents`. The unpaid invoices are selected in SQL, and the card builder adds up what is left on each, as integers. The card shows those invoices as well, so one query serves both.
- A call's status and its timestamps are tied by one CHECK: an answered call has `answered_at`, an ended call has `ended_at`.
- Answering a call is one conditional update that succeeds only while the call is ringing, so two requests cannot both answer it.
- No database connection is held while waiting for the model.

## Indexes

Eight indexes beyond the primary keys, each for one named query. PostgreSQL indexes primary keys by itself, but not foreign keys, so those are declared.

| Index | Query it serves |
| --- | --- |
| `clients (phone)` | Find the clients behind a caller's number |
| `pets (client_id)` | List a client's pets |
| `appointments (pet_id, scheduled_at)` | Find a pet's next and last appointment |
| `invoices (client_id)` | Compute a client's outstanding balance |
| `staff_notes (client_id)` | Fetch a client's notes, filtered by visibility |
| `messages (client_id, sent_at DESC)` | Read a client's recent messages, newest first |
| `calls (from_phone, received_at DESC)` | Find earlier calls and the latest note for a number |
| `calls (received_at) WHERE status = 'ringing'` | Build the waiting list; a partial index that stays small |

The model log adds `llm_calls (input_hash)` for the cache lookup and `llm_calls (call_id)` for the trace.

With eight clients PostgreSQL scans the tables and ignores these indexes, which is correct at that size. They exist for the production case, where a card starts with one indexed lookup on the phone number and then follows indexed keys.

## D10 Migrations and the query layer

### Migrations: Alembic

- **Decision:** Alembic manages the schema. The first migration creates every table. The `CREATE TABLE` statements the brief asks for are exported from Alembic into `schema.sql`.
- **Why:** it is the standard tool in Python teams, with versioned and reversible changes, and it pairs with the ORM.
- **Alternatives considered:** a single `schema.sql` applied once; numbered SQL files with a small custom runner.
- **Trade-off accepted:** more setup than one SQL file.
- **Rules:** one migration per change; an applied migration is never edited; seed data is separate from the schema and safe to load twice.

### Queries: plan A, the ORM everywhere

- **Decision:** every query goes through the SQLAlchemy ORM.
- **Why:** the app has about ten queries, all indexed lookups. One way of querying keeps the code small, and the models feed Alembic.
- **How it stays fast:** each table is read once for all the clients on the number, which prevents one query per row. A card takes nine queries: the clinic, the latest note, the clients, their pets, appointments, unpaid invoices, front-desk notes, messages, and the earlier calls that have a note or were missed. A test fixes that number, whether the client has one pet or twenty.
- **What is filtered where:** messages and calls grow without limit, so they are cut by date in SQL, at ninety days. That is how far the timeline of the model reads. The card keeps its thirty days, in code (D13). A pet has tens of visits in its life, so all of them are read and the card builder chooses which to show, where each rule is a unit test.
- **Alternatives considered:** plain SQL for every query.
- **Trade-off accepted:** some ORM overhead per row on the card read.

### Queries: plan B, documented and not built

- **Trigger:** the query-count test fails, or the card's database time goes over its budget.
- **Action:** that single query is rewritten in plain SQL and run in the same session. Nothing else in the architecture changes.

## Seed

- The seed loads `clinic.json` and `calls.json`, and running it twice changes nothing.
- Local times are converted to zone-aware timestamps using the clinic's zone.
- The eight seeded calls go through the same code path as a live call.

## Known gaps and next steps

| Gap | What it means | Next step |
| --- | --- | --- |
| No notes about pets | A staff note links to a client only, even when its text is about a pet | A pet link on notes |
| Staff notes are open text | No category, date or author; only a visibility | A category, a date and an author |
| Few pet details | Name, species and status only; pet context comes from appointments | Breed, age and medical history |
| No message channel | The data does not say how a message arrived | A `channel` column |
| No reply link on messages | Whether a message was answered is inferred from order and time | A reply-to link and an answered status |
| One note per call | Several notes would need a new table and a sixth endpoint | A call-notes table |
| One owner per pet, one phone per client | Co-owners on different phones are not modelled | Join tables for owners and phones |
| Data growth | Messages, calls, stored cards and the model log grow without limit | Partition those tables by date, then archive old partitions to cheaper storage |
