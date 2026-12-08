"""pytest 공통 준비. DB 계정 2개를 나눠 쓴다 (scripts/db_roles.sql).

- 소유자 계정(TEST_MIGRATION_DATABASE_URL): 시험 전 마이그레이션, 권한 SQL 적용, 테이블 비우기, 결과 확인
- 앱 계정(TEST_DATABASE_URL): API 시험(TestClient)이 쓰는 연결. 서버와 같은 권한으로 시험한다

둘 중 하나라도 비어 있으면 DB 시험을 건너뛴다. 시험 DB가 개발 DB와 같으면 데이터를 지우지 않도록 거부한다.
"""

from pathlib import Path

import bcrypt
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.core.database import connect_args_for, get_db, is_local_db_url, normalize_db_url

ALL_TABLES = (
    "issue_history, report_reads, issues, deliveries, reports, consults, uploads, security_events, recipients, users"
)
DB_ROLES_SQL = Path(__file__).resolve().parents[1] / "scripts" / "db_roles.sql"

TEST_PASSWORD = "test-password-1"
# 시험 계정을 빨리 만들기 위한 낮은 비용의 해시(시험 전용)
TEST_PASSWORD_HASH = bcrypt.hashpw(TEST_PASSWORD.encode(), bcrypt.gensalt(rounds=4)).decode()


def _db_name(url: str) -> str:
    u = make_url(url)
    return f"{u.host}:{u.port}/{u.database}"


def _urls() -> tuple[str, str]:
    s = get_settings()
    owner = normalize_db_url(s.test_migration_database_url)
    app_url = normalize_db_url(s.test_database_url)
    if not owner or not app_url:
        return "", ""
    dev = {_db_name(normalize_db_url(u)) for u in (s.database_url, s.migration_database_url) if u}
    if _db_name(owner) in dev or _db_name(app_url) in dev:
        raise RuntimeError("시험 DB가 개발 DB와 같습니다. TEST_DATABASE_URL·TEST_MIGRATION_DATABASE_URL을 확인하십시오.")
    # 시험은 테이블을 매번 비운다. 로컬이 아닌 DB(RDS 등)에서는 시작하지 않는다(2026-12-03)
    if not (is_local_db_url(owner) and is_local_db_url(app_url)):
        raise RuntimeError("시험 DB 주소가 로컬이 아닙니다. pytest는 로컬 PostgreSQL에서만 돌립니다(TEST_DATABASE_URL·TEST_MIGRATION_DATABASE_URL).")
    if _db_name(owner) != _db_name(app_url):
        raise RuntimeError("TEST_DATABASE_URL과 TEST_MIGRATION_DATABASE_URL은 같은 시험 DB를 가리켜야 합니다.")
    return owner, app_url


def alembic_config(url: str) -> Config:
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    return cfg


@pytest.fixture(scope="session")
def db_urls() -> tuple[str, str]:
    owner, app_url = _urls()
    if not owner:
        pytest.skip("TEST_DATABASE_URL·TEST_MIGRATION_DATABASE_URL이 없어 DB 시험을 건너뜁니다.")
    return owner, app_url


@pytest.fixture(scope="session")
def migrated_engine(db_urls):
    """소유자 연결. 시험 DB를 비우고 마이그레이션을 처음부터 적용한 뒤 앱 계정 권한을 다시 준다."""
    owner_url, _ = db_urls
    cfg = alembic_config(owner_url)
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")
    engine = create_engine(owner_url, connect_args=connect_args_for(owner_url))
    with engine.begin() as conn:  # 테이블을 다시 만들면 권한도 사라지므로 다시 적용
        conn.exec_driver_sql(DB_ROLES_SQL.read_text(encoding="utf-8"))
    yield engine
    engine.dispose()


@pytest.fixture(scope="session")
def app_engine(db_urls, migrated_engine):
    """앱 계정 연결(SELECT·INSERT·UPDATE만)."""
    _, app_url = db_urls
    engine = create_engine(app_url, connect_args=connect_args_for(app_url))
    yield engine
    engine.dispose()


@pytest.fixture
def db(migrated_engine):
    """소유자 세션. 시험마다 빈 테이블에서 시작한다. 준비 데이터 넣기와 결과 확인에 쓴다."""
    with migrated_engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {ALL_TABLES} RESTART IDENTITY CASCADE"))
    with Session(migrated_engine, expire_on_commit=False) as session:
        yield session


@pytest.fixture
def client(db, app_engine):
    """API 시험용 클라이언트. 요청은 앱 계정 연결로 처리된다."""
    from app.main import app

    factory = sessionmaker(bind=app_engine, autoflush=False, expire_on_commit=False)

    def _get_db():
        session = factory()
        try:
            yield session
        finally:
            session.close()

    # 백그라운드 작업(보고서 생성)과 정리 작업도 시험 DB의 앱 계정 연결을 쓰게 한다.
    # 바꾸지 않으면 .env의 개발 DB로 연결된다.
    from app.core import database

    previous = database._engine
    database._engine = app_engine
    database.SessionLocal.configure(bind=app_engine)
    app.dependency_overrides[get_db] = _get_db
    try:
        with TestClient(app) as c:
            yield c
    finally:
        app.dependency_overrides.pop(get_db, None)
        database._engine = previous
        database.SessionLocal.configure(bind=previous)


