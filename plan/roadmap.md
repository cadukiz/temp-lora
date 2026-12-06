# Roadmap

The work is split into three versions.

| Version | What it is | Built |
| --- | --- | --- |
| V1 | Everything the brief asks for | Yes |
| V1.1 | Small additions that do not change the design. Each one is started only when V1 is complete and its checks pass | Only if time allows |
| V2 | Larger improvements that were identified while planning V1 and deliberately left for later | No |

## V1, delivered

- The five endpoints in [api.md](api.md).
- A card built from the database, with one line from the model workflow on why the caller is probably calling.
- The model workflow prepared ahead of the call, when the data is loaded and after every change to a call.
- The card stored for every call, exactly as it was shown, with its layout version.
- A note left on a call that shows on the next card for the same number.
- A waiting list in arrival order, with a flag on a call whose pet had a recent procedure.
- Tests, the README and `output.json`.

## V1.1, added once V1 is complete

It fits the design as it is, and it is not needed to meet the brief.

### A demo page

- **Goal:** show the behaviour to people who do not read JSON.
- **How it would be done:** one static page that uses only the five endpoints and shows the timings the API reports. See D20 in [scope.md](scope.md).
- **Why it comes after V1:** the brief asks for no UI.

## Designed, not built: hiding names from the models

- **Goal:** send no client name and no pet name to a model, and find personal data that the database does not know, such as a nickname or a card number.
- **Where V1 stands:** the input guard selects only what the model needs, and sends the timeline of the number as it is, with the pets' names and the messages of both sides.
- **The design:** names become variables, the model's line becomes a template that code fills from the database, and Presidio runs inside our own system as a second layer. It is described in [anonymization.md](anonymization.md) (D33, D34, D35).
- **Why it is not built:** the brief asks for an answer to Legal's scenario, not an implementation. See D40 in [scope.md](scope.md).

## V2, planned

### 1. Call priority

- **Goal:** order the waiting list by priority, so the receptionist always picks the most urgent call first.
- **Where V1 stands:** plain arrival order. One rule is applied as a flag and does not move the call: a procedure in a completed visit of the last 14 days. See D41 in [api.md](api.md).
- **Rules named so far:**

  | Rule | Meaning | Data it needs |
  | --- | --- | --- |
  | Recent medical procedure | The pet had a procedure, such as a surgery, in the last 14 days. The clinic books a recheck 14 days after a surgery, so the data itself suggests that window. | A reliable procedure flag on each appointment (see below) |
  | The caller keeps calling | Several calls from the same number in a short time, for example three in a row | Available today: every call is stored by number |
  | Emergency window | A caller who called as an emergency keeps priority for one hour | New: an emergency mark on a call, set by the receptionist |
  | The pet's age | An old animal moves its caller up | New: the files hold no age or birth date |
  | The pet is unwell | A serious condition or a worrying message | New: medical data, or the model's reading of recent messages |

- **Recognising a procedure reliably:** an appointment's reason is free text. Matching the word "surgery" misses a procedure written with another word, and it counts a visit that only mentions a surgery, such as a preparation visit. The plan is to classify each reason once, by meaning, when the appointment is created, and to store the result as a flag. The waiting list then reads plain data, so it stays fast and predictable, and the model is never asked during a call.
- **How it would be done:**
  1. Define the priority levels, each with a fixed meaning.
  2. Keep the rules in configuration, so the clinic can change a rule without a release.
  3. Write a set of scenarios, starting from the eight seeded calls and adding variants, and state the expected priority of each.
  4. Evaluate the rules against those scenarios, and adjust them until the results match.
  5. Only then switch the list to priority order, keeping arrival order inside each level.
- **Why it waited:** a priority order is only as good as its rules. One rule was tried on paper for V1 and showed how easily a simple match goes wrong, so V1 keeps arrival order, shows that one rule as a flag, and the rules get proper testing in V2.

### 2. A card that fills in progressively

