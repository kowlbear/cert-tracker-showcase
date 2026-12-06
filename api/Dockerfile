# syntax=docker/dockerfile:1
FROM python:3.12-slim AS builder
COPY --from=ghcr.io/astral-sh/uv:0.13.8 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY app ./app

FROM python:3.12-slim AS runtime
RUN useradd --create-home --uid 10001 appuser
WORKDIR /app
COPY --from=builder --chown=appuser:appuser /app /app
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1

# migrate 이미지: alembic(앱 의존성에 포함)과 psql(시드의 \copy용)이 모두 필요하다.
# 마이그레이션 파일은 api 이미지에 넣지 않는다. SQL·시드는 compose가 /kit(읽기 전용)으로 마운트한다.
FROM runtime AS migrate
USER root
RUN apt-get update && apt-get install -y --no-install-recommends postgresql-client \
    && rm -rf /var/lib/apt/lists/*
COPY --chown=appuser:appuser alembic.ini ./
COPY --chown=appuser:appuser migrations ./migrations
USER appuser
CMD ["alembic", "upgrade", "head"]

# api 단계(운영 이미지). [공개판] 원본은 agent/ 의 도구 스키마·프롬프트를 이미지에 복사하고 평가 이미지 단계를 두지만, 공개판에는 둘 다 없다.
FROM runtime AS api
USER appuser
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --retries=5 \
  CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8000/healthz')"
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
