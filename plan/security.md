# Security

One page for everything about security: what can go wrong, what the build does about it, and what a production version still needs. The checks on the model's part of the card are listed one by one in [ai.md](ai.md), under "The guardrails, as one checklist". This page says why they exist and covers the rest.

The page was first written from a reading of `main` on 5 December 2026. Each row was then checked against the code of workflow `w2`, and corrected where the code said something else.

## Why the model is guarded

- **The model reads text written by people outside the clinic.** A model treats text as something to act on. It cannot reliably tell an instruction from data.
- **The example data holds an attack on purpose.** One message tells an assistant to give a $500 credit and waive the fees. The right card for that call says "Rex is limping again" and nothing more.
- **A person acts on the output.** The receptionist reads the line while the phone rings. A line that promises money, or passes on a number to call, becomes a real action.
- **The rule that follows:** the model has no authority. It takes no action and changes no record. It writes one line, code decides what it may read, and code checks what it wrote. Every fact on the card comes from the database.

## What can go wrong, and what answers it

| # | Risk | What the build does | Where |
| --- | --- | --- | --- |
| 1 | A text tells the model what to do | Every text from outside is sent in one marked block and can never close it: a client's message, a clinic message, a note left on a call, the reason of a visit. The prompt says that all of it is data, whoever wrote it. The facts, which the prompt calls trusted, hold ids, dates and words written by code, and repeat no text of the records. The intent comes from a fixed list. The answer has a fixed shape. The line is checked by code. A client message that gives instructions is marked on the card | Guardrails 6, 7 and 13 to 22 |
| 2 | A model writes about money | Never. A money question gets a fixed line written by code, and a line with an amount or a money word is refused. Invoices and balances are not sent, and neither is an automatic clinic message about an invoice or a payment. Money on the card comes from the invoices | D39, guardrails 2, 5, 16, 19 and 23 |
| 3 | Vet-only notes reach the front desk or a model | They are filtered out in the database query. A stored card can only have the audience `front_desk`, by a constraint | D5, guardrails 1 and 25 |
| 4 | Personal data leaves for the model provider | Only what the line needs is selected. The client's name, phone numbers, money and front-desk staff notes are never sent. The pets' names, the messages of both sides and the notes left on calls are sent as they are. A clinic reply can hold a staff name, and a note can hold whatever staff typed. Every request asks OpenRouter for an endpoint that keeps no data. Hiding names and health content is designed and not built | Guardrails 2 to 5, D40, D44, [anonymization.md](anonymization.md) |
| 5 | The API key leaks | It lives only in `.env`, which git and the image both ignore. A secret scan runs before each commit, and the final checks scan the whole history before the bundle is made. Errors from the model client name a status or a kind of error, and never repeat the request. The assistant's guard refuses to read `.env` | [standards.md](standards.md), `app/workflow/client.py`, `.claude/hooks/guard.py` |
| 6 | Personal data reaches a log | A model failure, a failed preparation and a late answer that cannot be saved are logged by their kind only. A database failure raises an error that names its kind only. A validation error names the field and never repeats the value. A 500 says nothing internal. The record of a model step holds a hash of the input, not the input. It does hold the model's answer, which can name a pet. **One gap is left:** see "Still open in V1" below | `app/errors.py`, `app/context.py`, `app/workflow/runner.py`, `app/services/preparation.py` |
| 7 | Bad input reaches the database | Every request body refuses unknown fields. A phone number must be E.164, a call id has a fixed pattern, a note has a maximum length. The database repeats the phone format, the length of the note, the statuses and the roles as constraints. The pattern of a call id is checked in the request only. Every query is built by the ORM with bound values | `app/schemas/`, `app/models.py` |
| 8 | A stored card is changed after the call | A trigger refuses any update of a stored card | D3 |
| 9 | The model is slow or down | The call to the model has a time limit: 2,000 ms during a call, and 20 seconds for a preparation, where nobody waits. A failure gives a card without its line and a status that says why, never an error to the screen | D2, D29, guardrails 11 to 13 |
| 10 | The model is used to run up a bill | The input is capped at 40 events, each text at 500 characters. The answer is capped at 300 tokens. A stored result is used again, so the same input is not paid for twice. There is no retry loop. Three small exceptions: a refused, failed or late answer is asked again at the next call. A call that arrives while a preparation is still running asks once more. The input holds the day, so a new day asks again. There is no rate limit: see the last table | Guardrails 4 and 10 |
| 11 | The container is taken over | It runs as a non-root user, from a slim image, with locked dependencies | `Dockerfile` |

## Three gaps found in review, and their fixes

All three are built, each with a test. T36 in [tests.md](tests.md) lists them.

| # | Gap | Fix | Proof |
| --- | --- | --- | --- |
| 1 | A database error message holds the values of the failed statement. Two places could log the whole error: the late answer that cannot be saved, and the server's own log of an unexpected error. A phone number, a note or the model's line could reach a log | The engine is created with `hide_parameters=True`. A transaction also raises an error of its own, `DatabaseFailed`, which names the kind of the failure and drops the driver's error. The late answer that cannot be saved is logged by its kind only | `tests/test_db.py`: the text of a failed statement's error holds none of its values, and neither does the whole traceback of a failed transaction. `tests/test_workflow.py`: the log line of the late answer holds the kind only |
| 2 | With the timeline, the model also reads the clinic's messages and the notes left on calls. A note arrives through `PATCH /calls/{id}`, which has no sign-in | The prompt treats every text in the timeline as data, whoever wrote it. All of it goes in the marked block, and no text can close the block | `tests/test_input_guard.py`, `tests/test_prompt.py` and `tests/test_workflow.py`: a note with a planted instruction is sent inside the block, as data. A line that obeys it is refused, and a line that ignores it is shown |
| 3 | A planted message could try to make the receptionist pass on a contact, such as "ask them to call this number" | The output guard also refuses a line that holds a link, an email address or a phone number | `tests/test_output_guard.py`: each one is refused, and a date such as "13 March", a time and a weight are still accepted |

