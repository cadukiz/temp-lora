# Request flow

The card of a call is built once, while the call is being registered, and every later read of that call is a database read.

## The flow

1. **A call arrives.** `POST /calls` receives the call id, the phone number and the role of the person answering. A call id that is already registered stops here: the stored call and card are returned.
2. **Code builds the facts.** Names, pets, appointments, balance, notes and earlier calls come from the database, looked up by the phone number.
3. **The model workflow adds one small block.** It reads the timeline of the phone number and names the open matter the client is most likely calling about. Code guards the input and checks the output. One small language model names the intent and writes the line, under a time limit. The answer comes from the cache when the same input was seen before. The steps are in [ai.md](ai.md).
4. **The call and its card are saved together.** The call is saved as ringing and the full card is stored as a frozen snapshot, in one transaction. So a call always has a card, and a call is never in the waiting list without one. `GET /calls` and `GET /calls/{id}` then read the stored card and never wait for the model. `GET /callers/{phone}` builds the card as it would be now: it uses the prepared result, and with none prepared it runs the workflow on the spot, under the same time limit.

## Decisions

### D2 The model runs while the call is registered

- **Decision:** the model step runs inside `POST /calls`, under a time limit of 2,000 ms.
- **Changed on 5 December 2026.** The limit was first "below one second", and 900 ms after the first measurement. The author raised it to 2,000 ms with the timeline. A call waits for the model only when nothing is prepared for its number, and the screen keeps the call ringing while it waits. The numbers are in [ai.md](ai.md).
- **Why:** the saved card is then exactly what was on screen, there is one code path, and there is no pending state for the screen to poll.
- **Alternatives considered:**
  - Running the model in the background and adding its line to the card later. The facts would appear at once, at the cost of a pending state, a second request from the screen, and timestamps to say what the receptionist saw.
  - Calling the model on every read of the card. Every view would pay the model's delay, and the wording could change between two refreshes.
- **Trade-off accepted:** the first card for a context never seen before waits up to the limit, and a late answer misses that card.

### The cache

- **Decision:** the model's answer is stored in `llm_calls` under a hash of exactly what the model would be sent, including the workflow version and the model name.
- **Why:** the same caller with the same history costs no second model call. A new message, a note left on a call, a new day or a new workflow version changes the hash, so the model is asked again.
- **Late answers:** an answer that arrives after the time limit is still saved, so the next card for that context has it.
- **Prepared ahead:** the workflow also runs when the data is loaded and after every change to a call, so most calls find their answer already stored. See D32 in [ai.md](ai.md).

### When the model is slow or down

- **Decision:** the card is saved without the model's block, and the response says why: late, invalid, provider error or switched off. The same status is stored with the card in `call_cards.model_status`, so a past card still says it. The model never causes a 5xx.
- **Why:** every fact on the card comes from the database, so the card is complete without the model.

### Connections

- **Decision:** no database connection is held while waiting for the model. The connection is released before the model call and taken again after.
- **Why:** a slow model must not be able to exhaust the connection pool.

### Timings

- **Decision:** each response reports the time spent in total, in the database and in the model, and whether the cache was hit.
- **Why:** it makes the time budget visible and measurable, and it tells when a query needs attention.

## Next step, not built

Show the facts at once and add the model's line when it arrives. Done properly, the facts stay frozen and the model's line is stored separately with its own time, so the record of what was shown stays exact.
