from fastapi import FastAPI
from opentelemetry.sdk.trace.export import SpanExporter

from app.adapters.auth import build_auth_adapter
from app.adapters.mail import build_mailer
from app.adapters.storage import build_storage
from app.body_limit import BodyLimitMiddleware
from app.config import Settings, get_settings, resolve_runtime_settings
from app.copilot.tools import check_tool_registry
from app.errors import install_error_handlers
from app.logging_ctx import setup_logging
from app.middleware import RequestIdMiddleware
from app.observability import setup_tracing
from app.routers import (
    audit,
    auth,
    catalog,
    copilot,
    copilot_proposals,
    evidence,
    health,
    me,
    members,
    platform,
    products,
    search,
    targets,
)


def create_app(
    settings: Settings | None = None, span_exporter: SpanExporter | None = None
) -> FastAPI:
    settings = resolve_runtime_settings(settings or get_settings())  # 설정이 틀리면 기동 실패
    if settings.copilot_tools_check:  # 도구 스키마(agent/tools.json)를 못 읽으면 기동 실패
        check_tool_registry(settings)
    setup_logging()
    app = FastAPI(title="인증 트래커 API", version="0.1.0")
    app.state.settings = settings
    app.state.auth = build_auth_adapter(settings)
    app.state.mailer = build_mailer(settings)
    app.state.storage = build_storage(settings)
    install_error_handlers(app)
    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(me.router)
    app.include_router(members.router)
    app.include_router(platform.router)
    app.include_router(search.router)  # /catalog/search: catalog 라우터의 /catalog/{...}보다 먼저
    app.include_router(catalog.router)
    app.include_router(products.router)
    app.include_router(targets.router)
    app.include_router(evidence.router)
    app.include_router(audit.router)
    app.include_router(copilot.router)
    app.include_router(copilot_proposals.router)
    # 인증·회사 컨텍스트는 라우트 의존성(app/deps.py)이다. 요청 ID 미들웨어가 가장 바깥이다.
    app.add_middleware(BodyLimitMiddleware, upload_limit=settings.max_upload_bytes)
    app.add_middleware(RequestIdMiddleware)
    setup_tracing(app, settings, span_exporter)  # 반드시 마지막: 가장 바깥에서 span을 연다
    return app


app = create_app()
