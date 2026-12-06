# The card

What the receptionist sees when the phone rings, and what each row of the waiting list shows.

The card has two parts. The **top** is read in two seconds. The **details** sit below it and are read during the call. Points marked "Recommended, for review" are not yet confirmed.

## Decided

| Id | Decision |
| --- | --- |
| D25 | The top has three lines, in this order: who is calling, why they are probably calling, and the next appointment |
| D26 | Line 1 shows the client's name and each pet's name, with a flag saying whether the pet is alive, and the date when it is not |
| D4 | A number shared by several clients gets one card. It lists every client, and asks which pet the call is about. Only living pets are offered: `ask_which_pet` is true when several clients share the number and more than one of their pets is alive |
| D11 | A number that is not on file gets a normal card that says so |
| D5 | Every card is a front-desk card. Vet-only notes never reach it |
| D3 | The card of each call is stored as it was shown, and never changes |
| D29 | Each stored card records what happened with the model workflow |
| D41 | A call whose pet had a recent procedure is flagged as high priority. The call is not moved in the list |
| | Front-desk notes are shown word for word |

## The top

| Line | Field | Comes from | Example |
| --- | --- | --- | --- |
| 1 | `who` | The database | Leona Varga. Tomato, cat, alive |
| 2 | `likely_reason` | The model workflow, see [ai.md](ai.md) | Tomato has barely eaten since her surgery on 6 March |
| 3 | `next_appointment` | The database | 20 March, 09:00, post-surgery recheck |

- **Line 1 on a shared number:** the client with the most recent activity comes first. It is a hint, not a guess presented as fact.
- **Line 2 can be empty.** When the workflow writes no line, the field is null and the status says why.
- **Line 2 is stored as it was written.** The model writes it, or code does for an intent that gets a fixed line. The design in which the line is a template with variables is documented in [anonymization.md](anonymization.md) and not built (D40).
- **Line 3** is the earliest scheduled appointment in the future, among all the pets on the number. It is null when there is none.

The waiting list shows the top of each card and its priority, so an urgent call can be seen without opening it.

## The details

Recommended, for review.

| Field | What it holds | Rule |
| --- | --- | --- |
| `alerts` | Short warnings written by code | See below |
| `last_call` | The latest note left on an earlier call from this number, with the time that call came in | This is how a note reaches the next card. A later call with no note, such as a missed call, does not hide an older note |
| `appointments` | Scheduled visits, the last completed visit of each pet, and visits cancelled in the last 30 days | Reasons are shown word for word |
| `staff_notes` | Front-desk notes | Word for word. Vet-only notes are filtered out in the database query |
| `balance` | What each client owes, with the unpaid invoices | In cents, computed from the invoices |
| `recent_messages` | The client's messages of the last 30 days, at most three | Word for word, capped in length, marked as the client's own words |

### Alerts

An alert is a fact that the database can state without a model.

| Alert | Rule | In the example data |
| --- | --- | --- |
| `message_waiting` | The client's latest message of the last 30 days has no later reply written by a person | Dana, Elliot, Sam, Leona |
| `appointment_cancelled` | A visit dated in the future, or in the last 30 days, was cancelled | Tomás: Saturday's visit, cancelled in the app on 11 March |
| `recent_procedure` | A pet on the number had a procedure in a completed visit of the last 14 days | Leona: Tomato's dental extraction, a surgery, on 6 March |

- **Which clinic messages are automatic:** the data has no field for it. The loader marks a clinic message as automatic when it starts with one of the known openings: "Reminder:", "Your invoice" and "How was your recent visit". The list is configuration. Without this rule, Leona's question would look answered, because three automatic messages came after it.

- **What counts as a procedure:** the reason of the visit holds a word from a configured list. The list starts with "surgery", the one word the example data needs. Only completed visits are read, so a visit that just mentions a surgery, such as a scheduled "Post-surgery recheck", is not matched. The list is recommended, for review.

### Priority

D41. A card with the alert `recent_procedure` has the priority `high`. Every other card has `normal`.

| Field | What it holds |
| --- | --- |
| `priority.level` | `high` or `normal` |
| `priority.reason` | The procedure and its date, for example "Dental extraction (surgery), 6 March". Null when the level is `normal` |
| `priority.evidence` | The id of the visit, for example `a7` |

The waiting list shows it on each row. It does not change the order of the list. The decision is in [api.md](api.md). The field names are recommended, for review.

