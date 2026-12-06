# Database

PostgreSQL 16. The tables are defined once, in `app/models.py`. The migration in `alembic/versions/` creates them, and [`schema.sql`](../schema.sql) holds the same statements as plain SQL.

![Data model](diagrams/data-model.svg)

The source is [diagrams/data-model.mmd](diagrams/data-model.mmd). Solid lines are foreign keys. The dashed line from clients to calls is a match on the phone number, not a key. The single-row `clinic` table has no relations and is left out of the diagram.

## The tables

| Tables | What they are |
| --- | --- |
| `clients`, `pets`, `appointments`, `invoices`, `staff_notes`, `messages` | The clinic's records, loaded from `clinic.json`. The API only reads them |
| `clinic` | One row: the name, the time zone, and the date to treat as now |
| `calls` | One row for each call. Its status and its note change |
| `call_cards` | The card that was shown for a call, as JSON. One for each call, never updated |
| `card_versions` | The layouts a card can have, each with the JSON Schema of the card |
| `llm_calls` | One row for each time the model was asked. Rows are only added |

## The constraints worth knowing

| Rule | How the database holds it |
| --- | --- |
| A phone number is in E.164 format | A CHECK on `clients.phone` and on `calls.from_phone` |
| Two clients can share a number | `clients.phone` has an index and is not unique |
| A call belongs to a number, not to a client | `calls.from_phone` is no foreign key. It can match no client, one or two |
| A status and its timestamps always agree | One CHECK on `calls`: a ringing call has no `answered_at` and no `ended_at`, an answered call has only `answered_at`, a missed call has only `ended_at`, an ended call has both |
| A note has at most 500 characters | A CHECK on `calls.note` |
| A stored card is never changed | A trigger on `call_cards` refuses every UPDATE |
| A stored card is a front-desk card | A CHECK allows only the audience `front_desk` |
| A call has at most one card | `call_cards.call_id` is the primary key and a foreign key to `calls` |
| A cancelled visit has a cancellation time, and no other visit has one | A CHECK on `appointments` |
| A pet that died has the date | A CHECK on `pets` |
| What was paid is between zero and the total | A CHECK on `invoices` |
| A closed list of values stays closed | A CHECK on each status, role, direction and visibility column. Each list is one enum in `app/models.py`, and the CHECK is built from it |
| There is one clinic | A CHECK on `clinic`: `id = 1` |

Money is stored in whole cents, as integers. Every time is stored with its zone.

## The indexes

| Index | What uses it |
| --- | --- |
| `calls (received_at)`, only where the status is `ringing` | The waiting list. A partial index, so it stays small |
| `calls (from_phone, received_at DESC)` | The latest note of a number, and its earlier calls |
| `clients (phone)` | The clients on a number |
| `messages (client_id, sent_at DESC)` | The messages of the last 90 days |
| `appointments (pet_id, scheduled_at)` | The visits of a pet |
| `llm_calls (input_hash)` | Finds a stored result of the model |
| `llm_calls (call_id)` | The model steps of a call |
| `pets`, `invoices` and `staff_notes`, each on `client_id` | The records of a client |

## What is stored about the model

- **`call_cards`** keeps the card as it was shown, with three values beside it: the layout version, the status of the model step, and the workflow version. A card shown last month reads back exactly as it was, even after the layout changes.
- **`llm_calls`** keeps a hash of the input and never the input. It does keep the model's answer, which can name a pet. `call_id` is null when no call was being registered: a preparation, a `GET /callers/{phone}`, or an answer that arrived late. `client_id` is null on a shared number.
