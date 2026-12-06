# Architecture

How V1 runs, and what would change in production. V1 is decided. The production part is planned for V2 and is not built.

## V1

One server and one database, started with Docker Compose.

![Architecture of V1](../docs/diagrams/architecture.png)

The diagram shows V1 as built. Its source is [architecture.mmd](../docs/diagrams/architecture.mmd), and [docs/architecture.md](../docs/architecture.md) explains it.

| Part | What it is |
| --- | --- |
| The API | One FastAPI process. It serves the five endpoints and runs the model workflow |
| The database | PostgreSQL 16 |
| The preparation | One function, `prepare`. After the data load the seed command runs it for every number on file, before the server starts. After a change to a call the API runs it as a background task, once the response is sent |
| The models | Reached through OpenRouter, over HTTPS |

### D36 One server and one database

- **Decision:** V1 runs as one server and one database, with Docker Compose. The preparation runs in the same container: in the seed command at the start, and in the API's own process after a change to a call.
- **Why:** the brief asks for a small backend that a reviewer starts with one line. Nothing in V1 needs a second service.
- **Alternatives considered:** a worker and a queue from the start; a cache server for the stored results.
- **Trade-off accepted:** a preparation that is running when the server stops is lost. The next call then runs the workflow itself, under the time limit.

### D37 The preparation is one function

- **Decision:** the preparation is one function. It takes a phone number and reads nothing from the request.
- **Why:** in V2 a worker runs the same function, so the move is a change of deployment and not a rewrite.
- **Alternatives considered:** the logic inside the route handlers.
- **Trade-off accepted:** one more layer in a small codebase.

## Production, planned for V2 and not built

![Production, planned](diagrams/architecture-v2-planned.png)

The source is [diagrams/architecture-v2-planned.mmd](diagrams/architecture-v2-planned.mmd). None of it is built, so the drawing stays with the plan and is not in `docs/`.

| Part | Choice | Why |
| --- | --- | --- |
| The call path | Containers that are always on | No slow start, where the card has two seconds |
| The preparation | A queue and a serverless function | Nobody waits for the background work, so a slow start costs nothing there |
| The database | A managed PostgreSQL | Backups and failover are not written by hand |

- **Alternatives considered:** serverless functions for the call path; Kubernetes; virtual machines.
- **Trade-off accepted:** it is described and not proven. The start time of a serverless function was not measured here.

The layers of the code, and the direction of its imports, are in [standards.md](standards.md).
