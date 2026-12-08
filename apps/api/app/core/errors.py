"""API error envelope for feature routers."""

from uuid import uuid4

from fastapi import HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute


class ContractRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def handle(request: Request):
            try:
                return await handler(request)
            except RequestValidationError as exc:
                status, code, message = 422, "VALIDATION_ERROR", "Request validation failed"
                details = {"errors": jsonable_encoder(exc.errors())}
            except HTTPException as exc:
                status = exc.status_code
                if isinstance(exc.detail, tuple) and len(exc.detail) == 2:
                    code, message = exc.detail
                else:
                    code, message = "REQUEST_FAILED", str(exc.detail)
                details = {}
            return JSONResponse(
                status_code=status,
                content={
                    "error": {"code": code, "message": message, "details": details},
                    "request_id": request.headers.get("x-request-id") or str(uuid4()),
                },
            )

        return handle
