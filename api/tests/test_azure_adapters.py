"""Azure 모드 계약 테스트(B3): 실제 Azure 없이 SDK를 가짜로 바꿔 우리 쪽 약속만 검증한다.

검증하는 것: 어떤 설정으로 어떤 SDK 호출을 하는가(관리 ID, 키·연결 문자열 없음), 실패를 어떻게 바꾸는가,
기동 시 필수 변수 검증. 실제 서비스가 이 호출을 받아들이는지는 Azure에서만 확인된다.
"""

from typing import Any

import pytest

from app.adapters.mail import AcsMailer, MailError, build_mailer
from app.adapters.storage import (
    AzureBlobStorage,
    BlobNotFound,
    StorageError,
    build_storage,
)
from app.config import ConfigError, Settings, resolve_runtime_settings
from tests.helpers import TEST_SIGNING_KEY

CRED = object()  # 가짜 TokenCredential
TENANT = "11111111-2222-3333-4444-555555555555"


# ---------------- 설정 검증(기동 실패 메시지) ----------------


def azure_settings(**kw: object) -> Settings:
    values: dict[str, object] = {
        "app_env": "azure",
        "auth_mode": "entra",
        "auth_signing_key": TEST_SIGNING_KEY,
        "entra_tenant_id": TENANT,
        "entra_tenant_subdomain": "contoso",
        "entra_client_id": "client-1",
        "mail_mode": "acs",
        "acs_endpoint": "https://acs-x.korea.communication.azure.com",
        "mail_from": "donotreply@mail.example.com",
        "storage_mode": "azure",
        "blob_account_url": "https://stx.blob.core.windows.net",
        "db_auth_mode": "entra",
        "db_host": "pg-x.postgres.database.azure.com",
        "db_name": "tracker",
        "db_user": "id-api-x",
    }
    values.update(kw)
    return Settings(**values)  # type: ignore[arg-type]


def test_full_azure_configuration_is_accepted() -> None:
    s = resolve_runtime_settings(azure_settings())
    assert (s.auth_mode, s.mail_mode, s.storage_mode, s.db_auth_mode) == (
        "entra",
        "acs",
        "azure",
        "entra",
    )


@pytest.mark.parametrize(
    ("override", "expected"),
    [
        ({"entra_tenant_id": ""}, "ENTRA_TENANT_ID"),
        ({"entra_client_id": ""}, "ENTRA_CLIENT_ID"),
        ({"entra_tenant_subdomain": ""}, "ENTRA_TENANT_SUBDOMAIN"),
        ({"entra_tenant_id": "not-a-guid"}, "GUID"),
        ({"entra_issuer": "http://x/v2.0"}, "ENTRA_ISSUER"),
        ({"entra_jwks_url": "http://x/keys"}, "ENTRA_JWKS_URL"),
        ({"auth_signing_key": ""}, "AUTH_SIGNING_KEY"),
        ({"acs_endpoint": ""}, "ACS_ENDPOINT"),
        ({"mail_from": "no-reply@cert-tracker.local"}, "MAIL_FROM"),
        ({"mail_mode": "sendgrid"}, "MAIL_MODE"),
        ({"blob_account_url": ""}, "BLOB_ACCOUNT_URL"),
        ({"blob_connection_string": "UseDevelopmentStorage=true"}, "BLOB_CONNECTION_STRING"),
        ({"storage_mode": "s3"}, "STORAGE_MODE"),
        ({"storage_mode": "memory"}, "STORAGE_MODE=memory"),
        ({"db_host": ""}, "DB_HOST"),
        ({"db_name": ""}, "DB_NAME"),
        ({"db_user": ""}, "DB_USER"),
        ({"database_url": "postgresql+psycopg://u:pw@h/db"}, "DATABASE_URL"),
        ({"db_role": "migrator"}, "DB_ROLE"),
        ({"db_role": "postgres"}, "DB_ROLE"),
        ({"db_role": "some_owner"}, "DB_ROLE"),
        ({"db_user": "app_user"}, "DB_USER"),
        ({"db_user": "migrator"}, "마이그레이션"),
        ({"db_role": 'x"; y'}, "DB_ROLE"),
        ({"db_sslmode": "disable"}, "DB_SSLMODE"),
        ({"db_auth_mode": "kerberos"}, "DB_AUTH_MODE"),
    ],
)
def test_startup_fails_with_missing_or_unsafe_settings(
    override: dict[str, object], expected: str
) -> None:
    with pytest.raises(ConfigError) as exc:
        resolve_runtime_settings(azure_settings(**override))
    assert expected in str(exc.value)


