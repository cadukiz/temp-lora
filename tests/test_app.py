"""The application as a whole: its documentation, and what it does when it breaks."""

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.config import Settings
from app.main import create_app


async def test_the_app_serves_its_openapi_document_as_json(api: AsyncClient) -> None:
    response = await api.get("/openapi.json")

    assert response.status_code == 200
    assert response.headers["content-type"] == "application/json"
    document = response.json()
    assert document["info"]["title"] == "Harbour Street Vets caller card"
    assert set(document["paths"]) >= {"/calls", "/calls/{call_id}"}


async def test_every_documented_error_is_problem_json(app: FastAPI) -> None:
    """The contract says which errors each route can return, and in which shape."""
    errors = [
        (path, method, status, response)
        for path, methods in app.openapi()["paths"].items()
        for method, operation in methods.items()
        for status, response in operation["responses"].items()
        if status.startswith(("4", "5"))
    ]

    assert len(errors) >= 6
    for path, method, status, response in errors:
        assert list(response["content"]) == ["application/problem+json"], (method, path, status)


async def test_a_database_that_is_down_still_answers_with_problem_json() -> None:
    """A6. Also a failure nobody planned for answers with JSON, and tells nothing internal."""
    broken = create_app(
        Settings(
            database_url="postgresql+asyncpg://vet:vet@localhost:1/none", openrouter_api_key=""
        )
    )
    transport = ASGITransport(app=broken, raise_app_exceptions=False)

    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/calls")
    await broken.state.context.close()

    assert response.status_code == 500
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json() == {
        "type": "about:blank",
        "title": "Internal error",
        "status": 500,
        "detail": "The request could not be completed.",
    }
