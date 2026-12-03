"""scripts/apply_roles.py: psql 없이 db_roles.sql 적용(B-11 A안). 소유자 계정만, 로컬이 아니면 --allow-remote, 여러 번 실행해도 같음."""

import secrets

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


def _can_connect_as_app(app_url: str, password: str) -> bool:
    url = make_url(app_url).set(password=password).render_as_string(hide_password=False)
    engine = create_engine(url, connect_args=connect_args_for(url))
    try:
        with engine.connect() as conn:
            return conn.execute(text("SELECT current_user")).scalar_one() == "cs_app"
    finally:
        engine.dispose()


def test_scram_verifier_format_has_no_plain_password():
    password = secrets.token_urlsafe(32)
    verifier = apply_roles.scram_sha256_verifier(password)
    assert verifier.startswith("SCRAM-SHA-256$4096:")
    assert password not in verifier
    salt_part, keys = verifier.split("$", 2)[1:]
    assert len(keys.split(":")) == 2
    # 같은 비밀번호라도 salt가 무작위라 값이 달라진다
    assert apply_roles.scram_sha256_verifier(password) != verifier
    assert salt_part.startswith("4096:")


def test_password_env_sets_password_without_printing_it(db_urls, migrated_engine, monkeypatch, capsys):
    """32자 이상 무작위 비밀번호로 바꾸고, 출력에 없는지·새 비밀번호로 접속되는지 본 뒤 원래 비밀번호로 되돌린다.
    (CI 비밀번호 "ci"처럼 짧은 값은 출력 속 다른 낱말에 우연히 들어 있을 수 있어 무작위 긴 값으로 시험한다)"""
    owner_url, app_url = db_urls
    original = make_url(app_url).password
    if not original:
        pytest.skip("시험 앱 계정 주소에 비밀번호가 없어(peer·trust 인증) 건너뜁니다.")
    new_password = secrets.token_urlsafe(32)  # 43자
    assert len(new_password) >= 32
    monkeypatch.setattr(get_settings(), "migration_database_url", owner_url)
    monkeypatch.setenv("CS_APP_PASSWORD_FOR_TEST", new_password)
    try:
        assert apply_roles.main(["--password-env", "CS_APP_PASSWORD_FOR_TEST"]) == 0
        out = capsys.readouterr()
        assert new_password not in out.out + out.err  # (가) 출력에 비밀번호가 없다
        assert "SCRAM-SHA-256" not in out.out + out.err  # 만든 값도 출력하지 않는다
        assert _can_connect_as_app(app_url, new_password)  # (나) 새 비밀번호로 접속된다
    finally:
        apply_roles.apply_roles(owner_url, original)  # (다) 원래 시험용 비밀번호로 되돌린다
    assert _can_connect_as_app(app_url, original)


def test_runner_without_privilege_gets_clear_error_and_nothing_changes(db_urls, migrated_engine, monkeypatch, capsys):
    """cs_app 비밀번호를 바꿀 권한이 없는 계정으로 실행하면 이해되는 오류로 멈추고, 연결 문자열·비밀번호는 출력하지 않는다."""
    owner_url, app_url = db_urls
    role = "cs_apply_noperm_test"
    role_password = secrets.token_urlsafe(32)
    new_password = secrets.token_urlsafe(32)
    with migrated_engine.begin() as conn:
        conn.exec_driver_sql(f"DROP ROLE IF EXISTS {role}")
        conn.exec_driver_sql(f"CREATE ROLE {role} LOGIN NOCREATEROLE PASSWORD '{role_password}'")
        # 표 권한은 넘겨줄 수 있게 해서 GRANT 단계는 지나가고, 비밀번호 변경(ALTER ROLE)에서 막히게 한다
        conn.exec_driver_sql(f"GRANT USAGE ON SCHEMA public TO {role} WITH GRANT OPTION")
        conn.exec_driver_sql(f"GRANT ALL ON ALL TABLES IN SCHEMA public TO {role} WITH GRANT OPTION")
        conn.exec_driver_sql(f"GRANT ALL ON ALL SEQUENCES IN SCHEMA public TO {role} WITH GRANT OPTION")
    noperm_url = make_url(owner_url).set(username=role, password=role_password).render_as_string(hide_password=False)
    monkeypatch.setattr(get_settings(), "migration_database_url", noperm_url)
    monkeypatch.setenv("CS_APP_PASSWORD_FOR_TEST", new_password)
    try:
        assert apply_roles.main(["--password-env", "CS_APP_PASSWORD_FOR_TEST"]) == 1
        out = capsys.readouterr()
        printed = out.out + out.err
        assert "(42501)" in out.err and "role" in out.err  # 'permission denied to alter role'
        assert "CREATEROLE" in out.err and "아무것도 바뀌지 않았습니다" in out.err
        for secret in (role_password, new_password, noperm_url, "SCRAM-SHA-256$"):
            assert secret not in printed
    finally:
        with migrated_engine.begin() as conn:
            conn.exec_driver_sql(f"DROP OWNED BY {role}")  # 이 계정이 준 권한·받은 권한을 지운다
            conn.exec_driver_sql(f"DROP ROLE IF EXISTS {role}")
        apply_roles.apply_roles(owner_url)  # cs_app 권한을 원래대로(소유자가 준 것만) 다시 맞춘다
    original = make_url(app_url).password
    if original:
        assert _can_connect_as_app(app_url, original)  # cs_app 비밀번호는 그대로다
