"""환경 변수 설정. compose가 넘기는 이름과 같다."""

import re
import secrets
from datetime import date
from functools import lru_cache

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore")

    app_env: str = "local"  # local | test | azure
    database_url: str = ""
    db_pool_size: int = 5
    db_max_overflow: int = 5
    auth_mode: str = "dev"  # dev | entra
    demo_notice: bool = False  # DEMO_NOTICE. 참이면 "목업 데이터 · 데모 전용" 띠(사내 설치판)
    auth_signing_key: str = ""  # AUTH_SIGNING_KEY. 비우면 APP_ENV=local에서만 임의 키를 만든다
    session_ttl_minutes: int = 480
    invite_ttl_hours: int = 168
    app_base_url: str = "http://localhost:5173"  # 초대 메일 링크의 기준 주소
    mail_from: str = "no-reply@cert-tracker.local"
    ai_gateway_url: str = ""
    ai_gateway_key: str = ""
    # 클라이언트 쪽 상한. 모델별 타임아웃·폴백은 게이트웨이 설정이 정하므로 그보다 길게 둔다.
    ai_gateway_timeout_s: float = 90.0
    ai_embed_timeout_s: float = 30.0
    ai_embed_batch_size: int = 16
    blob_connection_string: str = ""
    storage_mode: str = "dev"  # dev(Azurite, 연결 문자열) | azure(Blob, 관리 ID) | memory(테스트)
    blob_account_url: str = ""
    blob_container: str = "evidence"
    max_upload_bytes: int = 25 * 1024 * 1024  # 증적 파일 크기 상한
    mail_mode: str = "smtp"  # smtp | acs
    smtp_host: str = "localhost"
    smtp_port: int = 1025
    # MAIL_MODE=acs: Azure Communication Services 엔드포인트(키 없이 관리 ID로 인증)
    acs_endpoint: str = ""
    # 사용자 할당 관리 ID의 client id(Blob·ACS·DB 공통). 비우면 시스템 할당 ID
    azure_client_id: str = ""
    # AUTH_MODE=entra: Entra External ID(CIAM) 토큰 검증. 발급자·JWKS 주소는 비우면 테넌트 값으로
    entra_tenant_id: str = ""
    entra_tenant_subdomain: str = ""
    entra_client_id: str = ""  # 토큰의 aud(SPA 앱 등록의 클라이언트 ID). 쉼표로 여러 개
    entra_issuer: str = ""
    entra_jwks_url: str = ""
    entra_jwks_cache_s: int = 3600
    # DB 인증: password(DATABASE_URL, 로컬) | entra(관리 ID 토큰, 앱 ID는 db_role로 SET ROLE)
    db_auth_mode: str = "password"
    db_host: str = ""
    db_port: int = 5432
    db_name: str = ""
    db_user: str = ""  # Entra 주체 역할 이름(관리 ID 이름). app_user 의 멤버여야 한다
    db_role: str = "app_user"  # 연결 직후 SET ROLE 로 전환할 역할. 앱 권한은 이 역할의 것
    db_sslmode: str = "require"
    # 관측: 로컬은 콘솔 내보내기. 끄려면 OTEL_ENABLED=false (테스트는 기본 꺼짐)
    otel_enabled: bool = True
    otel_service_name: str = "cert-tracker-api"
    # 기한 계산의 "오늘". 비우면 서버 날짜. 평가 시 2026-12-10 고정 (DB의 CURRENT_DATE 금지)
    copilot_today_override: date | None = None
    # 코파일럿 도구 타임아웃(agent/tools.json: 3초, 검색 4초). 재시도는 retryable 오류만 1회
    copilot_tool_timeout_s: float = 3.0
    copilot_search_timeout_s: float = 4.0
    # 도구 스키마 정본(agent/tools.json) 경로. 비우면 이미지의 /app/agent → 저장소 루트의 agent 순
    copilot_tools_path: str = ""
    # 기동 시 도구 등록부(tools.json)를 읽어 보고 실패하면 기동 실패.
    # 코파일럿 없이 API만 띄울 때만 끈다
    copilot_tools_check: bool = True
    # ---- 코파일럿 그래프(M8, agent/agent-copilot-spec.md 6장) ----
    # 모델 별칭(라우터 chat-small, 워커 chat-large)은 코드 상수다(app/copilot/graph.py).
    # 모델을 고르는 설정 필드는 두지 않는다(M6 결정, AC-AI-00-1 테스트)
    # 워커의 추가 도구 호출 상한(gather 뒤), critic 재작성 상한과 재작성 허용 구간(시작 후 초)
    copilot_worker_extra_tool_calls: int = 2
    copilot_max_revisions: int = 2
    copilot_revision_window_s: float = 45.0
    # 스트림 전체 상한(넘으면 error 이벤트)과 keepalive 주석 간격
    copilot_stream_timeout_s: float = 90.0
    copilot_keepalive_s: float = 15.0
    # 라우터 chat-small 분류의 확신도 하한(미만이면 되묻기 1회)
    copilot_router_min_confidence: float = 0.6
    # ---- 프로필별 값(코드 기본값 = 표준 구성, 명세 기준) ----
    # COPILOT_PROFILE: standard | local. 비우면 APP_ENV=local 일 때 local(로컬 CPU 라이트 프로필,
    # ADR-008), 그 밖에는 standard. 아래 값을 환경 변수로 직접 주면 프로필보다 그 값이 우선이다.
    copilot_profile: str = ""
    # 워커 프롬프트(시스템 프롬프트 + gather 결과 + 질문 + 도구 정의)의 근사 토큰 상한
    copilot_prompt_token_budget: int = 4000
    # 워커 출력 토큰 상한
    copilot_max_output_tokens: int = 800
    # gather 결과 목록을 프롬프트에 넣을 때 상위 건수(명세 4장 "목록은 5개까지").
    # 예산을 넘으면 줄인다
    copilot_list_cap: int = 5
    # 기한 목록(list_deadlines)의 상위 건수 — 한 줄 표기. 기한 임박 항목 누락 없음(S1 수용 기준)
    copilot_deadline_cap: int = 10
    # 워커 프롬프트 파일(agent/system_prompt.md).
    # 비우면 이미지의 /app/agent → 저장소 루트의 agent 순
    copilot_system_prompt_path: str = ""
    # 샘플링 고정(결정적 답변): 라우터·워커 모두 temperature 0, 같은 seed. 게이트웨이의 chat 별칭
    # 공급자는 temperature·seed 를 지원 파라미터로 넘긴다(M8 1회차 진단, 사용량 로그의 지원 목록)
    copilot_temperature: float = 0.0
    copilot_seed: int = 7
    # 로컬 CPU 예산용 워커 도구 줄이기: gather 가 이미 부른 조회를 워커 도구에서 빼고, S1 의
    # search_evidence 는 증적·승인 질문에만 준다(표준 구성은 끔)
    copilot_dedupe_worker_tools: bool = False
    # 재작성 때 직전 초안을 워커에게 보여 준다(assistant 메시지 + 고쳐 쓰라는 user 메시지).
    # 표준 구성은 켬, 로컬 라이트 프로필은 끔(CPU 프롬프트 예산). 예산을 넘으면 초안을 뺀다
    copilot_rewrite_with_draft: bool = True
    # 평가 변형 전용(M10 `--no-critic`·`--no-gather`): 건너뛸 단계를 쉼표로(critic, gather).
    # APP_ENV=local|test 에서만 허용한다(그 밖에는 설정 검증 실패). 비우면 기본 동작 그대로
    copilot_eval_skip: str = ""

    @model_validator(mode="after")
    def _check_eval_skip(self) -> "Settings":
        skips = eval_skips(self)
        unknown = skips - EVAL_SKIPPABLE
        if unknown:
            raise ValueError(
                f"COPILOT_EVAL_SKIP 은 {', '.join(sorted(EVAL_SKIPPABLE))} 만: {unknown}"
            )
        if skips and self.app_env not in ("local", "test"):
            raise ValueError("COPILOT_EVAL_SKIP 은 APP_ENV=local 또는 test 에서만 쓸 수 있습니다")
        return self

    @model_validator(mode="after")
    def _apply_copilot_profile(self) -> "Settings":
        """명시하지 않은 프로필 값을 프로필 값으로(로컬은 사람이 .env 를 고치지 않아도 되게)."""
        profile = self.copilot_profile or ("local" if self.app_env == "local" else "standard")
        if profile not in COPILOT_PROFILES:
            raise ValueError(
                f"COPILOT_PROFILE 은 {', '.join(COPILOT_PROFILES)} 중 하나: {profile!r}"
            )
        object.__setattr__(self, "copilot_profile", profile)
        for name, value in COPILOT_PROFILES[profile].items():
            if name not in self.model_fields_set:
                object.__setattr__(self, name, value)
        return self

    @model_validator(mode="before")
    @classmethod
    def _strip_env_comments(cls, data: object) -> object:
        """compose env_file은 `KEY=값  # 주석`의 주석을 떼지 않는다.

        공백 뒤 `#`부터를 주석으로 보고 자른다. 비었거나 주석뿐인 값은 "값 없음"(기본값)이다.
        `#`가 값 중간에 붙은 경우(URL·키)는 보존한다.
        """
        if not isinstance(data, dict):
            return data
        cleaned: dict[str, object] = {}
        for key, value in data.items():
            if isinstance(value, str):
                value = _INLINE_COMMENT.sub("", value.strip()).strip()
                if not value or value.startswith("#"):
                    if key in _NO_DEFAULT_FIELDS:  # 보안 필드는 기본값으로 떨어뜨리지 않는다
                        cleaned[key] = ""
                    continue
            cleaned[key] = value
        return cleaned