def test_missing_variables_are_listed_together_without_values() -> None:
    with pytest.raises(ConfigError) as exc:
        resolve_runtime_settings(
            azure_settings(entra_tenant_id="", acs_endpoint="", db_host="", db_user="")
        )
    msg = str(exc.value)
    for name in ("ENTRA_TENANT_ID", "ACS_ENDPOINT", "DB_HOST", "DB_USER"):
        assert name in msg
    assert TEST_SIGNING_KEY not in msg


def test_dev_defaults_still_start_without_azure_settings() -> None:
    s = resolve_runtime_settings(
        Settings(app_env="local", auth_signing_key=TEST_SIGNING_KEY, otel_enabled=False)
    )
    assert (s.auth_mode, s.mail_mode, s.storage_mode, s.db_auth_mode) == (
        "dev",
        "smtp",
        "dev",
        "password",
    )


def test_entra_never_generates_signing_key_even_locally() -> None:
    with pytest.raises(ConfigError):
        resolve_runtime_settings(azure_settings(app_env="local", auth_signing_key=""))


# ---------------- 메일: ACS ----------------


class FakePoller:
    def __init__(self, result: Any) -> None:
        self._result = result

    def result(self, timeout: float | None = None) -> Any:
        if isinstance(self._result, Exception):
            raise self._result
        return self._result


class FakeEmailClient:
    instances: list["FakeEmailClient"] = []
    outcome: Any = {"id": "op-1", "status": "Succeeded"}

    def __init__(self, endpoint: str, credential: Any, **kwargs: Any) -> None:
        self.endpoint, self.credential, self.kwargs = endpoint, credential, kwargs
        self.messages: list[dict[str, Any]] = []
        FakeEmailClient.instances.append(self)

    def begin_send(self, message: dict[str, Any]) -> FakePoller:
        self.messages.append(message)
        return FakePoller(FakeEmailClient.outcome)


@pytest.fixture
def fake_email(monkeypatch: pytest.MonkeyPatch) -> type[FakeEmailClient]:
    import azure.communication.email as mod

    FakeEmailClient.instances = []
    FakeEmailClient.outcome = {"id": "op-1", "status": "Succeeded"}
    monkeypatch.setattr(mod, "EmailClient", FakeEmailClient)
    return FakeEmailClient


def test_acs_sends_plain_text_with_managed_identity(fake_email: type[FakeEmailClient]) -> None:
    mailer = build_mailer(azure_settings(), CRED)
    assert isinstance(mailer, AcsMailer)
    mailer.send("new@demo.example", "제목", "본문 링크")
    (client,) = fake_email.instances
    assert client.endpoint == "https://acs-x.korea.communication.azure.com"
    assert client.credential is CRED  # 키가 아니라 TokenCredential
    assert client.messages == [
        {
            "senderAddress": "donotreply@mail.example.com",
            "recipients": {"to": [{"address": "new@demo.example"}]},
            "content": {"subject": "제목", "plainText": "본문 링크"},
        }
    ]
    mailer.send("b@demo.example", "s", "b")
    assert len(fake_email.instances) == 1  # 클라이언트는 재사용


@pytest.mark.parametrize(
    "outcome",
    [{"id": "op", "status": "Failed"}, {"id": "op", "status": "Canceled"}, None, RuntimeError("x")],
)
def test_acs_failures_become_mail_error_without_address(
    fake_email: type[FakeEmailClient], outcome: Any
) -> None:
    fake_email.outcome = outcome
    mailer = AcsMailer("https://acs", "a@b.example", CRED)
    with pytest.raises(MailError) as exc:
        mailer.send("private@demo.example", "s", "b")
    assert "private@demo.example" not in str(exc.value) and exc.value.__cause__ is None


def test_acs_client_gets_transport_timeouts(fake_email: type[FakeEmailClient]) -> None:
    fake_email.outcome = {"id": "op", "status": "Succeeded"}
    AcsMailer("https://acs", "a@b.example", CRED, timeout_s=12).send("x@demo.example", "s", "b")
    kwargs = fake_email.instances[-1].kwargs
    assert kwargs["connection_timeout"] == 12 and kwargs["read_timeout"] == 12


def test_acs_poller_timeout_is_logged_as_unconfirmed_without_address(
    fake_email: type[FakeEmailClient], caplog: pytest.LogCaptureFixture
) -> None:
    fake_email.outcome = TimeoutError("timed out private@demo.example")
    with caplog.at_level("WARNING", logger="app.adapters.mail"):
        with pytest.raises(MailError):
            AcsMailer("https://acs", "a@b.example", CRED).send("private@demo.example", "s", "b")
    logged = " ".join(r.getMessage() for r in caplog.records)
    assert "확인하지 못했" in logged and "private@demo.example" not in logged


