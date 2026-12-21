"""Error response body: RFC 9457 (formerly RFC 7807) problem details."""

from __future__ import annotations

from pydantic import BaseModel, Field


class ValidationIssue(BaseModel):
    """One invalid field. The submitted value is never echoed back."""

    loc: list[str | int]
    message: str
    type: str


class ProblemDetail(BaseModel):
    """Body of every error response (``Content-Type: application/problem+json``)."""

    type: str = Field(description="URI reference identifying the problem type.")
    title: str = Field(description="Short, human-readable summary.")
    status: int = Field(description="HTTP status code.")
    code: str = Field(description="Stable machine-readable error code, e.g. `not_found`.")
    detail: str | None = Field(default=None, description="Human-readable explanation.")
    request_id: str | None = Field(default=None, description="Quote this when reporting bugs.")
    errors: list[ValidationIssue] | None = Field(
        default=None, description="Field errors (validation failures only)."
    )
