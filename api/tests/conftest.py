import os

from tests.helpers import TEST_SIGNING_KEY, make_settings

# app 모듈을 import하기 전에 설정한다: 테스트에서는 관측을 끄고, 서명 키는 테스트 전용 값을 쓴다.
os.environ["APP_ENV"] = "test"
os.environ["OTEL_ENABLED"] = "false"
os.environ["AUTH_SIGNING_KEY"] = TEST_SIGNING_KEY

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import create_app  # noqa: E402


@pytest.fixture(autouse=True)
def _record_ac(request: pytest.FixtureRequest) -> None:
    """@pytest.mark.ac("ID")를 junit 속성으로 남겨 lab.sh가 AC별 결과를 만든다."""
    for marker in request.node.iter_markers("ac"):
        request.node.user_properties.append(("ac", marker.args[0]))


@pytest.fixture
def client() -> TestClient:
    app = create_app(make_settings())
    return TestClient(app, raise_server_exceptions=False)
