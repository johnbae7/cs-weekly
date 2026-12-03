"""scripts/apply_roles.py: psql 없이 db_roles.sql 적용(B-11 A안). 소유자 계정만, 로컬이 아니면 --allow-remote, 여러 번 실행해도 같음."""

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from app.core.config import get_settings
from app.core.database import connect_args_for
from scripts import apply_roles

REMOTE = "postgresql://owner:pw@db.example.com:5432/cs_weekly"

EXPECTED = {
    **{t: ["INSERT", "SELECT", "UPDATE"] for t in
       ["consults", "deliveries", "issues", "recipients", "report_reads", "reports", "uploads", "users"]},
    "issue_history": ["INSERT", "SELECT"],
    "security_events": ["INSERT"],
}


@pytest.fixture
def must_not_connect(monkeypatch):
    def _boom(*args, **kwargs):
        raise AssertionError("DB에 접속하면 안 된다")

    monkeypatch.setattr(apply_roles, "apply_roles", _boom)


def test_refuses_remote_db_without_flag(monkeypatch, must_not_connect, capsys):
    monkeypatch.setattr(get_settings(), "migration_database_url", REMOTE)
    assert apply_roles.main([]) == 1
    err = capsys.readouterr().err
    assert "--allow-remote" in err
    assert "pw@" not in err  # 연결 문자열(비밀번호)을 출력하지 않는다


def test_requires_owner_url_and_does_not_fall_back_to_app_url(monkeypatch, must_not_connect, capsys):
    monkeypatch.setattr(get_settings(), "migration_database_url", "")
    monkeypatch.setattr(get_settings(), "database_url", "postgresql://cs_app:pw@localhost/cs_weekly")
    assert apply_roles.main([]) == 1
    assert "MIGRATION_DATABASE_URL" in capsys.readouterr().err


def test_empty_password_env_stops_before_connecting(monkeypatch, must_not_connect):
    monkeypatch.setattr(get_settings(), "migration_database_url", "postgresql://owner@localhost/cs_weekly_test")
    monkeypatch.delenv("CS_APP_PASSWORD_FOR_TEST", raising=False)
    assert apply_roles.main(["--password-env", "CS_APP_PASSWORD_FOR_TEST"]) == 1


def test_apply_twice_gives_same_grants(db_urls, migrated_engine, monkeypatch, capsys):
    owner_url, _ = db_urls
    monkeypatch.setattr(get_settings(), "migration_database_url", owner_url)
    first = apply_roles.apply_roles(owner_url)
    assert apply_roles.main([]) == 0
    second = apply_roles.apply_roles(owner_url)
    assert first == second == EXPECTED
    out = capsys.readouterr().out
    assert "표 10개" in out and "비밀번호는 바꾸지 않았습니다" in out


def test_password_env_sets_password_without_printing_it(db_urls, migrated_engine, monkeypatch, capsys):
    """시험 DB 앱 계정의 비밀번호를 지금 값 그대로 다시 정한다(다른 시험의 앱 연결이 깨지지 않게)."""
    owner_url, app_url = db_urls
    password = make_url(app_url).password
    if not password:
        pytest.skip("시험 앱 계정 주소에 비밀번호가 없어(peer·trust 인증) 건너뜁니다.")
    monkeypatch.setattr(get_settings(), "migration_database_url", owner_url)
    monkeypatch.setenv("CS_APP_PASSWORD_FOR_TEST", password)
    assert apply_roles.main(["--password-env", "CS_APP_PASSWORD_FOR_TEST"]) == 0
    out = capsys.readouterr()
    assert password not in out.out + out.err
    engine = create_engine(app_url, connect_args=connect_args_for(app_url))
    try:
        with engine.connect() as conn:
            assert conn.execute(text("SELECT current_user")).scalar_one() == "cs_app"
    finally:
        engine.dispose()