# 코파일럿 프로필별 값(명시하지 않은 필드에만 적용).
# standard = 코드 기본값과 같다(명세·GPU 표준 구성),
# local = 로컬 라이트 프로필(ADR-008 실측: CPU 프롬프트 1,500토큰 25~57초, 출력 5~6토큰/초).
# G2 수정 1회차(GPU 실측 근거): 예산 1800→3000, 출력 200→400, 목록 3→5. 게이트웨이 num_ctx 4096
# 안에 (실제 프롬프트 토큰 + 출력 상한)이 들어가는지 스모크의 usage 로 확인했다.
# CPU 전용 PC 에서는 프롬프트·출력이 길어져 한 회차가 크게 느려질 수 있다(90초 상한 주의).
COPILOT_PROFILES: dict[str, dict[str, object]] = {
    "standard": {
        "copilot_prompt_token_budget": 4000,
        "copilot_max_output_tokens": 800,
        "copilot_list_cap": 5,
        "copilot_deadline_cap": 10,
        "copilot_dedupe_worker_tools": False,
        "copilot_rewrite_with_draft": True,
    },
    "local": {
        "copilot_prompt_token_budget": 3000,
        "copilot_max_output_tokens": 400,
        "copilot_list_cap": 5,
        "copilot_deadline_cap": 10,
        "copilot_dedupe_worker_tools": True,
        "copilot_rewrite_with_draft": False,
    },
}

