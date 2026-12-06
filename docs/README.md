# How the caller card is made

This folder documents what was built. It is written from the code, not from the plan. The reason for each choice is in [`plan/`](../plan/overview.md). How to run the project is in the [README](../README.md).

## What the system does

The front desk of a vet clinic has one receptionist. When the phone rings, the API returns a card about the caller: who they are, why they are probably calling, and their next visit. The receptionist reads it in about two seconds.

## A card has two parts

| Part | Where it comes from |
| --- | --- |
| The facts | Read from the database at the moment of the call: the clients on the number, their pets, their visits, what they owe, the front-desk notes, their recent messages, the alerts and the priority flag. Code writes all of it |
| One line, the likely reason | Written by the model workflow. Code writes it for two fixed cases. It can be missing, and the card then says why |

![Two cards: the rows read at once, and the details that open on a click](diagrams/card.png)

Two of the eight cards of [`output.json`](../output.json). The rows at the top are read at once, and the details open on a click. No screen is built: this is a drawing of what the API returns, and its source is [diagrams/card.html](diagrams/card.html).

## The life of a card

1. **A call arrives.** `POST /calls` registers it as ringing.
2. **The records of the number are read**, in a fixed number of queries. The query leaves the vet-only notes out, so they reach nothing.
3. **The line is looked up.** The workflow has usually run ahead of the call, so the line is already stored. When nothing is stored, the model is asked now, and the call waits at most 2 seconds.
4. **Code builds the card** from the records and the line.
5. **The card is saved with the call**, in one transaction, as a frozen snapshot. The database refuses any update of it. With it are saved its layout version, the status of the model step and the workflow version.
6. **The receptionist works the call.** `PATCH /calls/{id}` marks it answered, missed or ended, and can leave a note. The stored card does not change.
7. **The note is on the next card** for the same number. After the change, the workflow runs again in the background, so the next card finds its line stored.

The three other endpoints read:

- `GET /calls` is the waiting list, in arrival order. Each row holds the top of the stored card and its priority.
- `GET /calls/{id}` returns one call with its stored card.
- `GET /callers/{phone}` builds the card of a number as it would be now. It registers no call.

A number that matches no client still gets a card. It says the caller is unknown, and shows the note of an earlier call if there is one.

A model failure never fails a request. The card is returned with its facts and without its line.

## The other pages

| Page | What it shows |
| --- | --- |
| [ai-workflow.md](ai-workflow.md) | The model's part: what it is sent, what is never sent, the checks on its answer, and the six statuses |
| [architecture.md](architecture.md) | The two containers, the four layers of the code, and where the model provider sits |
| [database.md](database.md) | The tables, their relations, and the constraints worth knowing |
| [evals.md](evals.md) | The nineteen cases, what was expected and what the model answered, and the runs |
