import pytest

from app.config import ConfigError, Settings, resolve_runtime_settings
from app.main import create_app
from tests.helpers import TEST_SIGNING_KEY

ENTRA = {
    "entra_tenant_id": "11111111-2222-3333-4444-555555555555",
    "entra_tenant_subdomain": "contoso",
    "entra_client_id": "client-1",
}


def test_settings_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "azure")
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://u@h/db")
    monkeypatch.setenv("AUTH_MODE", "entra")
    monkeypatch.setenv("AI_GATEWAY_URL", "http://gw:4000/v1")
    monkeypatch.setenv("MAIL_MODE", "acs")
    monkeypatch.setenv("SMTP_PORT", "2525")
    s = Settings()
    assert s.app_env == "azure"
    assert s.database_url == "postgresql+psycopg://u@h/db"
    assert s.auth_mode == "entra"
    assert s.ai_gateway_url == "http://gw:4000/v1"
    assert s.mail_mode == "acs"
    assert s.smtp_port == 2525


def test_settings_defaults_and_otel_switch(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("APP_ENV", "AUTH_MODE", "MAIL_MODE", "SMTP_PORT", "OTEL_ENABLED"):
        monkeypatch.delenv(name, raising=False)
    s = Settings()
    assert (s.app_env, s.auth_mode, s.mail_mode, s.smtp_port) == (
        "local",
        "dev",
        "smtp",
        1025,
    )
    assert s.otel_enabled is True
    monkeypatch.setenv("OTEL_ENABLED", "false")
    assert Settings().otel_enabled is False


def test_local_without_key_generates_random_key() -> None:
    a = resolve_runtime_settings(Settings(app_env="local", auth_signing_key=""))
    b = resolve_runtime_settings(Settings(app_env="local", auth_signing_key=""))
    assert len(a.auth_signing_key) >= 32 and a.auth_signing_key != b.auth_signing_key


@pytest.mark.parametrize("env", ["test", "azure"])
def test_missing_key_outside_local_fails_startup(env: str) -> None:
    with pytest.raises(ConfigError):
        create_app(
            Settings(app_env=env, auth_mode="entra", auth_signing_key="", otel_enabled=False)
        )


def test_dev_auth_only_in_local_or_test() -> None:
    with pytest.raises(ConfigError):
        resolve_runtime_settings(
            Settings(app_env="azure", auth_mode="dev", auth_signing_key=TEST_SIGNING_KEY)
        )
    resolve_runtime_settings(
        Settings(app_env="test", auth_mode="dev", auth_signing_key=TEST_SIGNING_KEY)
    )
    resolve_runtime_settings(
        Settings(app_env="azure", auth_mode="entra", auth_signing_key=TEST_SIGNING_KEY, **ENTRA)
    )


def test_short_key_rejected() -> None:
    with pytest.raises(ConfigError):
        resolve_runtime_settings(Settings(app_env="local", auth_signing_key="short"))


def test_env_inline_comments_and_blank_values(monkeypatch: pytest.MonkeyPatch) -> None:
    from datetime import date

    for name in ("COPILOT_TODAY_OVERRIDE", "OTEL_ENABLED", "SMTP_PORT", "DATABASE_URL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("COPILOT_TODAY_OVERRIDE", "# 평가 시 2026-12-10 고정")
    assert Settings().copilot_today_override is None
    monkeypatch.setenv("COPILOT_TODAY_OVERRIDE", "2026-12-10  # 고정")
    assert Settings().copilot_today_override == date(2026, 12, 10)
    for blank in ("", "   "):
        monkeypatch.setenv("COPILOT_TODAY_OVERRIDE", blank)
        assert Settings().copilot_today_override is None
    monkeypatch.setenv("OTEL_ENABLED", "   # 주석만")
    monkeypatch.setenv("SMTP_PORT", "# 주석만")
    s = Settings()
    assert s.otel_enabled is True and s.smtp_port == 1025
    monkeypatch.setenv("SMTP_PORT", "2525 # 포트")
    assert Settings().smtp_port == 2525
    url = "postgresql+psycopg://u:p#w@h/db#frag"
    monkeypatch.setenv("DATABASE_URL", url)
    assert Settings().database_url == url
    monkeypatch.setenv("DATABASE_URL", url + "   # 설명")
    assert Settings().database_url == url


def test_comment_only_signing_key_counts_as_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AUTH_SIGNING_KEY", "# 비우면 임의 키")
    monkeypatch.setenv("APP_ENV", "local")
    assert len(resolve_runtime_settings(Settings()).auth_signing_key) >= 32
    monkeypatch.setenv("APP_ENV", "azure")
    monkeypatch.setenv("AUTH_MODE", "entra")
    with pytest.raises(ConfigError):
        resolve_runtime_settings(Settings())


def test_security_fields_never_fall_back_to_default_when_blank(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("AUTH_SIGNING_KEY", TEST_SIGNING_KEY)
    monkeypatch.setenv("APP_ENV", "   # azure")
    monkeypatch.setenv("AUTH_MODE", "")
    with pytest.raises(ConfigError):
        resolve_runtime_settings(Settings())
    monkeypatch.setenv("APP_ENV", "local")
    with pytest.raises(ConfigError):  # 빈 AUTH_MODE는 dev로 떨어지지 않는다
        resolve_runtime_settings(Settings())
    monkeypatch.setenv("AUTH_MODE", "entra")
    monkeypatch.setenv("ENTRA_TENANT_ID", ENTRA["entra_tenant_id"])
    monkeypatch.setenv("ENTRA_TENANT_SUBDOMAIN", "contoso  # 테넌트")
    monkeypatch.setenv("ENTRA_CLIENT_ID", "client-1")
    monkeypatch.setenv("APP_ENV", "azure  # 운영")
    s = resolve_runtime_settings(Settings())
    assert (s.app_env, s.auth_mode) == ("azure", "entra")
    monkeypatch.delenv("APP_ENV")
    monkeypatch.delenv("AUTH_MODE")
    s = Settings()  # 변수가 아예 없으면 기존 기본값
    assert (s.app_env, s.auth_mode) == ("local", "dev")
