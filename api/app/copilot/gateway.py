"""AI 게이트웨이 클라이언트 (AC-AI-00-1, AC-AI-00-2).

규칙(CLAUDE.md 절대 규칙 1):
- 모델은 게이트웨이 별칭 3종(chat-small, chat-large, embed)으로만 부른다. 실제 모델은 게이트웨이
  설정 파일만 안다(ai-gateway/litellm.config.yaml 표준 구성, litellm.local.yaml 로컬 라이트 프로필).
  별칭 밖 이름은 여기서 거절한다.
- OpenAI 호환 클라이언트, base_url=AI_GATEWAY_URL, max_retries=0.
  재시도·폴백·모델별 타임아웃은 게이트웨이 몫이다.
- 요청 ID는 extra_body.metadata.spend_logs_metadata.request_id 로 넘겨
  게이트웨이 사용량 로그에 남긴다. 같은 값을 X-Request-Id 헤더로도 보낸다.
- 실패는 GatewayError(code, retryable)로 바꾼다.
  코드 집합은 agent/tools.json 의 봉투 오류 코드와 같다.
"""

from __future__ import annotations

import time
import uuid
from collections.abc import AsyncIterator, Callable, Iterator, Sequence
from dataclasses import dataclass
from typing import Any, Final, Literal

import openai
from fastapi import Request
from openai import OpenAI

from app.config import Settings

ChatAlias = Literal["chat-small", "chat-large"]
EmbedAlias = Literal["embed"]
CHAT_ALIASES: Final[frozenset[str]] = frozenset({"chat-small", "chat-large"})
EMBED_ALIAS: Final = "embed"
ALIASES: Final[frozenset[str]] = CHAT_ALIASES | {EMBED_ALIAS}
EMBED_DIM: Final = 1024  # db/schema_search.sql 의 vector(1024)

# 텍스트 목록 -> 벡터 목록. 검색·적재 서비스는 이 형태만 안다(테스트는 가짜 임베더를 넣는다).
Embedder = Callable[[Sequence[str]], list[list[float]]]


class GatewayError(Exception):
    """게이트웨이 호출 실패. code 는 tools.json 봉투 코드(UPSTREAM_TIMEOUT 등)."""

    def __init__(self, code: str, message: str, *, retryable: bool) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = retryable


def new_request_id(prefix: str = "cli") -> str:
    """HTTP 요청 밖(CLI·배치)에서 쓰는 요청 ID. 미들웨어의 허용 문자 집합 안에서 만든다."""
    return f"{prefix}-{uuid.uuid4().hex}"


def gateway_metadata(request_id: str) -> dict[str, Any]:
    """게이트웨이(LiteLLM) 사용량 로그에 요청 ID를 남기는 extra_body."""
    return {"metadata": {"spend_logs_metadata": {"request_id": request_id}}}


def _check_alias(alias: str, allowed: frozenset[str]) -> None:
    if alias not in allowed:
        names = ", ".join(sorted(allowed))
        raise ValueError(f"게이트웨이 별칭만 쓸 수 있습니다({names}): {alias!r}")


_TIMEOUT_STATUSES: Final = frozenset({408, 504})


def _translate(exc: Exception) -> GatewayError:
    if isinstance(exc, openai.APITimeoutError):
        return GatewayError("UPSTREAM_TIMEOUT", "AI 게이트웨이 응답 시간 초과", retryable=True)
    if isinstance(exc, openai.APIConnectionError):
        return GatewayError("UPSTREAM_UNAVAILABLE", "AI 게이트웨이 연결 실패", retryable=True)
    if isinstance(exc, openai.APIStatusError):
        status = exc.status_code
        # 게이트웨이(LiteLLM)는 모델 타임아웃을 HTTP 408로 돌려준다
        # (M6 실측, litellm.Timeout 기본값). 앞단 프록시의 게이트웨이 타임아웃은 504.
        # 둘 다 클라이언트 상한보다 먼저 끝난 시간 초과다.
        if status in _TIMEOUT_STATUSES:
            return GatewayError(
                "UPSTREAM_TIMEOUT", f"AI 게이트웨이 모델 시간 초과 {status}", retryable=True
            )
        if status == 429 or status >= 500:
            return GatewayError(
                "UPSTREAM_UNAVAILABLE", f"AI 게이트웨이 오류 {status}", retryable=True
            )
        return GatewayError("INTERNAL", f"AI 게이트웨이 요청 거절 {status}", retryable=False)
    if isinstance(exc, openai.OpenAIError):
        return GatewayError("INTERNAL", "AI 게이트웨이 호출 실패", retryable=False)
    raise exc


