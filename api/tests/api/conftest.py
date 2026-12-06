"""API 통합 테스트 인프라: 실제 PostgreSQL(app_user, RLS 적용) + 롤백 격리.

tests/db 의 conftest 픽스처(test_db·app_engine·app)를 재사용한다. 앱의 org_session 커밋은 바깥 트랜잭션 안의
세이브포인트가 되어 테스트가 끝나면 모두 롤백된다.
"""

from collections.abc import Callable, Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, Engine
from sqlalchemy.orm import sessionmaker

from app.adapters.auth import DevAuthAdapter
from app.config import Settings
from app.db.session import SessionFactory, get_session_factory
from app.deps import get_mailer
from app.main import create_app
from tests.db.conftest import app, make_engine, test_db  # noqa: F401
from tests.helpers import make_settings


@pytest.fixture(scope="package")
def app_engine(test_db: str) -> Iterator[Engine]:  # noqa: F811
    """tests/api 전용 app_user 엔진. 패키지가 끝나면 닫아야 tests/db 의 템플릿 복제가 막히지 않는다."""
    engine = make_engine("app_user", test_db)
    yield engine
    engine.dispose()


class FakeMailer:
    def __init__(self) -> None:
        self.sent: list[tuple[str, str, str]] = []

    def send(self, to: str, subject: str, body: str) -> None:
        self.sent.append((to, subject, body))


@pytest.fixture
def factory(app: Connection) -> SessionFactory:  # noqa: F811
    return sessionmaker(app, join_transaction_mode="create_savepoint", expire_on_commit=False)


@pytest.fixture
def mailer() -> FakeMailer:
    return FakeMailer()


@pytest.fixture
def make_client(factory: SessionFactory, mailer: FakeMailer) -> Callable[..., TestClient]:
    def build(settings: Settings | None = None) -> TestClient:
        application = create_app(settings or make_settings())
        application.dependency_overrides[get_session_factory] = lambda: factory
        application.dependency_overrides[get_mailer] = lambda: mailer
        return TestClient(application, raise_server_exceptions=False)

    return build


@pytest.fixture
def api(make_client: Callable[..., TestClient]) -> TestClient:
    return make_client()


@pytest.fixture
def login(api: TestClient) -> Callable[[str], dict[str, str]]:
    """시드 구성원으로 dev-login 해서 Authorization 헤더를 돌려준다."""

    def do(email: str) -> dict[str, str]:
        res = api.post("/api/v1/auth/dev-login", json={"email": email})
        assert res.status_code == 200, res.text
        return {"Authorization": f"Bearer {res.json()['access_token']}"}

    return do


@pytest.fixture
def login_platform(api: TestClient) -> Callable[[str], dict[str, str]]:
    def do(email: str) -> dict[str, str]:
        res = api.post("/api/v1/auth/dev-login/platform", json={"email": email})
        assert res.status_code == 200, res.text
        return {"Authorization": f"Bearer {res.json()['access_token']}"}

    return do


def dev_adapter(**kw: int) -> DevAuthAdapter:
    from datetime import timedelta

    from tests.helpers import TEST_SIGNING_KEY

    return DevAuthAdapter(
        TEST_SIGNING_KEY,
        timedelta(minutes=kw.get("minutes", 60)),
        timedelta(hours=kw.get("invite_hours", 24)),
    )
