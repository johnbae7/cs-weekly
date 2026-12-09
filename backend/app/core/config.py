"""환경 변수 읽기. 변수 목록·기본값·확정 여부는 docs/prd.md 3장, .env.example과 같아야 합니다.

잠정값(인프라·보안이 확정하기 전 값)은 모두 여기서 읽고, 코드에 직접 쓰지 않습니다.
"""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", "../.env"), extra="ignore")

    # 업무 API 접두사 (/health, /health/ready, /metrics에는 붙지 않음). 잠정(협의 1)
    api_prefix: str = "/api"

    # DB 계정 2개 (scripts/db_roles.sql)
    # - database_url: 앱 계정(SELECT·INSERT·UPDATE만). 서버 실행에 쓴다
    # - migration_database_url: 소유자 계정. 마이그레이션·시드에만 쓴다. 비면 database_url을 쓴다
    database_url: str = ""
    migration_database_url: str = ""
    # pytest 전용(시험 DB). 비면 DB가 필요한 테스트를 건너뜀
    test_database_url: str = ""
    test_migration_database_url: str = ""
    jwt_secret: str = ""  # 비어 있거나 changeme이면 앱 시작 실패 (check_required_secrets)
    jwt_expire_minutes: int = 480  # 잠정(협의 5)
    # 새로고침용 세션 쿠키 서명 키(협의 38). 비어 있으면 JWT_SECRET을 쓴다. 따로 두면 쿠키만 한꺼번에 무효로 할 수 있다
    session_secret: str = ""

    # 비밀번호 규칙·로그인 시도 제한 (잠정: 협의 16·35, 보안 확정 전). 규칙 내용은 core/password_policy.py
    password_min_length: int = 10
    login_max_failures: int = 5  # 연속 실패가 이 횟수에 이르면 계정을 잠근다. 0이면 잠그지 않는다
    login_lock_minutes: int = 15

    # 요청 횟수 제한 (위협 목록 T-05, T-20, T-23, T-35. 잠정). 0이면 끈다. 세는 방법은 core/rate_limit.py
    rate_limit_login_per_minute: int = 30  # 같은 IP의 로그인 시도(사무실처럼 여러 사람이 한 IP를 쓰는 경우를 감안)
    rate_limit_signup_per_hour: int = 5  # 같은 IP의 가입 요청
    generation_max_concurrent_per_user: int = 2  # 한 작성자가 동시에 생성 중일 수 있는 보고서 수
    generation_max_per_hour: int = 20  # 한 작성자의 시간당 생성 요청
    remind_min_interval_seconds: int = 600  # 같은 보고서의 재알림·재전달 최소 간격
    # 게시가 끊긴 보고서 복구(2026-12-08, T7-4-6): 게시 시각(published_at)이 이 분보다 오래됐는데 아직 게시 중
    # (APPROVED·AUTO_APPROVED)이면 재전달(API-10)로 이어서 보낼 수 있다. 판정은 services/delivery.py
    redeliver_stale_minutes: int = 10

    # 검토자 2단계 인증(T-07): 검토자가 비밀번호로 로그인하면 계정 이메일로 6자리 코드를 보내 한 번 더 확인한다
    mfa_reviewer_enabled: bool = True
    mfa_code_minutes: int = 5
    mfa_max_attempts: int = 5

    # 비밀번호 찾기: 메일로 보내는 재설정 링크의 유효 시간(분)
    password_reset_minutes: int = 30
    # 작성자에게 처리 결과(게시·반려·생성 실패)를 메일로 알린다
    notify_requester_enabled: bool = True

    # 운영에서는 false로 두어 Swagger(/docs, /redoc, /openapi.json)를 닫는다 (T-27)
    api_docs_enabled: bool = True

    # LLM 실패 전환 (AD-1): 쉼표로 구분한 순서. 앞 업체 실패 시 다음 업체. 로컬은 mock 가능
    llm_provider_order: str = "claude,gemini"  # Groq는 순서에서 뺐다(2026-12-03 팀장 결정, 코드는 유지). 다시 쓰려면 순서에 groq를 넣는다
    claude_model: str = ""
    gemini_model: str = ""
    groq_model: str = ""
    anthropic_api_key: str = ""
    gemini_api_key: str = ""
    groq_api_key: str = ""
    llm_timeout: int = 60
    llm_max_rows: int = 400  # LLM에 보내는 상담 행 수 상한(제안). 넘으면 접수 순서대로 고르게 뽑는다

    # Google 로그인(OAuth 2.0 / OpenID Connect). 클라이언트 ID·비밀값이 비어 있으면 기능이 꺼진다
    # Google Cloud 콘솔에 등록할 리디렉션 URI: {APP_BASE_URL}/api/auth/google/callback
    google_client_id: str = ""
    google_client_secret: str = ""
    google_allowed_domains: str = ""  # 허용할 이메일 도메인(쉼표 구분). 비면 모든 Google 계정

    # 메일: smtp(Gmail SMTP) 또는 console(로컬, 보내지 않고 수신자 수만 로그)
    mail_provider: str = "smtp"
    # 인증 메일(검토자 2단계 인증 코드, 비밀번호 재설정 링크)만 따로 정하는 방식. 비면 MAIL_PROVIDER를 따른다.
    # 개발 서버에서 보고서·알림 메일은 console로 두고 인증 코드만 실제로 받을 때 smtp로 둔다(2026-12-03)
    mail_auth_provider: str = ""
    mail_from: str = ""
    smtp_user: str = ""
    smtp_password: str = ""
    # 수신자 허용 목록에 넣을 수 있는 이메일 도메인(쉼표 구분). 비면 제한 없음 (T-21)
    mail_allowed_domains: str = ""

    app_base_url: str = "http://localhost:5173"  # 메일 링크 주소 (Q-9)

    # 업로드 제한 (잠정)
    upload_max_bytes: int = 5 * 1024 * 1024
    upload_max_rows: int = 5000

    # 끊긴 보고서 정리 (AD-2, docs/contract.md 9절). 잠정(협의 22)
    generation_max_seconds: int = 300
    generation_sweep_seconds: int = 60

    # 판정 기준 (Q-6, Q-15, Q-16)
    r2_min_count: int = 5
    r3_increase_rate: float = 30
    r3_min_count: int = 10
    risk_score_threshold: int = 80  # 코드 수식 위험도 기준값(잠정, Q-15). docs/prd.md 7.3.1
    auto_publish_enabled: bool = True

    # 이슈 담당 부서 (시트에 대응표 없음, 제안). 기본 부서와 '상품·문의유형:부서' 예외 목록
    issue_department_default: str = "ops"
    issue_department_overrides: str = ""  # 예: "결제:cs,기타:cs"

    # 원본 행 조회(API-03)의 개인정보 표시. 잠정, 보안 담당 협의(2026-12-02 기본값 false로 변경).
    # false면 고객명·전화·이메일·주소·주문번호를 가리고, 문의내용·처리내용은 AI에 보낼 때와 같은 정규식으로 가린다
    # 상담 원본의 개인정보 보관 기간(일). 0이면 정리하지 않는다. scripts/purge_pii.py가 이 기간이 지난 행을 정리한다(0009)
    pii_retention_days: int = 0
    show_pii_in_raw_rows: bool = False

    # seed.py 테스트 계정 공통 비밀번호 (로컬·개발 전용)
    seed_password: str = ""

    @property
    def owner_database_url(self) -> str:
        """마이그레이션·시드에 쓰는 연결 문자열(소유자 계정)."""
        return self.migration_database_url or self.database_url

    @property
    def google_enabled(self) -> bool:
        return bool(self.google_client_id.strip() and self.google_client_secret.strip())

    @property
    def session_signing_key(self) -> str:
        return self.session_secret.strip() or self.jwt_secret

    @property
    def llm_providers(self) -> list[str]:
        return [p.strip() for p in self.llm_provider_order.split(",") if p.strip()]


# 배포 때 Secret 주입이 빠졌는지 시작 시점에 바로 알기 위한 검사
WEAK_SECRETS = {"", "changeme"}


def check_required_secrets(settings: "Settings") -> None:
    if settings.jwt_secret.strip() in WEAK_SECRETS:
        raise RuntimeError("JWT_SECRET이 비어 있거나 기본값(changeme)입니다. 임의의 긴 문자열로 설정하십시오.")


@lru_cache
def get_settings() -> Settings:
    return Settings()
