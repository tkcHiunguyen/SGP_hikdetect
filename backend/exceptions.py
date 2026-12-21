"""Shared error responses for all FastAPI routes."""

import logging
from datetime import datetime

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.utils import is_body_allowed_for_status_code
from pydantic import BaseModel
from starlette.exceptions import HTTPException

logger = logging.getLogger("uvicorn.hik")


class AppError(HTTPException):
    """Raise with a public message. Keep the original cause in the server log only."""

    def __init__(self, status_code: int, message: str, *, code: str | None = None, data: BaseModel | None = None):
        super().__init__(status_code, detail=message)
        self.code = code or f"HTTP_{status_code}"
        self.data = data


def handle_error(request: Request, exc: Exception) -> Response:
    detail = None
    if isinstance(exc, RequestValidationError):
        # Do not echo the request body or validation context.
        detail = [{k: v for k, v in item.items() if k in ("loc", "type", "msg")} for item in exc.errors()]
        exc = AppError(422, "Invalid request data", code="INVALID_REQUEST")

    if isinstance(exc, HTTPException):
        if not is_body_allowed_for_status_code(exc.status_code):
            return Response(status_code=exc.status_code, headers=exc.headers)
        path = request.scope["path"] if "route" in request.scope else "<unmatched>"
        reason = str(exc.__cause__ or exc.detail)
        level = logging.ERROR if exc.status_code >= 500 else logging.WARNING
        logger.log(
            level, "[%s] %s %s | %d | %s", datetime.now().strftime("%H:%M:%S"),
            request.method, ascii(path)[1:-1], exc.status_code, " ".join(reason.splitlines()),
        )
    else:
        # Starlette re-raises unexpected errors after sending the response. Uvicorn logs the traceback.
        exc = AppError(500, "Internal server error", code="INTERNAL_ERROR")

    code = exc.code if isinstance(exc, AppError) else f"HTTP_{exc.status_code}"
    message = exc.detail if isinstance(exc.detail, str) else "HTTP request failed"
    body = exc.data.model_dump(mode="json") if isinstance(exc, AppError) and exc.data is not None else {}
    body.update(
        success=False, error={"code": code, "message": message},
        detail=detail if detail is not None else exc.detail,
    )
    return JSONResponse(body, status_code=exc.status_code, headers=exc.headers)


def register_exception_handlers(app: FastAPI) -> None:
    for exc_type in (HTTPException, RequestValidationError, Exception):
        app.add_exception_handler(exc_type, handle_error)