# 설정돼 있는데 비면 기동 검증(ConfigError)으로 실패해야 하는 필드: 기본값이 개발용 로그인을 켠다
_NO_DEFAULT_FIELDS = frozenset({"app_env", "auth_mode"})
_INLINE_COMMENT = re.compile(r"\s+#.*$")


# 평가 변형이 건너뛸 수 있는 그래프 단계(M10). 기본 실행은 아무것도 건너뛰지 않는다
EVAL_SKIPPABLE: frozenset[str] = frozenset({"critic", "gather"})


def eval_skips(settings: Settings) -> frozenset[str]:
    """COPILOT_EVAL_SKIP → 건너뛸 단계 집합(평가 변형 전용, 기본 빈 집합)."""
    return frozenset(p.strip() for p in settings.copilot_eval_skip.split(",") if p.strip())


def server_today(settings: Settings) -> date:
    """서버가 정한 기준일. 라우터가 기한 서비스에 파라미터로 넘긴다."""
    return settings.copilot_today_override or date.today()


class ConfigError(RuntimeError):
    """기동 시 설정 검증 실패."""


MIN_KEY_LENGTH = 32
_GUID = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
_SUBDOMAIN = re.compile(r"^[a-z0-9][a-z0-9-]*$")
_PG_IDENT = re.compile(r"^[a-z_][a-z0-9_$-]{0,62}$")
DEFAULT_MAIL_FROM = "no-reply@cert-tracker.local"
APP_DB_ROLE = "app_user"


