"""DB 테스트 인프라 (M0 결정 C7).

- 세션 시작 시 TEST_DATABASE(기본 tracker_test_db)를 새로 만들어 alembic upgrade head + demo 시드를 적재한다.
- 각 테스트는 트랜잭션 롤백으로 격리한다. 롤백으로 안 되는 테스트(pilot 시드)는 템플릿 복제 DB를 쓴다.
- 실제 PostgreSQL을 쓰고 RLS를 모킹하지 않는다. 공용 `tracker` DB는 건드리지 않는다.
- 접속 정보: PGHOST·PGPORT·PGUSER(기본 migrator)·PGPASSWORD. 비밀번호 기본값은 로컬 compose의 개발 값이다.
- psql이 PATH에 없으면 docker run(pgvector/pgvector:pg16)으로 시드를 넣는다.
"""

import os
import shutil
import subprocess
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Connection, Engine, create_engine, text
from sqlalchemy.engine import URL
from sqlalchemy.pool import NullPool

API_DIR = Path(__file__).resolve().parents[2]
ROOT = API_DIR.parent

HOST = os.environ.get("PGHOST", "localhost")
PORT = int(os.environ.get("PGPORT", "5432"))
OWNER = os.environ.get("PGUSER", "migrator")
OWNER_PW = os.environ.get("PGPASSWORD", "migrator-local-only")
APP_USER = "app_user"
APP_PW = os.environ.get(
    "APP_USER_PASSWORD", "change-me-local-only"
)  # schema.sql이 만든 로컬 개발 값
TEST_DB = os.environ.get("TEST_DATABASE", "tracker_test_db")

DEMO = uuid.UUID("00000000-0000-0000-0000-00000000d001")
OTHER = uuid.UUID("00000000-0000-0000-0000-00000000e001")
PILOT = uuid.UUID("00000000-0000-0000-0000-00000000f001")
EXAMPLE2 = uuid.UUID("00000000-0000-0000-0000-000000007001")
M_ADMIN = "00000000-0000-0000-0000-0000000a0001"
M_DEV = "00000000-0000-0000-0000-0000000a0002"


def _url(user: str, pw: str, db: str) -> URL:
    return URL.create(
        "postgresql+psycopg", username=user, password=pw, host=HOST, port=PORT, database=db
    )


def _engine(user: str, pw: str, db: str) -> Engine:
    return create_engine(_url(user, pw, db))


def _run_psql(db: str, sql_file: str) -> None:
    """저장소 루트를 작업 디렉터리로 psql -f (\\copy의 상대 경로 때문)."""
    args = ["-X", "-q", "-v", "ON_ERROR_STOP=1", "-f", sql_file]
    if shutil.which("psql"):
        cmd = ["psql", *args]
        env = {
            **os.environ,
            "PGHOST": HOST,
            "PGPORT": str(PORT),
            "PGUSER": OWNER,
            "PGPASSWORD": OWNER_PW,
            "PGDATABASE": db,
        }
        subprocess.run(cmd, cwd=ROOT, env=env, check=True, capture_output=True, text=True)
        return
    host = "host.docker.internal" if HOST in ("localhost", "127.0.0.1") else HOST
    cmd = [
        "docker", "run", "--rm", "-v", f"{ROOT}:/kit:ro", "-w", "/kit",
        "-e", f"PGHOST={host}", "-e", f"PGPORT={PORT}", "-e", f"PGUSER={OWNER}",
        "-e", "PGPASSWORD", "-e", f"PGDATABASE={db}",
        "pgvector/pgvector:pg16", "psql", *args,
    ]  # fmt: skip
    subprocess.run(
        cmd, env={**os.environ, "PGPASSWORD": OWNER_PW}, check=True, capture_output=True, text=True
    )