@dataclass(frozen=True)
class StreamTiming:
    """스트리밍 호출 측정값. served_model 은 게이트웨이가 응답에 적은 모델(폴백 확인용, 표시만)."""

    text: str
    first_token_s: float | None
    total_s: float
    served_model: str | None
    chunks: int


class GatewayClient:
    """별칭 전용 게이트웨이 클라이언트. 스레드 안전한 OpenAI 클라이언트 하나를 감싼다."""

    def __init__(self, settings: Settings, *, client: OpenAI | None = None) -> None:
        self.settings = settings
        self.client = client or build_openai_client(settings)

    # ---- 임베딩 ----
    def embed(
        self, texts: Sequence[str], *, request_id: str, timeout: float | None = None
    ) -> list[list[float]]:
        """texts 를 embed 별칭으로 임베딩한다. 배치 크기는 AI_EMBED_BATCH_SIZE.

        timeout 을 주면 AI_EMBED_TIMEOUT_S 대신 그 값(초)을 HTTP 상한으로 쓴다(도구의 남은 예산).
        """
        out: list[list[float]] = []
        size = max(1, self.settings.ai_embed_batch_size)
        limit = self.settings.ai_embed_timeout_s if timeout is None else max(timeout, 0.01)
        for start in range(0, len(texts), size):
            batch = list(texts[start : start + size])
            try:
                res = self.client.embeddings.create(
                    model=EMBED_ALIAS,
                    input=batch,
                    encoding_format="float",
                    timeout=limit,
                    extra_body=gateway_metadata(request_id),
                    extra_headers={"X-Request-Id": request_id},
                )
            except Exception as exc:
                raise _translate(exc) from exc
            rows = sorted(res.data, key=lambda d: d.index)
            for row in rows:
                if len(row.embedding) != EMBED_DIM:
                    raise GatewayError(
                        "INTERNAL",
                        f"임베딩 차원이 {EMBED_DIM}이 아님: {len(row.embedding)}",
                        retryable=False,
                    )
                out.append(list(row.embedding))
        return out

    def embedder(self, request_id: str) -> BoundEmbedder:
        """요청 ID를 묶은 Embedder. 검색·적재 서비스에 넘긴다(호출별 timeout 을 받을 수 있다)."""
        return BoundEmbedder(self, request_id)

    def async_chat_client(self) -> AsyncChatClient:
        """코파일럿 스트림 하나에서 쓸 비동기 채팅 클라이언트(호출자가 aclose 한다)."""
        return AsyncChatClient(self.settings)

    # ---- 채팅 ----
    def chat(
        self,
        alias: ChatAlias,
        messages: list[dict[str, Any]],
        *,
        request_id: str,
        max_tokens: int | None = None,
        temperature: float | None = None,
    ) -> str:
        _check_alias(alias, CHAT_ALIASES)
        kwargs: dict[str, Any] = {}
        if max_tokens is not None:
            kwargs["max_tokens"] = max_tokens
        if temperature is not None:
            kwargs["temperature"] = temperature
        try:
            res = self.client.chat.completions.create(
                model=alias,
                messages=messages,  # type: ignore[arg-type]
                extra_body=gateway_metadata(request_id),
                extra_headers={"X-Request-Id": request_id},
                **kwargs,
            )
        except Exception as exc:
            raise _translate(exc) from exc
        return res.choices[0].message.content or ""

    def stream_chat(
        self,
        alias: ChatAlias,
        messages: list[dict[str, Any]],
        *,
        request_id: str,
        max_tokens: int | None = None,
        temperature: float | None = None,
    ) -> Iterator[tuple[str, str | None]]:
        """(토큰 조각, 응답 모델) 을 차례로 낸다."""
        _check_alias(alias, CHAT_ALIASES)
        kwargs: dict[str, Any] = {}
        if max_tokens is not None:
            kwargs["max_tokens"] = max_tokens
        if temperature is not None:
            kwargs["temperature"] = temperature
        try:
            stream = self.client.chat.completions.create(
                model=alias,
                messages=messages,  # type: ignore[arg-type]
                stream=True,
                extra_body=gateway_metadata(request_id),
                extra_headers={"X-Request-Id": request_id},
                **kwargs,
            )
            for chunk in stream:
                piece = ""
                if chunk.choices:
                    piece = chunk.choices[0].delta.content or ""
                yield piece, getattr(chunk, "model", None)
        except GatewayError:
            raise
        except Exception as exc:
            raise _translate(exc) from exc

    def timed_stream(
        self,
        alias: ChatAlias,
        messages: list[dict[str, Any]],
        *,
        request_id: str,
        max_tokens: int | None = None,
        temperature: float | None = None,
    ) -> StreamTiming:
        """스모크·실측용: 첫 토큰 시간과 전체 시간을 잰다."""
        start = time.perf_counter()
        first: float | None = None
        parts: list[str] = []
        served: str | None = None
        chunks = 0
        for piece, model in self.stream_chat(
            alias, messages, request_id=request_id, max_tokens=max_tokens, temperature=temperature
        ):
            chunks += 1
            served = served or model
            if piece:
                if first is None:
                    first = time.perf_counter() - start
                parts.append(piece)
        return StreamTiming("".join(parts), first, time.perf_counter() - start, served, chunks)