def entra_issuer(settings: Settings) -> str:
    """토큰 iss 기대값. 비우면 CIAM 형식 `https://<tenant-id>.ciamlogin.com/<tenant-id>/v2.0`.

    TODO(B3 확인): 이 형식은 Microsoft 문서 기억에 근거한다. 실제 테넌트의 OIDC 발견 문서로 확인하고
    다르면 ENTRA_ISSUER 로 덮어쓴다.
    """
    if settings.entra_issuer:
        return settings.entra_issuer
    tid = settings.entra_tenant_id
    return f"https://{tid}.ciamlogin.com/{tid}/v2.0"


def entra_jwks_url(settings: Settings) -> str:
    """서명 키 주소. 비우면 `https://<subdomain>.ciamlogin.com/<tenant-id>/discovery/v2.0/keys`(미확인)."""
    if settings.entra_jwks_url:
        return settings.entra_jwks_url
    return (
        f"https://{settings.entra_tenant_subdomain}.ciamlogin.com/"
        f"{settings.entra_tenant_id}/discovery/v2.0/keys"
    )


def entra_audiences(settings: Settings) -> list[str]:
    return [a.strip() for a in settings.entra_client_id.split(",") if a.strip()]


def _require(problems: list[str], mode: str, **values: str) -> None:
    missing = [name for name, value in values.items() if not value]
    if missing:
        problems.append(f"{mode} 모드에 필요한 변수가 없습니다: {', '.join(missing)}")


def _validate_entra(settings: Settings, problems: list[str]) -> None:
    _require(
        problems,
        "AUTH_MODE=entra",
        ENTRA_TENANT_ID=settings.entra_tenant_id,
        ENTRA_CLIENT_ID=settings.entra_client_id,
    )
    if not (settings.entra_jwks_url or settings.entra_tenant_subdomain):
        problems.append(
            "AUTH_MODE=entra 모드에 ENTRA_TENANT_SUBDOMAIN 또는 ENTRA_JWKS_URL이 필요합니다"
        )
    if settings.entra_tenant_id and not _GUID.match(settings.entra_tenant_id):
        problems.append("ENTRA_TENANT_ID는 GUID여야 합니다")
    if settings.entra_tenant_subdomain and not _SUBDOMAIN.match(settings.entra_tenant_subdomain):
        problems.append("ENTRA_TENANT_SUBDOMAIN은 영문 소문자·숫자·하이픈만 쓸 수 있습니다")
    if settings.entra_tenant_id and (
        settings.entra_jwks_url or settings.entra_tenant_subdomain
    ):  # 파생 주소 점검(https만: 서명 키를 평문으로 받지 않는다)
        for name, url in (
            ("ENTRA_ISSUER", entra_issuer(settings)),
            ("ENTRA_JWKS_URL", entra_jwks_url(settings)),
        ):
            if not url.startswith("https://"):
                problems.append(f"{name}은 https 주소여야 합니다")
    if settings.entra_jwks_cache_s < 60:
        problems.append("ENTRA_JWKS_CACHE_S는 60 이상이어야 합니다")


def _validate_mail(settings: Settings, problems: list[str]) -> None:
    if settings.mail_mode not in ("smtp", "acs"):
        problems.append(f"MAIL_MODE는 smtp 또는 acs여야 합니다: {settings.mail_mode!r}")
    elif settings.mail_mode == "acs":
        if not settings.acs_endpoint.startswith("https://"):
            problems.append("MAIL_MODE=acs 모드에 https ACS_ENDPOINT가 필요합니다")
        if not settings.mail_from or settings.mail_from == DEFAULT_MAIL_FROM:
            problems.append("MAIL_MODE=acs 모드에는 ACS에서 인증한 도메인의 MAIL_FROM이 필요합니다")


