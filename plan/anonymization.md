# Anonymization and the card template

**Documented, not built.** This file is the answer to Legal's scenario in the brief: what would change in the implementation if owner names and pet medical history could not be sent to third parties. Until 5 December 2026 the plan built it in V1. It is now a design only, because the brief says that the change is to be answered, not built. V1 sends the timeline of the number to the model as it is. See D40 in [scope.md](scope.md), and what V1 sends in [ai.md](ai.md).

**Changed on 5 December 2026: the timeline.** The model now reads the clinic's own messages and the notes left on calls, so this design has more text to clean. Both go through the same steps as a client's message. A clinic reply can hold a staff name, such as "Dr. Amadi". Staff are not records in the database, so the lookup of step 2 cannot find that name. It falls to the second layer (D35).

The rest of this file describes the design as it would be built.

Two ideas work together here.

1. **Nothing that names a person or a pet goes to a model.** Names are replaced by variables before anything is sent.
2. **The card is prepared ahead as a template.** Its variables are filled with data from the database at the moment of the call.

A note on the word. What is described here hides names and can be reversed inside our own system, because the database keeps the link between a variable and a name. The exact term for that is pseudonymization. To a model provider the data carries no name; to us it is still personal data and is protected as such.

## The strategy, step by step

Everything below runs in our own code, before any request leaves. It cannot be given to the same outside models, because that would send them the data it is meant to hide.

| # | Step | What it does | Example |
| --- | --- | --- | --- |
| 1 | Select | Only the records the models need are taken: the timeline of the number, which holds the messages of both sides, the visits of the caller's pets and the notes left on earlier calls | Invoices and vet-only notes are never selected |
| 2 | Replace known names | The database knows the names of the caller and of the caller's pets. Each one is replaced by a variable built from the record's id, in every field and inside free text | "Biscuit's cleaning" becomes "{pet:p1}'s cleaning" |
| 3 | Remove patterns | Phone numbers, email addresses and long digit sequences are replaced by a neutral mark | "call me on 555 0101" becomes "call me on {phone}" |
| 4 | Cap the length | Each message is cut at a fixed length | |
| 5 | Mark as untrusted | Message text is delivered in a marked block, apart from the instructions | |

- **How names are matched:** whole words, whatever the letter case, the longest name first, including the possessive form. Full name, first name and last name of the client are all matched.
- **Why record ids:** every record already has one, and the models already cite record ids as evidence. One mapping serves both.

## What is sent, and what is not

| Data | Kind | Sent to a model | How |
| --- | --- | --- | --- |
| Client name | Personal | No | Replaced by `{client:c6}` |
| Phone number | Personal | No | Not selected; removed from free text |
| Pet name | Identifies a household | No | Replaced by `{pet:p6}` |
| Pet species and status | Not personal | Yes | As it is |
| Appointment date, time and status | Not personal on its own | Yes | As it is |
| Appointment reason | Pet medical history | Yes | Attached to a variable, never to a name. See "Open point" |
| Client's message text | Free text | Yes | After steps 2 to 5 |
| Clinic's message text | Free text, may name staff | Yes, since the timeline | After steps 2 to 5. A staff name is found by the second layer only (D35) |
| A note left on an earlier call | Free text written by staff | Yes | After steps 2 to 5 |
| Invoices and balance | Financial | No | Not selected |
| Front-desk staff notes | Internal | No | Not selected; shown on the card by code |
| Vet-only staff notes | Restricted | No | Filtered out in the database query |

### What a request looks like

For the call from Leona, the models receive this:

```json
{
  "pets": [
    { "id": "p6", "name": "{pet:p6}", "species": "cat", "status": "active" }
  ],
  "appointments": [
    { "id": "a7", "pet": "{pet:p6}", "date": "2026-03-06", "reason": "Dental extraction (surgery)", "status": "completed" },
    { "id": "a8", "pet": "{pet:p6}", "date": "2026-03-20", "reason": "Post-surgery recheck", "status": "scheduled" }
  ],
  "messages": [
    { "id": "m141", "sent_at": "2026-03-09T21:40:00-05:00", "text": "{pet:p6} has barely eaten since the surgery and she's hiding under the bed. Should I be worried?" }
  ]
}
```

No name, no phone number and no amount of money is in it.

## The card as a template

The card has two kinds of content, and neither is fixed text about a person.

| Part | Where it comes from | When |
| --- | --- | --- |
| Facts: who, pets, appointments, balance, notes, alerts | Read from the database | At the moment of the call |
| The line "why they are probably calling" | Written ahead by the model workflow, with variables in place of names and dates | Prepared before the call, filled at the moment of the call |

So the whole card is a template that the database fills when the phone rings. The only text that is stored ahead is the model's line, and it holds variables, not personal data.

### The variables

| Variable | Filled with | Example |
| --- | --- | --- |
| `{client:c6}` | The client's name | Leona Varga |
| `{pet:p6}` | The pet's name | Tomato |
| `{date:a7}` | The date of that appointment, written by code | 6 March |

### From prepared to shown

What is stored after the workflow has run, before any call:

```json
{
  "intent": "health_concern",
  "text": "{pet:p6} has barely eaten since her surgery on {date:a7}.",
  "evidence": ["m141", "a7"]
}
```

What the receptionist reads when Leona calls:

> Tomato has barely eaten since her surgery on 6 March.

The filled card is then stored with the call, as the record of what was shown.

## Checks on the way back

The output guard runs before a prepared line is stored, and again when it is filled.