class BoundEmbedder:
    """요청 ID를 묶은 임베더. Embedder 로 쓰이고, 코파일럿 도구는 남은 예산을 timeout 으로 준다."""

    supports_timeout: Final = True

    def __init__(self, gateway: GatewayClient, request_id: str) -> None:
        self.gateway = gateway
        self.request_id = request_id

    def __call__(self, texts: Sequence[str], *, timeout: float | None = None) -> list[list[float]]:
        return self.gateway.embed(texts, request_id=self.request_id, timeout=timeout)


# ---- 비동기 채팅(M8 코파일럿 그래프) ----
@dataclass(frozen=True)
class ToolCall:
    """모델이 요청한 도구 호출 하나(스트림에서 조각을 모아 완성한 것)."""

    id: str
    name: str
    arguments: str  # 모델이 낸 JSON 문자열 그대로(검증은 도구 층이 한다)


@dataclass(frozen=True)
class ChatChunk:
    """astream_chat 이 내는 조각. kind: text | tool_calls | usage."""

    kind: str
    text: str = ""
    tool_calls: tuple[ToolCall, ...] = ()
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    model: str | None = None
    finish_reason: str | None = None  # usage 조각에만(stop·length·tool_calls 등)


class AsyncChatClient:
    """요청(스트림) 하나 동안 쓰는 비동기 채팅 클라이언트. 별칭 전용, max_retries=0.

    AsyncOpenAI 의 HTTP 연결은 이벤트 루프에 묶이므로 요청마다 만들고 aclose 로 닫는다.
    호출 태스크가 취소되면 스트림 컨텍스트가 응답을 닫아 게이트웨이 쪽 생성도 끊긴다
    (클라이언트 끊김 → 모델 호출 취소, AC-AI-01-2).
    """

    def __init__(self, settings: Settings, *, client: openai.AsyncOpenAI | None = None) -> None:
        self.settings = settings
        self.client = client or build_async_openai_client(settings)

    async def aclose(self) -> None:
        await self.client.close()

    async def achat(
        self,
        alias: ChatAlias,
        messages: list[dict[str, Any]],
        *,
        request_id: str,
        max_tokens: int | None = None,
        temperature: float | None = None,
        seed: int | None = None,
        json_mode: bool = False,
    ) -> ChatChunk:
        """스트리밍 없는 호출. 결과 텍스트와 사용량을 ChatChunk(kind=text)로 돌려준다."""
        _check_alias(alias, CHAT_ALIASES)
        kwargs: dict[str, Any] = {}
        if max_tokens is not None:
            kwargs["max_tokens"] = max_tokens
        if temperature is not None:
            kwargs["temperature"] = temperature
        if seed is not None:
            kwargs["seed"] = seed
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}
        try:
            res = await self.client.chat.completions.create(
                model=alias,
                messages=messages,  # type: ignore[arg-type]
                extra_body=gateway_metadata(request_id),
                extra_headers={"X-Request-Id": request_id},
                **kwargs,
            )
        except Exception as exc:
            raise _translate(exc) from exc
        usage = res.usage
        return ChatChunk(
            "text",
            text=(res.choices[0].message.content or "") if res.choices else "",
            prompt_tokens=usage.prompt_tokens if usage else None,
            completion_tokens=usage.completion_tokens if usage else None,
            model=getattr(res, "model", None),
        )

    async def astream_chat(
        self,
        alias: ChatAlias,
        messages: list[dict[str, Any]],
        *,
        request_id: str,
        tools: list[dict[str, Any]] | None = None,
        max_tokens: int | None = None,
        temperature: float | None = None,
        seed: int | None = None,
    ) -> AsyncIterator[ChatChunk]:
        """텍스트 조각(kind=text)을 차례로 내고, 끝에 도구 호출(kind=tool_calls)과
        사용량(kind=usage)을 하나씩 낸다(있을 때만)."""
        _check_alias(alias, CHAT_ALIASES)
        kwargs: dict[str, Any] = {"stream_options": {"include_usage": True}}
        if max_tokens is not None:
            kwargs["max_tokens"] = max_tokens
        if temperature is not None:
            kwargs["temperature"] = temperature
        if seed is not None:
            kwargs["seed"] = seed
        if tools:
            kwargs["tools"] = tools
        calls: dict[int, dict[str, str]] = {}
        usage: Any = None
        finish: str | None = None
        served: str | None = None
        try:
            stream = await self.client.chat.completions.create(
                model=alias,
                messages=messages,  # type: ignore[arg-type]
                stream=True,
                extra_body=gateway_metadata(request_id),
                extra_headers={"X-Request-Id": request_id},
                **kwargs,
            )
            async with stream:  # 취소·예외에도 응답을 닫는다
                async for chunk in stream:
                    served = served or getattr(chunk, "model", None)
                    if getattr(chunk, "usage", None):
                        usage = chunk.usage
                    if not chunk.choices:
                        continue
                    finish = getattr(chunk.choices[0], "finish_reason", None) or finish
                    delta = chunk.choices[0].delta
                    for tc in delta.tool_calls or []:
                        slot = calls.setdefault(tc.index, {"id": "", "name": "", "arguments": ""})
                        if tc.id:
                            slot["id"] = tc.id
                        if tc.function is not None:
                            slot["name"] += tc.function.name or ""
                            slot["arguments"] += tc.function.arguments or ""
                    if delta.content:
                        yield ChatChunk("text", text=delta.content, model=served)
        except GatewayError:
            raise
        except Exception as exc:
            raise _translate(exc) from exc
        if calls:
            yield ChatChunk(
                "tool_calls",
                tool_calls=tuple(
                    ToolCall(c["id"] or f"call_{i}", c["name"], c["arguments"] or "{}")
                    for i, c in sorted(calls.items())
                ),
                model=served,
            )
        if usage is not None or finish is not None:
            yield ChatChunk(
                "usage",
                prompt_tokens=usage.prompt_tokens if usage is not None else None,
                completion_tokens=usage.completion_tokens if usage is not None else None,
                model=served,
                finish_reason=finish,
            )


