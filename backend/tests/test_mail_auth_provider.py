"""인증 메일만 따로 보내는 설정 MAIL_AUTH_PROVIDER (2026-12-03).

개발 서버는 보고서·알림 메일을 console로 두고, 검토자 2단계 인증 코드와 비밀번호 재설정 링크만 smtp로 받을 수 있다.
비어 있으면 MAIL_PROVIDER를 따르므로 배포(둘 다 smtp)에는 영향이 없다.
"""

import pytest

from app.core.config import get_settings
from app.services import accounts, mailer, mfa
from tests.conftest import TEST_PASSWORD
from tests.helpers import make_user
from tests.test_review import _approve, _make


@pytest.fixture
def warnings_of(monkeypatch):
    """모듈 logger의 warning 호출을 모은다(alembic 로깅 설정이 logger를 끌 수 있어 caplog 대신 쓴다)."""

    def spy(module):
        calls: list[str] = []
        monkeypatch.setattr(module.logger, "warning", lambda msg, *args, **kw: calls.append(msg % args))
        return calls

    return spy


@pytest.fixture
def dev_mail(monkeypatch):
    """개발 서버 설정: 보고서·알림은 console, 인증 메일만 smtp."""
    monkeypatch.setattr(get_settings(), "mail_provider", "console")
    monkeypatch.setattr(get_settings(), "mail_auth_provider", "smtp")


@pytest.mark.parametrize(
    "mail, auth_mail, expected_normal, expected_auth",
    [
        ("console", "", "console", "console"),  # 비면 MAIL_PROVIDER를 따른다
        ("smtp", "", "smtp", "smtp"),  # 배포: 지금과 같다
        ("console", "smtp", "console", "smtp"),  # 개발 서버: 인증 메일만 실제 발송
        ("smtp", " SMTP ", "smtp", "smtp"),
        ("smtp", "console", "smtp", "console"),
    ],
)
def test_provider_for(monkeypatch, mail, auth_mail, expected_normal, expected_auth):
    monkeypatch.setattr(get_settings(), "mail_provider", mail)
    monkeypatch.setattr(get_settings(), "mail_auth_provider", auth_mail)
    assert mailer.provider_for() == expected_normal
    assert mailer.provider_for(auth=True) == expected_auth


def test_mfa_code_goes_by_auth_provider_and_is_not_logged(client, db, outbox, dev_mail, monkeypatch, warnings_of):
    monkeypatch.setattr(get_settings(), "mfa_reviewer_enabled", True)
    logged = warnings_of(mfa)
    make_user(db, "lead@example.com", "reviewer")
    res = client.post("/api/auth/login", json={"email": "lead@example.com", "password": TEST_PASSWORD})
    assert res.status_code == 200 and res.json()["mfa_required"] is True
    assert outbox[-1]["to"] == "lead@example.com" and outbox[-1]["provider"] == "smtp"
    assert logged == []  # 실제로 보내는 설정이면 코드를 로그에 남기지 않는다


def test_mfa_code_is_logged_only_when_auth_mail_is_console(client, db, outbox, monkeypatch, warnings_of):
    monkeypatch.setattr(get_settings(), "mfa_reviewer_enabled", True)
    logged = warnings_of(mfa)
    make_user(db, "lead@example.com", "reviewer")
    client.post("/api/auth/login", json={"email": "lead@example.com", "password": TEST_PASSWORD})
    assert outbox[-1]["provider"] == "console"
    assert len(logged) == 1 and "2단계 인증 코드" in logged[0]


def test_password_reset_goes_by_auth_provider(client, db, outbox, dev_mail, warnings_of):
    logged = warnings_of(accounts)
    make_user(db, "up@example.com", "uploader")
    assert client.post("/api/auth/password/forgot", json={"email": "up@example.com"}).status_code == 202
    assert outbox[-1]["provider"] == "smtp" and logged == []


def test_report_and_notice_mails_still_follow_mail_provider(client, db, world, outbox, dev_mail):
    _make(client, world)
    _approve(client, world["reviewer"])
    assert outbox, "게시·검토 요청 메일이 있어야 한다"
    assert {m["provider"] for m in outbox} == {"console"}
