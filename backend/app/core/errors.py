"""Domain exceptions and their mapping to problem+json responses.

Services raise :class:`AppError` subclasses. They never build HTTP responses themselves.
Unexpected exceptions become a generic 500 response, with no stack trace or internal detail.
"""

from __future__ import annotations

from collections.abc import Mapping
from http import HTTPStatus
from typing import Any, ClassVar

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.logging import get_logger
from app.schemas.errors import ProblemDetail, ValidationIssue

PROBLEM_CONTENT_TYPE = "application/problem+json"
logger = get_logger("app.errors")


class AppError(Exception):
    """Base for expected, user-facing errors."""

    status_code: ClassVar[int] = 500
    code: ClassVar[str] = "internal_error"
    title: ClassVar[str] = "Internal server error"

    def __init__(
        self,
        detail: str | None = None,
        *,
        code: str | None = None,
        headers: Mapping[str, str] | None = None,
    ):
        super().__init__(detail or self.title)
        self.detail = detail
        self.error_code = code or type(self).code
        self.headers = dict(headers or {})


class BadRequestError(AppError):
    status_code = 400
    code = "bad_request"
    title = "Bad request"


class UnauthorizedError(AppError):
    status_code = 401
    code = "unauthorized"
    title = "Authentication required"

    def __init__(self, detail: str | None = None) -> None:
        super().__init__(detail, headers={"WWW-Authenticate": "Bearer"})


class ForbiddenError(AppError):
    status_code = 403
    code = "forbidden"
    title = "Forbidden"


class NotFoundError(AppError):
    status_code = 404
    code = "not_found"
    title = "Not found"


class ConflictError(AppError):
    status_code = 409
    code = "conflict"
    title = "Conflict"


class PayloadTooLargeError(AppError):
    status_code = 413
    code = "payload_too_large"
    title = "Payload too large"


class UnsupportedMediaTypeError(AppError):
    status_code = 415
    code = "unsupported_media_type"
    title = "Unsupported media type"


class LengthRequiredError(AppError):
    status_code = 411
    code = "length_required"
    title = "Length required"


class InvalidMediaError(AppError):
    """The file is the right type but its content breaks a limit or rule."""

    status_code = 422
    code = "invalid_media"
    title = "Invalid media file"


class ServiceUnavailableError(AppError):
    status_code = 503
    code = "service_unavailable"
    title = "Service unavailable"


def problem_response(
    request: Request,
    *,
    status: int,
    code: str,
    title: str,
    detail: str | None = None,
    errors: list[ValidationIssue] | None = None,
    headers: Mapping[str, str] | None = None,
) -> JSONResponse:
    """Build a problem+json response that carries the request ID."""
    body = ProblemDetail(
        type=f"/problems/{code}",
        title=title,
        status=status,
        code=code,
        detail=detail,
        request_id=getattr(request.state, "request_id", None),
        errors=errors,
    )
    return JSONResponse(
        body.model_dump(exclude_none=True),
        status_code=status,
        media_type=PROBLEM_CONTENT_TYPE,
        headers=dict(headers or {}),
    )


_HTTP_CODES: Mapping[int, str] = {
    404: "not_found",
    405: "method_not_allowed",
    406: "not_acceptable",
    413: "payload_too_large",
}


def register_exception_handlers(app: FastAPI) -> None:
    """Install the handlers that turn every error into problem+json."""

    @app.exception_handler(AppError)
    async def _app_error(request: Request, exc: AppError) -> JSONResponse:
        if exc.status_code >= 500:
            logger.error("app_error", code=exc.error_code, status=exc.status_code)
        return problem_response(
            request,
            status=exc.status_code,
            code=exc.error_code,
            title=exc.title,
            detail=exc.detail,
            headers=exc.headers,
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        status = exc.status_code
        detail = exc.detail if isinstance(exc.detail, str) and status < 500 else None
        return problem_response(
            request,
            status=status,
            code=_HTTP_CODES.get(status, "http_error"),
            title=HTTPStatus(status).phrase,
            detail=detail,
            headers=exc.headers,
        )

    @app.exception_handler(RequestValidationError)
    async def _validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        issues = [
            ValidationIssue(loc=list(err.get("loc", ())), message=err["msg"], type=err["type"])
            for err in exc.errors()
        ]
        return problem_response(
            request,
            status=422,
            code="validation_error",
            title="Request validation failed",
            errors=issues,
        )

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("unhandled_error", error_type=type(exc).__name__)
        return problem_response(request, status=500, code="internal_error", title="Internal error")


def openapi_error_responses(*statuses: int) -> dict[int | str, dict[str, Any]]:
    """Describe problem+json error responses in OpenAPI for the given status codes."""
    return {
        status: {
            "model": ProblemDetail,
            "description": HTTPStatus(status).phrase,
            "content": {PROBLEM_CONTENT_TYPE: {}},
        }
        for status in statuses
    }
