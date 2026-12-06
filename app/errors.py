"""Domain errors, and the one place that turns every error into problem JSON."""

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from app.models import CallStatus
from app.schemas.problem import PROBLEM_JSON, Problem


class DomainError(Exception):
    status = 400
    title = "Request refused"


class CallNotFound(DomainError):
    status = 404
    title = "Call not found"

    def __init__(self, call_id: str) -> None:
        super().__init__(f"No call has the id {call_id}.")


class CallIdInUse(DomainError):
    status = 409
    title = "Call id already used"

    def __init__(self, call_id: str) -> None:
        super().__init__(f"The call {call_id} was already registered from another number.")


class MoveNotAllowed(DomainError):
    status = 409
    title = "Status move not allowed"

    def __init__(
        self, current: CallStatus, target: CallStatus, allowed: tuple[CallStatus, ...]
    ) -> None:
        moves = ", ".join(allowed) or "none"
        super().__init__(
            f"A call that is {current} cannot move to {target}. "
            f"Allowed moves from {current}: {moves}."
        )


def _response(problem: Problem) -> JSONResponse:
    return JSONResponse(
        problem.model_dump(exclude_none=True), status_code=problem.status, media_type=PROBLEM_JSON
    )


async def _domain_error(request: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, DomainError)
    return _response(Problem(title=error.title, status=error.status, detail=str(error)))


async def _invalid_request(request: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, RequestValidationError)
    # The field and the message only. The value that was sent is not repeated.
    errors = [
        {"field": ".".join(str(part) for part in e["loc"]), "message": e["msg"]}
        for e in error.errors()
    ]
    detail = "; ".join(f"{e['field']}: {e['message']}" for e in errors)
    return _response(Problem(title="Request not valid", status=422, detail=detail, errors=errors))


async def _http_error(request: Request, error: Exception) -> JSONResponse:
    """A path or a method that does not exist."""
    assert isinstance(error, HTTPException)
    return _response(
        Problem(title=str(error.detail), status=error.status_code, detail=str(error.detail))
    )


async def _unexpected(request: Request, error: Exception) -> JSONResponse:
    """A bug or a database that is down still answers with JSON, and says nothing internal."""
    return _response(
        Problem(title="Internal error", status=500, detail="The request could not be completed.")
    )


def add_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(DomainError, _domain_error)
    app.add_exception_handler(RequestValidationError, _invalid_request)
    app.add_exception_handler(HTTPException, _http_error)
    app.add_exception_handler(Exception, _unexpected)
