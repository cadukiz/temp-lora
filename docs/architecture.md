# Architecture

One server and one database, started with one line: `docker compose up --build`.

![Architecture](diagrams/architecture.png)

The source is [diagrams/architecture.mmd](diagrams/architecture.mmd).

## The two containers

| Container | What runs in it |
| --- | --- |
| `api` | One FastAPI process on uvicorn, on port 8000, as a non-root user. It serves the five endpoints and runs the model workflow |
| `db` | PostgreSQL 16, with a named volume for its data |

The `api` container waits until the database is healthy. Then it runs three commands in order:

1. `alembic upgrade head` applies the migrations.
2. `python -m scripts.seed` loads the clinic's data, prepares the line of every number on file, and registers the eight calls. It can run twice without harm.
3. `uvicorn app.main:app` starts the server.

## The four layers

Imports go one way only, from the top of the diagram to the bottom.

| Layer | What it holds |
| --- | --- |
| `app/api/` | The routers. A router reads the request and returns the response. It validates the input and answers an error as problem JSON |
| `app/services/` | The rules of a call and its status moves, the card builder, and the preparation ahead of the call |
| `app/workflow/` | The model's part, one module for each step: the timeline, the facts, the input guard, the model step, the routing and the output guard. `runner.py` calls them in order |
| `app/rules.py`, `app/queries.py`, `app/models.py` | The rules that the card and the model's input share, every database query, and the tables with their constraints. The first two import the third |

- `tests/test_layers.py` fails when the workflow imports the services or the routers.
- `app/schemas/` holds the typed shapes of the requests, the responses and the card.
- The card builder runs no query. Every query is in `app/queries.py`.

## Where the model provider sits

Outside. Only `app/workflow/client.py` talks to it, over HTTPS, through OpenRouter.

- **One request for a card**, and none when a result is stored.
- **No database connection is held while the model is asked.** A call reads its records in one transaction, asks the model with no transaction open, and saves the call and its card in a second one.
- **Without an API key** the workflow is off. Every card is still built, with its facts and the status `off`.

## The work that runs in the background

The preparation is one function, `prepare`, in `app/services/preparation.py`. It takes a phone number and reads nothing from a request.

- The seed command runs it for every number on file, before the server starts.
- After a `PATCH /calls/{id}`, the API runs it as a background task, once the response is sent.

There is no worker and no queue. A preparation that is running when the server stops is lost, and the next call from that number runs the workflow itself.