## Recommended choices, for review

### D12 Money is a fact in the details

- **Recommendation:** the balance is shown in `details.balance`, never in the top, and never written by a model.
- **Why:** money is not why the receptionist picks up, and a wrong amount does real harm. A number computed from the invoices cannot be changed by a message.
- **Alternatives considered:** a balance line in the top, which gives money the same weight as the reason for the call; leaving the balance off the card, which hides a fact the front desk needs.
- **Trade-off accepted:** the screen decides how visible the balance is.

### No fallback text on line 2

- **Recommendation:** when the workflow writes no line, line 2 stays empty. The client's recent messages are in the details, as quotes.
- **Why:** an earlier idea was to put the client's latest message on line 2. That would place a planted instruction at the top of the card, in the position of trusted text.
- **Alternatives considered:** the latest message on line 2; a fixed line written by code for each intent.
- **Trade-off accepted:** a card can have an empty second line. The alerts and the quoted messages still tell the story.

### A flagged message stays visible, and is marked

- **Recommendation:** when the model says that a message tries to give instructions, the message is still shown in `recent_messages`, with `flagged: true`. The model names each such message by its id, and only those are marked.
- **Why:** the receptionist should see what the client wrote. The flag lets the screen warn that part of it is addressed to a system.

### D9 The clock can be pinned

- **Recommendation:** every rule that depends on the date reads one application clock. A setting pins that clock to a date. The example data sets it to 12 March 2026.
- **Where the setting lives:** in the `today` column of the clinic row, which the loader fills from `clinic.json`. So the data that needs the pinned date carries it, and no environment variable has to match the data. With no date in that row, the real clock is used.
- **The time of day stays real.** Only the date is pinned. Two calls registered one after the other still have two different times, so the waiting list keeps its order.
- **Why:** "tomorrow", "next appointment" and "the last 30 days" must give the same card today, next month and in a test.
- **Alternatives considered:** the real clock, with which every seeded appointment is in the past; shifting the dates of the data when it is loaded, which breaks the comparison with the source files.
- **Trade-off accepted:** one more setting, documented in the README. Across a real midnight the pinned clock starts the same day again, so a call registered after midnight sorts before one from the evening. It matters only for the example data.

### D13 Thirty days count as recent

- **Recommendation:** a message is recent when it was sent in the last 30 days. The card's alerts and its quoted messages use this.
- **Changed on 5 December 2026.** The model no longer stops when the client has no recent message. It reads the timeline, which goes back 90 days, and stops only when the timeline is empty. See D44 in [ai.md](ai.md).
- **Why:** the example data has a clear gap: the messages that explain a call are all from the last week, and the older ones are routine. Thirty days covers the first group with a wide margin.
- **Trade-off accepted:** the card quotes no message older than 30 days.

### D15 The call does not record which client it was

- **Recommendation:** on a shared number, `PATCH` records the status and the note only.
- **Why:** nothing in the brief needs it, and the note says in words who called.
- **Next step:** a client field on the call, listed in the [roadmap](roadmap.md).

## The eight seeded cards

What each card shows with the workflow switched off. These are the expected values of the tests.

| Call | Line 1 | Line 3 | Alerts | Owes | Notes |
| --- | --- | --- | --- | --- | --- |
| call-1 | Dana Whitfield. Biscuit, dog | 13 Mar, 10:00, dental cleaning | Message waiting | 0 | None |
| call-2 | Priya Oyelaran, Pepper, dog. Marcus Oyelaran, Juno, cat. Ask which pet | 13 Mar, 16:30, skin allergy follow-up | None | 0 | None |
| call-3 | Number not on file | None | None | | None |
| call-4 | Elliot Brandt. Mochi, cat | None | Message waiting | 140.00 | Prefers calls after 3pm |
| call-5 | Sam Keller. Rex, dog | None | Message waiting | 85.00 | None |
| call-6 | Leona Varga. Tomato, cat | 20 Mar, 09:00, post-surgery recheck | Message waiting. Recent procedure | 0 | Offer the side entrance |
| call-7 | Tomás Rivera. Luna, dog | None | Appointment cancelled | 0 | None |
| call-8 | Grace Lindqvist. Milo, dog, died 18 Nov 2025 | None | None | 0 | Milo passed away; sympathy card sent |

Only call-6 has the priority `high`: Tomato had a dental extraction, a surgery, on 6 March, six days before the date of the data.
