"""테스트 공용 도구. 서명 키는 테스트 전용 값이다(실제 비밀 아님)."""

from app.config import Settings

TEST_SIGNING_KEY = "test-only-signing-key-0123456789-abcdef"


def make_settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "app_env": "test",
        "otel_enabled": False,
        "storage_mode": "memory",
        "auth_signing_key": TEST_SIGNING_KEY,
    }
    values.update(overrides)
    return Settings(**values)  # type: ignore[arg-type]
