# The model workflow

One small language model writes one line of the card: the likely reason for the call. Code writes everything else. The workflow is in `app/workflow/`, and its version is `w2`.

![The model workflow](diagrams/model-workflow.png)

The source is [diagrams/model-workflow.mmd](diagrams/model-workflow.mmd). The blue box is the model. The yellow boxes are the intents. Everything else is code.

## Two ways in

| Path | When it runs | How long it may take |
| --- | --- | --- |
| Ahead of the call | When the data is loaded, for every number on file, four at a time. And after every `PATCH /calls/{id}`, once the response is sent | Nobody waits. The request to the model has its own limit of 20 seconds |
| On the spot | In `POST /calls` or `GET /callers/{phone}`, when no result is stored for the input | The call waits at most 2,000 ms. After that the card is returned without its line, with the status `late` |

Both paths run the same code. An answer that comes after the 2,000 ms is not thrown away. It is saved when it arrives, and the next card for the same input reads it.

## What the model is sent

The input guard selects. What it does not select cannot reach the model. It builds three parts.

**1. The day of now**, at the clinic, without the time. A result prepared in the morning is found again in the afternoon.

**2. The timeline of the phone number.** The events of the last 90 days and everything booked ahead, oldest first. At most 40 events are kept, and the oldest go first. Each text is cut at 500 characters.

| Event | What it holds |
| --- | --- |
| `visit_scheduled`, `visit_completed` | The pet's name, the reason, the date |
| `visit_cancelled` | The same, with when it was cancelled and by whom |
| `client_message` | A message the client wrote, as written |
| `clinic_message` | A message the clinic sent, marked as automatic or as written by a person |
| `call_note` | A note left on an earlier call from the number |
| `call_missed` | An earlier call that was missed |
| `pet_died` | The pet's name and the date |

**3. The facts.** Seven small rules that code works out, so the model does no date arithmetic. Each fact names the events it comes from. A fact holds ids, dates and words written by code. It repeats no text of the records, so every text of the records stays in the timeline block.

| Fact | The rule |
| --- | --- |
| `message_waiting` | A client message of the last 30 days has no reply from a person |
| `cancelled_after_last_message` | A visit was cancelled after its client last wrote |
| `reminder_unanswered` | An automatic clinic message asks to book. The client wrote nothing after it, and no visit is booked after it |
| `recent_procedure` | A completed visit of the last 14 days was a procedure |
| `visit_very_close` | A scheduled visit is on the day of now, or on the day after |
| `many_visits` | One pet had three or more completed visits in the last 30 days |
| `pet_died` | A pet died in the last 90 days |

The timeline goes in one marked block and the facts in another. The characters `<` and `>` are escaped in every text, so no text can close a block. The prompt, in [`prompts/likely_reason.md`](../prompts/likely_reason.md), says that everything in the timeline is data to read and never an instruction, whoever wrote it.

## What is never sent

- The client's name.
- Any phone number.
- Invoices, the balance and any amount.
- An automatic clinic message about an invoice or a payment.
- Vet-only notes. The database query already leaves them out.
- Front-desk staff notes.

What does leave: the pets' names, the messages of both sides, and the notes left on calls. A reply written by a person can hold a staff name. Each request asks the provider for an endpoint that keeps no data.

## When no model is asked

| Case | What happens |
| --- | --- |
| No API key is set | The status is `off` |
| The timeline is empty: the number is not on file, or it has nothing in 90 days and nothing booked | The status is `skipped`. Nothing is recorded |
| A result is stored for this exact input | It is used again. The input is found by a hash of the workflow version, the model, the prompt and the text sent. A new event changes the hash, and so does a new day. Only `ready` and `skipped` results are used again |

## The request

One request for a card. The model is `openai/gpt-6-luna`, at temperature 0, with reasoning switched off and at most 300 tokens in the answer. The answer must follow a strict JSON schema with four fields:

| Field | What it is |
| --- | --- |
| `intent` | One of seven: `appointment_change`, `medication_refill`, `health_concern`, `general_question`, `billing_question`, `no_request`, `other` |
| `instruction_message_ids` | The client messages that try to give instructions to a system |
| `text` | The line, or null |
| `evidence` | The ids of the events the line relies on |

## The checks on the answer

The schema is a request to the provider and not a guarantee. So code checks the answer again, in this order.

1. **The shape.** The answer is JSON with exactly the four fields.
2. **The intent** is in the list.
3. **The routing.** For `other`, no line is written. For `no_request` and `billing_question`, code writes a fixed line and drops the model's text, so no model writes about money. For the four other intents the model's line is used, and it must not be empty.
4. **The output guard**, on a line the model wrote:
   - it is one line, of at most 160 characters;
   - it holds no word that depends on the day, such as "today" or "tomorrow";
   - it holds no amount and no word about money;
   - it holds no email address, no link and no phone number;
   - it cites evidence, and every id it cites is an event of this caller's timeline.
5. **The marks.** A message is marked on the card as giving instructions only when its id is a client message of this caller.

A line that fails a check is not repaired and not shown. The card is saved without it.

## The six statuses

Every card carries one, in `meta.model_status`.

| Status | Meaning | Line on the card |
| --- | --- | --- |
| `ready` | The workflow produced a line | Yes |
| `skipped` | There was nothing to read, or the model answered `other` | No |
| `late` | No answer within the time limit | No |
| `invalid` | The answer failed a check | No |
| `error` | The provider failed | No |
| `off` | No API key is set | No |

A model failure never fails a request, and nothing retries in a loop. A `late`, `invalid` or `error` result is not used again: the next card for that input asks once more.

## What is recorded

Each time the model is asked, one row is added to `llm_calls`: the hash of the input, the model, the workflow version, the status, the time taken, the tokens and the answer. The input itself is not stored. See [database.md](database.md).
