"""회사 컨텍스트 의존성: 트랜잭션 시작 직후 SET LOCAL이 걸리고, 끝나면 풀린다. 모델이 스키마와 일치한다."""

from uuid import UUID

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, func, inspect, select, text
from sqlalchemy.orm import Session

from app.db import models
from app.db.session import (
    create_session_factory,
    get_session_factory,
    login_session,
    make_org_db_dependency,
    org_session,
    resolve_membership,
)
from tests.db.conftest import DEMO, OTHER


@pytest.mark.ac("AC-ACC-01-2")
def test_org_session_sets_local_context_and_releases_it(app_engine: Engine) -> None:
    factory = create_session_factory(app_engine)
    with org_session(DEMO, factory) as s:
        assert s.scalar(text("select current_setting('app.current_org', true)")) == str(DEMO)
        assert s.scalar(text("select current_user")) == "app_user"
        assert s.scalar(select(func.count()).select_from(models.Evidence)) == 10
    # 같은 풀 연결을 다시 써도 컨텍스트가 남아 있지 않다
    with factory.begin() as s:
        assert s.scalar(text("select nullif(current_setting('app.current_org', true), '')")) is None


@pytest.mark.ac("AC-ACC-01-2")
def test_org_session_rolls_back_on_error(app_engine: Engine) -> None:
    factory = create_session_factory(app_engine)
    with pytest.raises(RuntimeError), org_session(DEMO, factory) as s:
        s.execute(
            text("insert into supplier (organization_id, name) values (:o, 'tmp')"),
            {"o": str(DEMO)},
        )
        raise RuntimeError("boom")
    with org_session(DEMO, factory) as s:
        assert s.scalar(text("select count(*) from supplier")) == 0


@pytest.mark.ac("AC-ACC-01-2")
def test_org_id_is_bind_parameter_not_concatenated(app_engine: Engine) -> None:
    factory = create_session_factory(app_engine)
    with pytest.raises(ValueError), org_session("x'; drop table member; --", factory):  # type: ignore[arg-type]
        pass


@pytest.mark.ac("AC-ACC-01-2")
def test_fastapi_dependency_scopes_each_request(app_engine: Engine) -> None:
    factory = create_session_factory(app_engine)
    current: dict[str, UUID] = {"org": DEMO}

    def org_from_token() -> UUID:  # M3에서는 검증된 토큰에서 꺼낸다
        return current["org"]

    get_db = make_org_db_dependency(org_from_token)
    api = FastAPI()
    api.dependency_overrides[get_session_factory] = lambda: factory

    @api.get("/n")
    def count(db: Session = Depends(get_db)) -> dict[str, int]:
        return {"n": db.scalar(select(func.count()).select_from(models.Evidence)) or 0}

    client = TestClient(api)
    assert client.get("/n").json() == {"n": 10}
    current["org"] = OTHER
    assert client.get("/n").json() == {"n": 1}


@pytest.mark.ac("AC-ACC-01-2")
def test_login_session_resolves_membership_without_org(app_engine: Engine) -> None:
    factory = create_session_factory(app_engine)
    with login_session(factory) as s:
        assert resolve_membership(s, "dev@demo.example") == [(DEMO, "editor")]


@pytest.mark.ac("AC-ACC-01-2")
def test_login_session_on_reused_pool_connection_sees_zero_rows(app_engine: Engine) -> None:
    """org_session을 마친 같은 풀 연결에서도 login_session은 오류 없이 0건이고 resolve_membership은 동작한다."""
    pooled = create_engine(app_engine.url, pool_size=1, max_overflow=0)
    try:
        factory = create_session_factory(pooled)
        with org_session(DEMO, factory) as s:
            assert s.scalar(text("select count(*) from evidence")) == 10
        with login_session(factory) as s:
            for table in ("evidence", "member", "certification_target", "audit_event"):
                assert s.scalar(text(f"select count(*) from {table}")) == 0, table
            assert resolve_membership(s, "dev@demo.example") == [(DEMO, "editor")]
    finally:
        pooled.dispose()


def test_models_match_schema(owner_engine: Engine) -> None:
    insp = inspect(owner_engine)
    db_tables = {t for t in insp.get_table_names() if t != "alembic_version"}
    assert set(models.Base.metadata.tables) == db_tables
    for name, table in models.Base.metadata.tables.items():
        db_cols = {c["name"]: c for c in insp.get_columns(name)}
        assert {c.name for c in table.columns} == set(db_cols), name
        for c in table.columns:
            assert c.nullable == db_cols[c.name]["nullable"] or c.primary_key, (name, c.name)