def build_async_openai_client(settings: Settings) -> openai.AsyncOpenAI:
    if not settings.ai_gateway_url:
        raise GatewayError("INTERNAL", "AI_GATEWAY_URL이 설정되지 않았습니다", retryable=False)
    return openai.AsyncOpenAI(
        base_url=settings.ai_gateway_url,
        api_key=settings.ai_gateway_key or "unset",
        max_retries=0,  # 재시도는 게이트웨이에서만
        timeout=settings.ai_gateway_timeout_s,
    )


def build_openai_client(settings: Settings) -> OpenAI:
    if not settings.ai_gateway_url:
        raise GatewayError("INTERNAL", "AI_GATEWAY_URL이 설정되지 않았습니다", retryable=False)
    return OpenAI(
        base_url=settings.ai_gateway_url,
        api_key=settings.ai_gateway_key or "unset",  # 키가 없으면 게이트웨이가 401로 거절한다
        max_retries=0,  # 재시도는 게이트웨이에서만
        timeout=settings.ai_gateway_timeout_s,
    )


def get_gateway(request: Request) -> GatewayClient:
    """FastAPI 의존성. 앱마다 클라이언트 하나를 처음 쓸 때 만든다(테스트는 dependency_overrides)."""
    gw = getattr(request.app.state, "gateway", None)
    if gw is None:
        gw = GatewayClient(request.app.state.settings)
        request.app.state.gateway = gw
    return gw