- **Goal:** show the facts at once and add the model's line when it arrives.
- **How it would be done:** the facts stay frozen, and the model's line is stored separately with its own time, so the record of what was shown stays exact. 
- **Why it waited:** it needs a pending state and a second read from the screen. V1 waits for the model under a time limit of two seconds, and only when nothing is prepared.

### 3. Events from the clinic's records

- **Goal:** refresh the prepared result on every change in the clinic's records: a new message, a cancelled appointment, a pet's death.
- **Where V1 stands:** the result is prepared when the data is loaded and after every change to a call. Those are the only changes that pass through this API.
- **How it would be done:** each change in the clinic's system is published as an event. A worker picks it up and runs the workflow for that client. Preparations are tracked in the database, so several servers share them, and a call that arrives during one shows the status `processing`.
- **Not every event deserves a run:** several changes for one client in a short time are grouped into one run. A cheap check, in code or with a small model, decides whether the client is likely to call about the change. A change that fails the check is only marked, and the workflow runs when the call arrives.
- **A job at the start of each day:** the input of the model holds the day, so a prepared result is good for one day. The job would prepare the line of every number again. V1 has no scheduler, and the pinned date hides this.
- **Why it waited:** in V1 the clinic's records are loaded once from two files, and no endpoint changes them. There is no such event to react to.

### 4. Richer clinic data

| Improvement | What it enables |
| --- | --- |
| A channel on each message | Telling an SMS from an email, a chat or a voice transcription |
| A reply link and an answered status on messages | Knowing that a message was answered, without inferring it from order and time |
| Notes linked to a pet, with a category, a date and an author | Showing the right note for the right pet, and knowing how old it is |
| More pet details: breed, age, medical history | The unwell-pet rule above, and better context on the card |
| Several owners per pet and several phones per client | Households where two people on different phones call about the same pet |
| Several notes per call | A running record during a long call |
| Messages in other languages | The clinic's time zone is `America/Bogota`, so Spanish is likely in real use. The prompts and the tests are English only in V1 |

- **Why it waited:** the source files hold none of this data, so the columns would be empty.

### 5. Verified roles

- **Goal:** take the role of the person answering from a signed-in session, and add a vet view of the card that includes the vet-only notes.
- **Why it waited:** the brief says to assume every request comes from the front desk screen, and sign-in is out of scope.

### 6. Operating at scale

- **Hot and cold data:** partition the tables that grow (messages, calls, stored cards, the model log) by date, then archive old partitions to cheaper storage.
- **A measured query in plain SQL:** if the query-count test fails or the card's database time goes over its budget, that one query moves from the ORM to SQL.
- **Why it waited:** with eight clients there is nothing to measure yet. The triggers are written down so the change is a decision, not a surprise.

### 7. A worker, a queue and tracing

- **Goal:** run the preparation outside the API's process, and follow each run of the workflow on a screen.
- **Where V1 stands:** one server and one database. The preparation is one function that runs in the API's own process, and the workflow is plain Python with a few metrics.
- **How it would be done:** a worker runs the same preparation function from a queue. The workflow moves to LangGraph, with LangSmith for tracing. The production layout is in [architecture.md](architecture.md).
- **Why it waited:** the brief asks for a small backend that a reviewer starts with one line, and the flow is short and goes one way.

### 8. A second likely reason on the card

- **Goal:** show a second open matter when a caller has two, so the receptionist is ready for either.
- **Where V1 stands:** the model names one matter, the one the client is most likely calling about, with its evidence. The alerts, the next visit and the note of the last call already show what else is open, and code writes them.
- **How it would be done:** a second, optional reason in the model's answer, with its own intent and evidence. A new layout version of the card, which only adds the field. Expected answers for it in the golden cases, approved by the author, and a run with the judge.
- **Why it waited:** the author decided it on 5 December 2026. Each golden case expects one reason, so nothing would check a second one yet. In the example data the clearest case is the shared number of call-2: Juno's reminder, and Pepper's question, which the clinic already answered.
