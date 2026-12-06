"""Alembic 환경. 마이그레이션 계정(migrator)으로만 접속한다.

연결 정보: config의 sqlalchemy.url(테스트가 지정) 또는 PG* 환경 변수.
"""

import os
from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine, pool
from sqlalchemy.engine import URL

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

# 스키마는 SQL 파일과 리비전이 정의한다(autogenerate 미사용).
target_metadata = None


def _url() -> str | URL:
    explicit = config.get_main_option("sqlalchemy.url")
    if explicit:
        return explicit
    return URL.create(
        "postgresql+psycopg",
        username=os.environ.get("PGUSER", "migrator"),
        password=os.environ.get("PGPASSWORD"),
        host=os.environ.get("PGHOST", "localhost"),
        port=int(os.environ.get("PGPORT", "5432")),
        database=os.environ.get("PGDATABASE", "tracker"),
    )


def run_migrations_offline() -> None:
    raise RuntimeError("offline 모드는 지원하지 않는다(SQL 파일을 그대로 실행하는 리비전이 있음)")


def run_migrations_online() -> None:
    engine = create_engine(_url(), poolclass=pool.NullPool)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
