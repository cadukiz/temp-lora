"""The one shape of every error (RFC 9457)."""

from typing import Any

from pydantic import BaseModel, Field

PROBLEM_JSON = "application/problem+json"


class Problem(BaseModel):
    type: str = Field(default="about:blank", description="A URI for the kind of problem.")
    title: str = Field(examples=["Status move not allowed"])
    status: int = Field(examples=[409])
    detail: str = Field(
        examples=["A call that is ended cannot move to answered. Allowed moves from ended: none."]
    )
    errors: list[dict[str, str]] | None = Field(
        default=None,
        description="For a request that is not valid: each field and what is wrong with it.",
    )


def problem(description: str) -> dict[str, Any]:
    """The OpenAPI entry of an error response, with its real content type."""
    return {
        "description": description,
        "content": {PROBLEM_JSON: {"schema": Problem.model_json_schema()}},
    }