def test_acs_client_creation_failure_is_mail_error(monkeypatch: pytest.MonkeyPatch) -> None:
    import azure.communication.email as mod

    def boom(*a: Any, **k: Any) -> None:
        raise ValueError("bad endpoint private@demo.example")

    monkeypatch.setattr(mod, "EmailClient", boom)
    with pytest.raises(MailError) as exc:
        AcsMailer("https://acs", "a@b.example", CRED).send("private@demo.example", "s", "b")
    assert "private@demo.example" not in str(exc.value)


def test_managed_identity_credential_uses_client_id(monkeypatch: pytest.MonkeyPatch) -> None:
    import azure.identity as ident

    from app.adapters.azure_identity import managed_identity_credential

    seen: list[Any] = []
    monkeypatch.setattr(ident, "ManagedIdentityCredential", lambda **kw: seen.append(kw) or kw)
    managed_identity_credential(azure_settings(azure_client_id="uami-client"))
    managed_identity_credential(azure_settings(azure_client_id=""))
    assert seen == [{"client_id": "uami-client"}, {"client_id": None}]


# ---------------- 저장소: Blob 관리 ID ----------------


class FakeProps:
    class content_settings:  # noqa: N801
        content_type = "application/pdf"


class FakeStream:
    properties = FakeProps()

    def readall(self) -> bytes:
        return b"data"


class FakeContainer:
    def __init__(self) -> None:
        self.created = False
        self.uploads: list[tuple[str, bytes, bool]] = []
        self.deleted: list[str] = []
        self.missing = False

    def create_container(self) -> None:
        self.created = True

    def upload_blob(self, path: str, data: bytes, overwrite: bool, content_settings: Any) -> None:
        self.uploads.append((path, data, overwrite))

    def download_blob(self, path: str) -> FakeStream:
        if self.missing:
            from azure.core.exceptions import ResourceNotFoundError

            raise ResourceNotFoundError("nf")
        return FakeStream()

    def delete_blob(self, path: str) -> None:
        self.deleted.append(path)


class FakeService:
    container = FakeContainer()
    args: tuple[Any, ...] = ()

    def __init__(self, account_url: str, credential: Any = None) -> None:
        FakeService.args = (account_url, credential)

    @classmethod
    def from_connection_string(cls, conn: str) -> "FakeService":
        raise AssertionError("azure 모드는 연결 문자열을 쓰지 않는다")

    def get_container_client(self, name: str) -> FakeContainer:
        FakeService.args += (name,)
        return FakeService.container


@pytest.fixture
def fake_blob(monkeypatch: pytest.MonkeyPatch) -> type[FakeService]:
    import azure.storage.blob as mod

    FakeService.container = FakeContainer()
    monkeypatch.setattr(mod, "BlobServiceClient", FakeService)
    return FakeService


def test_blob_azure_mode_uses_account_url_and_credential_only(fake_blob: type[FakeService]) -> None:
    storage = build_storage(azure_settings(), CRED)
    assert isinstance(storage, AzureBlobStorage)
    storage.put("org/evidence/x/v1-a", b"data", "application/pdf")
    assert fake_blob.args == ("https://stx.blob.core.windows.net", CRED, "evidence")
    assert fake_blob.container.uploads == [("org/evidence/x/v1-a", b"data", False)]  # 덮어쓰기 금지
    assert fake_blob.container.created is False  # 컨테이너는 인프라가 만든다(앱 ID는 데이터 권한만)
    blob = storage.get("org/evidence/x/v1-a")
    assert (blob.data, blob.content_type) == (b"data", "application/pdf")
    storage.delete("org/evidence/x/v1-a")
    assert fake_blob.container.deleted == ["org/evidence/x/v1-a"]


def test_blob_azure_mode_errors(fake_blob: type[FakeService]) -> None:
    storage = build_storage(azure_settings(), CRED)
    fake_blob.container.missing = True
    with pytest.raises(BlobNotFound):
        storage.get("p")
    # 설정 없이 만든 azure 저장소는 첫 사용에서 안전하게 실패
    with pytest.raises(StorageError):
        AzureBlobStorage(account_url="", credential=None).put("p", b"", "x/y")


def test_blob_dev_mode_still_uses_connection_string(monkeypatch: pytest.MonkeyPatch) -> None:
    import azure.storage.blob as mod

    seen: list[str] = []

    class Dev:
        @classmethod
        def from_connection_string(cls, conn: str) -> "Dev":
            seen.append(conn)
            return cls()

        def get_container_client(self, name: str) -> FakeContainer:
            return FakeContainer()

    monkeypatch.setattr(mod, "BlobServiceClient", Dev)
    s = Settings(storage_mode="dev", blob_connection_string="UseDevelopmentStorage=true")
    build_storage(s).put("p", b"x", "a/b")
    assert seen == ["UseDevelopmentStorage=true"]