def _validate_storage(settings: Settings, problems: list[str]) -> None:
    mode = settings.storage_mode
    if mode not in ("dev", "azure", "memory"):
        problems.append(f"STORAGE_MODE는 dev|azure|memory여야 합니다: {mode!r}")
    elif mode == "memory" and settings.app_env not in ("local", "test"):
        problems.append("STORAGE_MODE=memory는 APP_ENV가 local 또는 test일 때만 허용됩니다")
    elif mode == "azure":
        if not settings.blob_account_url.startswith("https://"):
            problems.append("STORAGE_MODE=azure 모드에 https BLOB_ACCOUNT_URL이 필요합니다")
        if settings.blob_connection_string:  # 키·연결 문자열은 쓰지 않는다(관리 ID만)
            problems.append("STORAGE_MODE=azure 모드에서는 BLOB_CONNECTION_STRING을 비워야 합니다")


def _validate_db(settings: Settings, problems: list[str]) -> None:
    mode = settings.db_auth_mode
    if mode not in ("password", "entra"):
        problems.append(f"DB_AUTH_MODE는 password 또는 entra여야 합니다: {mode!r}")
    elif mode == "entra":
        _require(
            problems,
            "DB_AUTH_MODE=entra",
            DB_HOST=settings.db_host,
            DB_NAME=settings.db_name,
            DB_USER=settings.db_user,
        )
        if settings.database_url:  # 비밀번호가 든 URL과 섞어 쓰지 않는다
            problems.append("DB_AUTH_MODE=entra 모드에서는 DATABASE_URL을 비워야 합니다")
        for name, value in (("DB_USER", settings.db_user), ("DB_ROLE", settings.db_role)):
            if value and not _PG_IDENT.match(value):
                problems.append(f"{name} 형식이 올바르지 않습니다")
        if settings.db_role != APP_DB_ROLE:  # 허용 목록: 소유자·관리자 역할로 전환하지 못하게
            problems.append(f"DB_ROLE은 {APP_DB_ROLE}만 허용됩니다")
        if settings.db_user in ("migrator", "postgres", APP_DB_ROLE):
            problems.append("DB_USER는 마이그레이션·관리자 계정이나 app_user 자체일 수 없습니다")
        if settings.db_sslmode not in ("require", "verify-ca", "verify-full"):
            problems.append("DB_SSLMODE는 require|verify-ca|verify-full 중 하나여야 합니다")


def resolve_runtime_settings(settings: Settings) -> Settings:
    """기동 시 검증. 서명 키가 없으면 local에서만 임의 키를 만든다(재시작하면 토큰 무효).

    모드별 필수 변수가 빠지면 ConfigError 한 번에 모아서 알린다(값은 메시지에 넣지 않는다).
    """
    if settings.auth_mode not in ("dev", "entra"):
        raise ConfigError(f"AUTH_MODE는 dev 또는 entra여야 합니다: {settings.auth_mode!r}")
    if settings.auth_mode == "dev" and settings.app_env not in ("local", "test"):
        raise ConfigError("AUTH_MODE=dev는 APP_ENV가 local 또는 test일 때만 허용됩니다")
    problems: list[str] = []
    if settings.auth_mode == "entra":
        _validate_entra(settings, problems)
    _validate_mail(settings, problems)
    _validate_storage(settings, problems)
    _validate_db(settings, problems)
    if problems:
        raise ConfigError("; ".join(problems))
    key = settings.auth_signing_key
    if not key:
        # entra 모드의 앱 세션·초대 토큰도 이 키로 서명한다 — 자동 생성하지 않는다
        if settings.app_env != "local" or settings.auth_mode == "entra":
            raise ConfigError(
                "AUTH_SIGNING_KEY가 필요합니다(AUTH_MODE=dev·APP_ENV=local에서만 자동 생성)"
            )
        return settings.model_copy(update={"auth_signing_key": secrets.token_urlsafe(48)})
    if len(key) < MIN_KEY_LENGTH:
        raise ConfigError(f"AUTH_SIGNING_KEY는 {MIN_KEY_LENGTH}자 이상이어야 합니다")
    return settings


@lru_cache
def get_settings() -> Settings:
    return Settings()
