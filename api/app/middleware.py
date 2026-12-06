"""요청 ID 미들웨어(순수 ASGI). 인증·회사 컨텍스트 미들웨어보다 바깥에 둔다."""

import logging
import re
import uuid

from opentelemetry import trace
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.logging_ctx import start_request_context

access_logger = logging.getLogger("app.access")

REQUEST_ID_HEADER = "X-Request-Id"
_VALID = re.compile(r"^[A-Za-z0-9._\-]{1,128}$")


class RequestIdMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        incoming = ""
        for key, value in scope["headers"]:
            if key == b"x-request-id":
                incoming = value.decode("latin-1")
                break
        request_id = incoming if _VALID.match(incoming) else uuid.uuid4().hex
        scope.setdefault("state", {})["request_id"] = request_id
        ctx = start_request_context(request_id)
        status = 0
        trace.get_current_span().set_attribute("request.id", request_id)

        async def send_with_id(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                headers = [h for h in message["headers"] if h[0].lower() != b"x-request-id"]
                headers.append((b"x-request-id", request_id.encode("latin-1")))
                message = {**message, "headers": headers}
            await send(message)

        try:
            await self.app(scope, receive, send_with_id)
        finally:
            if scope["type"] == "http" and scope.get("path") != "/healthz":
                access_logger.info(
                    "request",
                    extra={
                        "request_id": request_id,
                        "member_id": ctx.get("member_id"),
                        "method": scope.get("method"),
                        "path": scope.get("path"),
                        "status": status,
                    },
                )