def _recreate_db(name: str, template: str | None = None) -> None:
    assert name != "tracker", "공용 tracker DB는 테스트가 건드리지 않는다"
    eng = _engine(OWNER, OWNER_PW, "postgres").execution_options(isolation_level="AUTOCOMMIT")
    with eng.connect() as c:
        c.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        tpl = f' TEMPLATE "{template}"' if template else ""
        c.execute(text(f'CREATE DATABASE "{name}"{tpl}'))
    eng.dispose()


def _upgrade(db: str) -> None:
    cfg = Config(str(API_DIR / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", _url(OWNER, OWNER_PW, db).render_as_string(False))
    command.upgrade(cfg, "head")


_BUILT: set[str] = set()


@pytest.fixture(scope="session")
def test_db() -> Iterator[str]:
    """새 DB → alembic upgrade head → demo 시드."""
    if TEST_DB not in _BUILT:  # tests/api 가 이 픽스처를 재사용하므로 프로세스당 한 번만 만든다
        _recreate_db(TEST_DB)
        _upgrade(TEST_DB)
        _run_psql(TEST_DB, "db/demo_seed.sql")
        _BUILT.add(TEST_DB)
    yield TEST_DB


@pytest.fixture(scope="session")
def owner_engine(test_db: str) -> Iterator[Engine]:
    eng = _engine(OWNER, OWNER_PW, test_db)
    yield eng
    eng.dispose()


@pytest.fixture(scope="session")
def app_engine(test_db: str) -> Iterator[Engine]:
    eng = _engine(APP_USER, APP_PW, test_db)
    yield eng
    eng.dispose()


@pytest.fixture
def owner(owner_engine: Engine) -> Iterator[Connection]:
    """migrator(테이블 소유자) 연결. 테스트가 끝나면 롤백."""
    with owner_engine.connect() as conn:
        trans = conn.begin()
        yield conn
        trans.rollback()


@pytest.fixture
def app(app_engine: Engine) -> Iterator[Connection]:
    """app_user 연결(RLS 적용). 회사 컨텍스트는 테스트가 건다. 끝나면 롤백."""
    with app_engine.connect() as conn:
        trans = conn.begin()
        yield conn
        trans.rollback()


@pytest.fixture
def app_fresh(test_db: str) -> Iterator[Connection]:
    """풀을 거치지 않는 새 app_user 연결. app.current_org가 한 번도 설정된 적 없는 세션을 흉내 낸다."""
    eng = create_engine(_url(APP_USER, APP_PW, test_db), poolclass=NullPool)
    with eng.connect() as conn:
        trans = conn.begin()
        yield conn
        trans.rollback()
    eng.dispose()


def set_org(conn: Connection, org: uuid.UUID | str) -> None:
    conn.execute(text("SELECT set_config('app.current_org', :o, true)"), {"o": str(org)})


@pytest.fixture(scope="session")
def pilot_db(test_db: str, owner_engine: Engine, app_engine: Engine) -> Iterator[str]:
    """템플릿 복제 DB에 pilot 시드를 얹는다(롤백으로 안 되는 테스트용). 템플릿 연결이 없어야 복제된다."""
    name = f"{test_db}_pilot"
    owner_engine.dispose()
    app_engine.dispose()
    _recreate_db(name, template=test_db)
    _run_psql(name, "db/pilot_seed.sql")
    yield name
    admin = _engine(OWNER, OWNER_PW, "postgres").execution_options(isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
    admin.dispose()


@pytest.fixture(scope="session")
def example2_db(test_db: str, owner_engine: Engine, app_engine: Engine) -> Iterator[str]:
    """템플릿 복제 DB에 예시 2(TÜV SÜD) 시드를 얹는다. pilot_db와 같은 방식(ADR-017)."""
    name = f"{test_db}_example2"
    owner_engine.dispose()
    app_engine.dispose()
    _recreate_db(name, template=test_db)
    _run_psql(name, "db/example2_tuvsud_seed.sql")
    yield name
    admin = _engine(OWNER, OWNER_PW, "postgres").execution_options(isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
    admin.dispose()


def make_engine(user: str, db: str) -> Engine:
    return _engine(user, OWNER_PW if user == OWNER else APP_PW, db)
