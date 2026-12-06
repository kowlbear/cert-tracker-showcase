"""요청 본문 상한 미들웨어(순수 ASGI). 요청 ID 미들웨어 안쪽, 인증보다 바깥.

FastAPI는 multipart 본문 전체를 인증 의존성보다 먼저 임시 파일로 받는다. 그래서 인증하지 않은
클라이언트도 큰 업로드로 디스크를 채울 수 있다. 여기서 먼저 끊는다.

- Content-Length가 상한을 넘으면 본문을 읽지 않고 413.
- Content-Length가 없거나 거짓이어도 받은 바이트가 상한을 넘는 순간 끊고 413.
요청 ID 미들웨어 안쪽이라 413에도 X-Request-Id가 붙는다.
"""

import re

from starlette.requests import Request
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.errors import ApiError, error_response

MULTIPART_MARGIN = 64 * 1024  # 멀티파트 경계·폼 필드 여유분
DEFAULT_BODY_LIMIT = 10 * 1024 * 1024  # 업로드 경로가 아닌 요청의 넉넉한 상한
_UPLOAD_PATH = re.compile(r"^/api/v1/evidence(/[^/]+/versions)?$")


class BodyLimitMiddleware:
    def __init__(
        self, app: ASGIApp, upload_limit: int, default_limit: int = DEFAULT_BODY_LIMIT
    ) -> None:
        self.app = app
        self.upload_limit = upload_limit + MULTIPART_MARGIN
        self.default_limit = default_limit

    def _limit(self, scope: Scope) -> int:
        if scope.get("method") == "POST" and _UPLOAD_PATH.match(scope.get("path", "")):
            return self.upload_limit
        return self.default_limit

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        limit = self._limit(scope)
        for key, value in scope["headers"]:
            if key == b"content-length":
                try:
                    declared = int(value)
                except ValueError:
                    declared = 0
                if declared > limit:
                    response = error_response(
                        Request(scope), 413, "payload_too_large", "요청 본문이 너무 큽니다"
                    )
                    await response(scope, receive, send)
                    return
                break
        received = 0
        exceeded = False
        responded = False

        async def limited_receive() -> Message:
            nonlocal received, exceeded
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    # FastAPI가 이 오류를 400으로 바꾸므로 guarded_send가 413으로 바꾼다
                    exceeded = True
                    raise ApiError(413, "payload_too_large", "요청 본문이 너무 큽니다")
            return message

        async def guarded_send(message: Message) -> None:
            nonlocal responded
            if not exceeded:
                await send(message)
                return
            if not responded:  # 앱이 만든 응답(400 등)을 버리고 413 봉투 하나만 보낸다
                responded = True
                response = error_response(
                    Request(scope), 413, "payload_too_large", "요청 본문이 너무 큽니다"
                )
                await response(scope, receive, send)

        await self.app(scope, limited_receive, guarded_send)
