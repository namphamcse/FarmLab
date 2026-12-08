"""Standardized API error envelope and FastAPI exception handlers (owner: F3).

Harmonized with F1's ``ContractRoute`` (``app/core/errors.py``) and F2's
``ContractErrorRoute`` (``app/features/actions/router.py``) so all routes emit:
``{"error": {"code": str, "message": str, "details": dict}, "request_id": str}``
"""

from __future__ import annotations

import uuid
from http import HTTPStatus
from typing import Any

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException


class ApiError(Exception):
    """Domain/HTTP error rendered using the contract error envelope."""

    def __init__(
        self,
        *,
        status_code: int,
        code: str,
        message: str,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details: dict[str, Any] = details if details is not None else {}


def resolve_request_id(request: Request) -> str:
    """Return a stable request ID from header/state, generating a UUID if absent."""

    existing = getattr(request.state, "request_id", None)
    if isinstance(existing, str) and existing:
        return existing

    header_id = request.headers.get("x-request-id", "").strip()
    request_id = header_id if header_id else str(uuid.uuid4())
    request.state.request_id = request_id
    return request_id


def build_error_payload(
    *,
    code: str,
    message: str,
    details: dict[str, Any] | None,
    request_id: str,
) -> dict[str, Any]:
    return {
        "error": {
            "code": code,
            "message": message,
            "details": details if details is not None else {},
        },
        "request_id": request_id,
    }


def _default_code_for_status(status_code: int) -> str:
    mapping = {
        400: "BAD_REQUEST",
        401: "UNAUTHORIZED",
        403: "FORBIDDEN",
        404: "NOT_FOUND",
        405: "METHOD_NOT_ALLOWED",
        409: "CONFLICT",
        422: "VALIDATION_ERROR",
        500: "INTERNAL_ERROR",
        503: "SERVICE_UNAVAILABLE",
    }
    if status_code in mapping:
        return mapping[status_code]
    try:
        return HTTPStatus(status_code).name
    except ValueError:
        return f"HTTP_{status_code}"


async def api_error_handler(request: Request, exc: ApiError) -> JSONResponse:
    request_id = resolve_request_id(request)
    return JSONResponse(
        status_code=exc.status_code,
        content=build_error_payload(
            code=exc.code,
            message=exc.message,
            details=exc.details,
            request_id=request_id,
        ),
        headers={"X-Request-ID": request_id},
    )


async def validation_error_handler(
    request: Request,
    exc: RequestValidationError,
) -> JSONResponse:
    request_id = resolve_request_id(request)
    return JSONResponse(
        status_code=422,
        content=build_error_payload(
            code="VALIDATION_ERROR",
            message="Request validation failed",
            details={"errors": jsonable_encoder(exc.errors())},
            request_id=request_id,
        ),
        headers={"X-Request-ID": request_id},
    )


async def http_exception_handler(
    request: Request,
    exc: StarletteHTTPException,
) -> JSONResponse:
    request_id = resolve_request_id(request)
    details: dict[str, Any] = {}
    if isinstance(exc.detail, tuple) and len(exc.detail) == 2:
        code, message = str(exc.detail[0]), str(exc.detail[1])
    elif isinstance(exc.detail, dict) and "code" in exc.detail and "message" in exc.detail:
        code = str(exc.detail["code"])
        message = str(exc.detail["message"])
        raw_details = exc.detail.get("details")
        if isinstance(raw_details, dict):
            details = raw_details
    else:
        code = _default_code_for_status(exc.status_code)
        message = str(exc.detail) if exc.detail else code

    return JSONResponse(
        status_code=exc.status_code,
        content=build_error_payload(
            code=code,
            message=message,
            details=details,
            request_id=request_id,
        ),
        headers={"X-Request-ID": request_id},
    )


def register_error_handlers(app: FastAPI) -> None:
    """Attach contract-compliant exception handlers to the FastAPI app."""

    app.add_exception_handler(ApiError, api_error_handler)  # type: ignore[arg-type]
    app.add_exception_handler(RequestValidationError, validation_error_handler)  # type: ignore[arg-type]
    app.add_exception_handler(StarletteHTTPException, http_exception_handler)  # type: ignore[arg-type]
