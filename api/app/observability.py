"""OpenTelemetry 기본 설정과 코파일럿 노드별 span 헬퍼(M8)."""

import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from fastapi import FastAPI
from opentelemetry import trace
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import (
    ConsoleSpanExporter,
    SimpleSpanProcessor,
    SpanExporter,
)

from app.config import Settings


def setup_tracing(app: FastAPI, settings: Settings, exporter: SpanExporter | None = None) -> None:
    """exporter를 직접 넘기면(테스트) 그것을 쓰고, 아니면 OTEL_ENABLED일 때 콘솔로 내보낸다."""
    if exporter is None:
        if not settings.otel_enabled:
            return
        exporter = ConsoleSpanExporter()
    provider = TracerProvider(
        resource=Resource.create({"service.name": settings.otel_service_name})
    )
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    FastAPIInstrumentor.instrument_app(app, tracer_provider=provider, excluded_urls="healthz")
    app.state.tracer_provider = provider  # 코파일럿 노드별 span 이 같은 공급자를 쓴다(M8)


# ---------- 코파일럿 노드별 span (M8, AC-NFR-3) ----------
COPILOT_TRACER = "app.copilot"


def copilot_tracer(app: FastAPI) -> trace.Tracer:
    """앱의 TracerProvider 에서 코파일럿 tracer 를 꺼낸다. 관측이 꺼져 있으면 전역(기본 no-op)."""
    provider = getattr(app.state, "tracer_provider", None)
    if provider is not None:
        return provider.get_tracer(COPILOT_TRACER)
    return trace.get_tracer(COPILOT_TRACER)


@contextmanager
def node_span(
    tracer: trace.Tracer, node: str, request_id: str, **attributes: Any
) -> Iterator[trace.Span]:
    """그래프 노드 하나의 span: copilot.<node>. request.id·지연(ms)을 남기고, 호출자가
    도구 호출 수(copilot.tool_calls)·토큰(copilot.tokens_in/out) 등을 덧붙인다."""
    start = time.perf_counter()
    with tracer.start_as_current_span(f"copilot.{node}") as span:
        span.set_attribute("request.id", request_id)
        span.set_attribute("copilot.node", node)
        for key, value in attributes.items():
            if value is not None:
                span.set_attribute(f"copilot.{key}", value)
        try:
            yield span
        finally:
            span.set_attribute("copilot.latency_ms", int((time.perf_counter() - start) * 1000))