- Every variable in the line must exist and must belong to this caller. An unknown variable refuses the line.
- The line holds no amount of money.
- The line holds no word such as "today" or "tomorrow". A line prepared on one day is read on another, so a date is always a variable that code writes.
- A neutral mark such as `{phone}` in the line refuses it.

## Where real names exist

| Place | Real names |
| --- | --- |
| The database | Yes |
| A request to a model | No |
| The stored result and the model log | No |
| The application logs | No |
| The card stored with a call | Yes. It is the record of what the receptionist saw, and it stays in our database |

## Decisions

### D33 Names are replaced by variables

- **Decision:** no client name and no pet name is sent to a model. The five steps above run on every request.
- **Why:** personal data stays inside, the model log holds no name, and a variable can only become a value from the database, so a model cannot put an invented name on a card.
- **Alternatives considered:**
  - Leaving out only the client's name. Pet names, and every name written inside a message, would still be sent.
  - Neutral numbers that change with each request, such as "pet 1". They hide the record id too, and need a second mapping.
  - A language model that removes the names. It would have to receive the names first.
- **Trade-off accepted:** it hides names, and it is not full anonymity. See the limits below.

### D34 The card is a template filled at the moment of the call

- **Decision:** the model's line is prepared ahead and stored with variables. Facts are never prepared. When a call arrives, code reads the facts, fills the variables and builds the card.
- **Why:**
  - A prepared line stays correct when a name changes, because the name is read at the last moment.
  - Dates are written by code, so a prepared line never says "tomorrow" on the wrong day.
  - The slow part, the models, happens before the call. The fast part, the database, happens during it.
- **Alternatives considered:** preparing the whole card, facts included, which would show stale facts; preparing nothing, which makes every first call wait for the models.
- **Trade-off accepted:** the workflow and the card builder must agree on the variables. A test covers each one.

## Limits

- **A name the database does not hold is not replaced.** A nickname, a misspelling or another person's name stays in the text.
- **A message can describe someone without naming them.**
- **Record ids leave the system.** They mean nothing outside it, and they are the same on every request.
- **Health content still leaves,** attached to a variable instead of a name.

The answer to the first two is a detector that runs inside our own system. See D35.

## Finding what the database does not know

The database lookup is exact, and it only knows the caller and the caller's pets. A second layer is needed for everything else a client may write: another person's name, an address, a card number.

| Option | What it is | Runs inside our system | Verdict |
| --- | --- | --- | --- |
| Patterns in code | A few regular expressions for phone numbers, email addresses and long numbers | Yes | The first layer for patterns. Small and predictable, and it finds no names |
| Presidio, with its default language model | An open-source toolkit (MIT) with many ready-made detectors: patterns with checksums for structured data, and a language model for person names and places | Yes | Chosen as the second layer. See D35 |
| Presidio with GLiNER | The same toolkit with a stronger, heavier model for names, plugged in as an extra | Yes | Later, if names are missed in practice |
| A hosted detection service | A cloud API that finds personal data | No | Rejected. It sends the data to a third party in order to hide it from a third party |
| A language model that removes the data | A prompt that asks a model to redact | Only if the model is hosted by us | Rejected. Slower, and harder to verify |

### D35 Presidio is the second layer, after the database lookup

- **Decision:** Presidio is the tool chosen to find personal data that the database lookup cannot know. Like the rest of this file, it is documented and not built. It is part of the answer to the scope change.
- **Why Presidio:** it runs inside our own system, it is open source and widely used, it accepts our own detectors, and its model can be changed without changing our code.
- **Why it does not replace the database lookup:** pet names such as Tomato, Biscuit and Pepper are ordinary words, and a general model for names is likely to miss them. The lookup finds them every time, and it knows which variable each one becomes. So the lookup runs first, and Presidio runs on what is left.
- **How it would be set up:**
  - Only the kinds of data that identify someone are replaced: person names, phone numbers, email addresses, card and bank numbers, places. Dates are left alone, because "Friday" is needed to understand a message.
  - Each finding becomes a neutral mark, such as `{person}`, which is never filled back in.
  - The versions of the toolkit and of its model are pinned.
- **Why it is not built:**
  - The brief says the scope change from Legal does not need to be implemented, only answered.
  - In the example data it would change nothing: every name in a client message is the name of one of the caller's pets.
  - It adds a large language model to the image, and its default setup reads English only.
- **Trade-off accepted:** until it is added, a name the database does not hold can still leave inside a message.

## The reading of Legal's rule

The brief's scenario: "Legal says we can't send owner names or any pet medical history to third parties."

- **Owner names:** answered by D33. They are never sent.
- **Pet medical history:** the answer reads the rule this way: pet medical history may leave when it cannot be tied to a person or an animal. A reason for a visit, with every name removed, identifies nobody.
- **The strict reading:** no health content leaves at all. It is kept as one setting. The setting stops sending appointment reasons and message text. The models then have nothing to read, the card is built from the database alone, and its second line stays empty. The design supports it because the card is complete without the models.
- **Trade-off accepted:** the reading has to be confirmed with Legal before anything is built.

## Tests this design would need

They are not in the V1 list, because the design is not built.

| Test |
| --- |
| No client name and no pet name appears in any model input or in the model log, including inside message text |
| A stored line is filled with the current names and dates, and a line with an unknown variable is refused |
| Phone numbers, email addresses and long digit sequences are removed from free text |

One check of this design is in V1: a line with a word such as "today" or "tomorrow" is refused, because a line is prepared on one day and read on another. See T28 in [tests.md](tests.md).
