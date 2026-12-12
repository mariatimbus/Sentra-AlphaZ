"""Bearer-token check, applied before the request body is read."""
import hmac

from fastapi import FastAPI, Request
from starlette.types import ASGIApp, Receive, Scope, Send

from sentra_ai.api.errors import error_response

PUBLIC_PATHS = frozenset({"/health"})


class BearerAuth:
    def __init__(self, app: ASGIApp, token: str):
        self.app = app
        self.expected = token.encode("ascii")

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["path"] not in PUBLIC_PATHS:
            request = Request(scope)
            scheme, _, supplied = request.headers.get("authorization", "").partition(" ")
            valid = hmac.compare_digest(supplied.strip().encode("latin-1"), self.expected)
            if scheme.lower() != "bearer" or not valid:
                response = error_response(
                    401,
                    "unauthorized",
                    "A valid bearer token is required.",
                    {"WWW-Authenticate": "Bearer"},
                )
                await response(scope, receive, send)
                return
        await self.app(scope, receive, send)


def install_auth(app: FastAPI, token: str) -> None:
    app.add_middleware(BearerAuth, token=token)