@pytest.fixture(autouse=True)
def outbox(monkeypatch):
    """시험에서는 메일을 실제로 보내지 않는다. 보내려던 메일이 여기에 쌓인다: {to, subject, html, provider}

    outbox.fail_for에 주소를 넣으면 그 주소로 보내는 메일은 실패한다.
    """
    from app.services import mailer

    class Outbox(list):
        def __init__(self):
            super().__init__()
            self.fail_for: set[str] = set()

    box = Outbox()

    def fake_deliver(to, subject, html, provider="console"):
        if to in box.fail_for:
            raise mailer.MailError("메일 서버 오류: 시험용 실패")
        box.append({"to": to, "subject": subject, "html": html, "provider": provider})

    monkeypatch.setattr(mailer, "_deliver", fake_deliver)
    return box


@pytest.fixture
def fake_named_llm(monkeypatch):
    """문장은 mock과 같은 함수로 만들지만 업체 이름은 claude로 남긴다(외부 호출 없음).

    시험용 문장(mock) 보고서는 재전달·재알림이 막히므로(T7-4-10) 일반 보고서의 전달 흐름을 시험하려면
    mock이 아닌 업체 이름으로 만들어야 한다. mock 보고서가 필요한 시험은 llm_provider_order를 mock으로 다시 정한다.
    """
    from app.services import llm_client

    settings = get_settings()
    monkeypatch.setattr(llm_client, "PROVIDERS", {**llm_client.PROVIDERS, "claude": llm_client.PROVIDERS["mock"]})
    monkeypatch.setattr(settings, "anthropic_api_key", "test-value")
    monkeypatch.setattr(settings, "claude_model", "test-value")
    monkeypatch.setattr(settings, "llm_provider_order", "claude")


@pytest.fixture
def world(client, db, monkeypatch, fake_named_llm):
    """작성자·검토자·수신자 계정과 허용 목록, 가짜 LLM(fake_named_llm). 검토·전달 시험이 함께 쓴다."""
    from tests.helpers import RECIPIENTS, make_recipient, make_user

    monkeypatch.setattr(get_settings(), "app_base_url", "https://cs.example.com/")
    w = {
        "uploader": make_user(db, "up@example.com", "uploader", name="작성자"),
        "reviewer": make_user(db, "lead@example.com", "reviewer", name="김팀장"),
        "reviewer2": make_user(db, "lead2@example.com", "reviewer", status="DISABLED"),
    }
    for email, group in RECIPIENTS:
        make_recipient(db, email, group)
        w[email.split("@")[0]] = make_user(db, email, "recipient", group=group)
    return w


@pytest.fixture(autouse=True, scope="session")
def fixed_upload_clock():
    """업로드의 '현재 시각'을 고정한다. 가상 데이터(2026-01-01 ~ 12-27)가 실행 날짜와 상관없이 과거가 되게.

    모듈 범위 픽스처(1년치 적재)보다 먼저 적용되도록 세션 범위로 둔다.
    """
    from datetime import UTC, datetime

    from app.services import upload_parser

    patch = pytest.MonkeyPatch()
    patch.setattr(upload_parser, "_now", lambda: datetime(2027, 1, 1, tzinfo=UTC))
    yield
    patch.undo()


@pytest.fixture(autouse=True)
def no_external_services(monkeypatch):
    """시험은 외부 LLM을 부르지 않는다. .env에 실제 키가 있어도 기본값을 가짜 업체(mock)로 둔다.

    실패 전환을 시험하는 경우에는 그 시험이 업체 함수를 가짜로 바꾼 뒤 순서를 다시 정한다.
    """
    monkeypatch.setattr(get_settings(), "llm_provider_order", "mock")
    monkeypatch.setattr(get_settings(), "mail_provider", "console")
    monkeypatch.setattr(get_settings(), "mail_auth_provider", "")  # 개발 .env에 smtp가 있어도 시험은 보내지 않는다


@pytest.fixture(autouse=True)
def reset_rate_limits():
    """요청 횟수 제한 기록은 프로세스 메모리에 있으므로 시험마다 비운다."""
    from app.core import rate_limit

    rate_limit.reset()
    yield
    rate_limit.reset()


@pytest.fixture(autouse=True)
def mfa_off_by_default(monkeypatch):
    """검토자 2단계 인증은 전용 시험(test_auth_hardening.py)에서만 켠다. 로컬 .env 값에 흔들리지 않게 여기서 정한다."""
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "mfa_reviewer_enabled", False)
    # 작성자 알림 메일도 전용 시험에서만 켠다(다른 시험의 발송함 검사에 섞이지 않게)
    monkeypatch.setattr(get_settings(), "notify_requester_enabled", False)
