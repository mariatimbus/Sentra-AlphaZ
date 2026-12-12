"""Bound authenticated HTTP POSTs before FastAPI reads or parses their bodies."""
import asyncio
import logging
from threading import BoundedSemaphore

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from sentra_ai.api.errors import ApiError, error_response
from sentra_ai.config import Settings

logger = logging.getLogger("uvicorn.error")


class RequestLimits:
    def __init__(self, app: ASGIApp, settings: Settings):
        self.app = app
        self.max_body_bytes = settings.max_body_bytes
        self.body_timeout_s = settings.body_timeout_s
        self.slots = BoundedSemaphore(settings.max_in_flight)
        self.running: set[asyncio.Task] = set()

    @staticmethod
    def _too_large() -> ApiError:
        return ApiError(413, "body_too_large", "The request body byte limit was exceeded.")

    def _declared_length(self, scope: Scope) -> int | None:
        values = [value.strip(b" \t") for name, value in scope["headers"] if name == b"content-length"]
        if not values:
            return None
        if len(values) != 1 or not values[0].isdigit():
            raise ApiError(400, "invalid_request", "Invalid Content-Length.")
        digits = values[0].lstrip(b"0") or b"0"
        ceiling = str(self.max_body_bytes).encode("ascii")
        # Compare as decimal strings before int() so a huge header is never parsed as an integer.
        if (len(digits), digits) > (len(ceiling), ceiling):
            raise self._too_large()
        return int(digits)

    async def _read_body(self, scope: Scope, receive: Receive) -> bytes | None:
        declared = self._declared_length(scope)
        clock = asyncio.get_running_loop().time
        deadline = clock() + self.body_timeout_s
        body = bytearray()
        async with asyncio.timeout_at(deadline):
            while True:
                message = await receive()
                if message["type"] == "http.disconnect":
                    return None
                if clock() >= deadline:
                    raise TimeoutError
                chunk = message.get("body", b"")
                if len(chunk) > self.max_body_bytes - len(body):
                    raise self._too_large()
                body.extend(chunk)
                if not message.get("more_body", False):
                    break
        if declared is not None and declared != len(body):
            raise ApiError(400, "invalid_request", "Content-Length does not match the request body.")
        return bytes(body)

    def _completed(self, task: asyncio.Task) -> None:
        self.running.remove(task)
        self.slots.release()
        # Retrieve the exception even when the caller disconnected after admission.
        if not task.cancelled():
            task.exception()

    async def _serve(self, scope: Scope, receive: Receive, send: Send) -> None:
        started = False

        async def track_response(message: Message) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, receive, track_response)
        except Exception as error:
            # Keep unexpected request failures out of server tracebacks containing user data.
            logger.error("Unexpected AI POST failure: %s", type(error).__name__)
            if not started:
                response = error_response(500, "internal_error", "Unexpected error; use the manual workflow.")
                await response(scope, receive, send)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] != "POST":
            await self.app(scope, receive, send)
            return
        if not self.slots.acquire(blocking=False):
            response = error_response(503, "service_busy", "The AI request capacity is occupied.")
            await response(scope, receive, send)
            return

        work = None
        try:
            try:
                body = await self._read_body(scope, receive)
            except TimeoutError:
                response = error_response(408, "body_timeout", "The request body reception deadline expired.")
                await response(scope, receive, send)
                return
            except ApiError as error:
                await error_response(error.status, error.code, error.message)(scope, receive, send)
                return
            if body is None:
                return

            async def replay_body() -> Message:
                nonlocal body
                if body is None:
                    return await receive()
                message: Message = {"type": "http.request", "body": body, "more_body": False}
                body = None
                return message

            # Track only admitted work. Cancelling its caller cannot cancel an existing
            # synchronous route or release the slot before that route has finished.
            work = asyncio.create_task(self._serve(scope, replay_body, send))
            self.running.add(work)
            work.add_done_callback(self._completed)
            await asyncio.shield(work)
        finally:
            if work is None:
                self.slots.release()
