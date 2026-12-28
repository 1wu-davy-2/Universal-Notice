"""Uniform API error type and conversion helpers (contract error format)."""

from __future__ import annotations

from typing import Any

from fastapi.responses import JSONResponse
from pydantic import ValidationError


class ApiError(Exception):
    """Raise anywhere in a route/dependency to produce the contract error body."""

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        *,
        details: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details
        self.headers = headers or {}

    def body(self) -> dict[str, Any]:
        error: dict[str, Any] = {"code": self.code, "message": self.message}
        if self.details:
            error["details"] = self.details
        return {"error": error}

    def to_response(self) -> JSONResponse:
        return JSONResponse(self.body(), status_code=self.status_code, headers=self.headers)


def summarize_pydantic_errors(exc: ValidationError) -> list[dict[str, Any]]:
    """JSON-safe summary of pydantic errors (drops non-serialisable ``ctx``)."""
    items: list[dict[str, Any]] = []
    for err in exc.errors():
        items.append(
            {
                "loc": [str(part) for part in err.get("loc", ())],
                "msg": str(err.get("msg", "invalid value")),
                "type": str(err.get("type", "value_error")),
            }
        )
    return items


def validation_error_from_pydantic(exc: ValidationError, *, message: str = "request validation failed") -> ApiError:
    details: dict[str, Any] = {"errors": summarize_pydantic_errors(exc)}
    first = next(iter(exc.errors()), None)
    if first and first.get("loc"):
        details["field"] = str(first["loc"][-1])
    return ApiError(422, "validation_error", message, details=details)