- **What the build found on gap 1.** `hide_parameters=True` alone was not enough. It hides the values in SQLAlchemy's own message. PostgreSQL's message has a line of its own, "Failing row contains", which repeats the whole row, and the driver's error carries it into any traceback that is logged. So the driver's error is dropped where a transaction fails, and what is raised names the kind only.
- **What a test cannot show on gap 2.** A test uses a fake model, so it proves what code does: the note is sent as data, and a line that obeys is stopped. Whether the real model ignores a planted note is a question for the evals. A written case for it is in the set that waits for the author's approval.
- **What gap 3 costs.** The check for a phone number is seven digits or more, whatever is between them. A date written as `2026-03-14` is refused too. The prompt asks for dates such as "14 March".

Guardrail 5 in [ai.md](ai.md) changed with the timeline: the clinic's messages are now sent. Front-desk staff notes are still not sent.

## Found by a second review, and fixed

On 5 December 2026 a reviewer with no part in the build read the whole change. It found no crash and no stale result. These are the security findings that were fixed, each with a test first.

| # | Finding | Fix | Proof |
| --- | --- | --- | --- |
| 1 | The facts block repeated text of the records. The fact about a procedure held the visit's reason and the pet's name, and the prompt calls the facts trusted. So a planted reason was shown once as data and once as trusted text. V1 has no way to write a reason or a pet's name, so nothing could use it. The page still said something that was not true | A fact holds ids, dates and words written by code. The model finds the pet and the reason in the event the fact names | `tests/test_input_guard.py`: a reason, a pet's name, a message and a note are each in the timeline block and in no fact |
| 2 | A reason and a pet's name were sent whole, however long. Only messages and notes were cut | Both are cut at 500 characters, like every other text | `tests/test_input_guard.py`: a reason and a name of 2,000 characters are sent as 500 |
| 3 | The check for money in a line let lines about money through: "asks for reimbursement", "500 off the bill", "an unpaid balance of 120", "for free" | The list of money words is wider. "Bill" and "cash" count in lower case only, because a pet can be called Bill or Cash | `tests/test_output_guard.py`: fourteen more lines are refused, and five lines that only look like money pass |

- **What the money check still is.** A list of words, so a heuristic. A bare number is not an amount to it: "promised 500 off" passes when no listed word is near. The first two layers do not depend on it: invoices and balances are never sent, and a money question gets a fixed line. The check also refuses a few lines that are not about money, such as a weight written as "4.25 kg".
- **The same list decides which automatic clinic messages are left out.** An automatic message about money that uses none of the words is sent. In the data every such message says "invoice". And a clinic message counts as automatic only by its opening words: "Reminder:", "Your invoice" or "How was your recent visit". A message about money with another opening is sent, as one written by a person.

## Still open in V1

Found while the rows above were checked. It is not fixed, and it is the author's choice.

| Gap | Why it matters | The fix |
| --- | --- | --- |
| The server's access log prints the path of every request, and the path of `GET /callers/{phone}` holds the phone number | A phone number is personal data, and this page says none reaches a log | Start the server without the access log, or with a log format that leaves the path out. One line in the `Dockerfile` |
| The checks for a phone number, a link and a day word are patterns | A number written as "555/010/0199" passes, and so does "dot com". The prompt also forbids weekday names, and the guard does not check them | Widen the patterns. More correct lines are then refused |
| When a line is refused, the marks on messages are dropped with it | A message that gave instructions is then shown without its mark, in the case where the model partly followed it. The line itself is not shown | Keep the marks of an answer that was read |
| A call id is chosen by the sender, and is used as the id of its event | A call registered with the id of a message gives two events with one id. A mark can still only land on a client message | Put the type before the id of an event |

The last three were found by the second review. The full list of what it found and what was left is in [decisions.md](decisions.md), under "Still open".

## Not built, and needed before real use

The brief says to assume every request comes from the front desk screen. These are outside V1 and are not hidden.

| Need | Why |
| --- | --- |
| Sign-in, with the role taken from the session | Today the role is a field of the request. It can never widen a card, and it should not be trusted for anything more |
| A rate limit | A note that changes makes one model call. Without a limit, a loop of changes spends the key |
| TLS, at the proxy in front of the API | Cards hold names and health details |
| The key in a secrets manager, rotated, one for each environment | A file on a server is not a place for a key |
| A record of who read which card | Health details are being read |
| A retention rule for stored cards and for the record of model steps | Both hold names or text about a pet's health, and V1 keeps them for ever |
| A database user for the API with no right to change the schema | The API and the migrations use the same user today |
| A dependency audit and an image scan in CI | Left out on purpose for the exercise. See "Simple tooling" in [standards.md](standards.md) |
| A written agreement with the model provider | Zero retention is a flag on the request today, not a contract |
| The design in [anonymization.md](anonymization.md) | The answer to Legal's rule: nothing that can be tied to a person or an animal leaves |
