"""Every error leaves the service as the contract's {code, message}.

Messages name the failing field but never repeat submitted values.
"""
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

_CODES = {400: "invalid_request", 404: "not_found", 405: "method_not_allowed"}


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def error_response(status: int, code: str, message: str, headers=None) -> JSONResponse:
    return JSONResponse({"code": code, "message": message}, status_code=status, headers=headers)


def _describe(error: dict) -> str:
    location = list(error["loc"])
    if error["type"] == "extra_forbidden":
        location.pop()  # the unexpected key is client-supplied text
        text = "unexpected field"
    else:
        text = error["msg"]
    path = ".".join(str(part) for part in location) or "body"
    return f"{path}: {text}"


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def api_error(request: Request, error: ApiError):
        return error_response(error.status, error.code, error.message)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, error: RequestValidationError):
        problems = error.errors()
        message = "; ".join(_describe(problem) for problem in problems[:5])
        return error_response(400, "invalid_request", message)

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, error: HTTPException):
        code = _CODES.get(error.status_code, "http_error")
        return error_response(error.status_code, code, str(error.detail), error.headers)

    @app.exception_handler(Exception)
    async def unexpected(request: Request, error: Exception):
        return error_response(500, "internal_error", "Unexpected error; use the manual workflow.")
