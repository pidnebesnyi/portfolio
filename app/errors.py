from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.templating import is_page, ui_error_page


class ErrorResponse(BaseModel):
    """Uniform error body. Extra keys (e.g. `from`, `action`) are allowed per error code."""

    model_config = {"extra": "allow"}

    code: str
    message: str | None = None


class ApiError(Exception):
    def __init__(self, status_code: int, code: str, message: str | None = None, **extra: Any):
        self.status_code = status_code
        self.body: dict[str, Any] = {"code": code, "message": message, **extra}


_DESCRIPTIONS = {
    400: "Bad request",
    401: "Missing, invalid or expired token",
    403: "Role not allowed",
    404: "Not found",
    409: "Conflict",
    422: "Validation or business rule error",
}


def error_responses(*codes: int) -> dict[int | str, dict[str, Any]]:
    """The OpenAPI entries of the errors a router or route can return, and no others (API
    consumers rely on the document; the coverage report counts every status declared)."""
    return {code: {"model": ErrorResponse, "description": _DESCRIPTIONS[code]} for code in codes}


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api_error(_: Request, exc: ApiError) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content=exc.body)

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(
        request: Request, exc: StarletteHTTPException
    ) -> JSONResponse | HTMLResponse:
        if is_page(request):
            return ui_error_page(request, exc.status_code, exc.headers)
        # Framework-level errors (unknown route, wrong method) get the same body shape as ours
        # instead of FastAPI's {"detail": ...}. A malformed JSON body is a validation error (422).
        codes = {400: "bad_request", 404: "not_found", 405: "method_not_allowed"}
        return JSONResponse(
            status_code=exc.status_code,
            content={"code": codes.get(exc.status_code, "http_error"), "message": str(exc.detail)},
            headers=getattr(exc, "headers", None),
        )

    @app.exception_handler(RequestValidationError)
    async def _validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse | HTMLResponse:
        if is_page(request):  # e.g. a file sent where a form expects text
            return ui_error_page(request, 422)
        for error in exc.errors():
            if error["loc"][0] == "header" and str(error["loc"][1]).lower() == "idempotency-key":
                # A bad key is a client protocol error (400), not a body validation error.
                code, message = "idempotency_key_required", "Idempotency-Key header is required"
                if error["type"] == "string_too_long":
                    limit = error["ctx"]["max_length"]
                    code = "idempotency_key_too_long"
                    message = f"Idempotency-Key header is longer than {limit} characters"
                return JSONResponse(status_code=400, content={"code": code, "message": message})
        # `input` and `ctx` stay out: they repeat what was sent (a password included), and a lone
        # surrogate or NaN in them cannot be written as JSON.
        errors = [{key: error[key] for key in ("type", "loc", "msg")} for error in exc.errors()]
        return JSONResponse(
            status_code=422,
            content={"code": "validation_error", "message": "Invalid request", "errors": errors},
        )
