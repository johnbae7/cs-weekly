"""인증 보완: 검토자 2단계 인증(T-07), 로그아웃·비밀번호 변경 시 토큰 무효화(T-04)."""

import re

import pytest

from app.core.config import get_settings
from tests.conftest import TEST_PASSWORD
from tests.helpers import auth, events, make_user

NEW_PASSWORD = "green-harbor-48"


def _login(client, email, password=TEST_PASSWORD):
    return client.post("/api/auth/login", json={"email": email, "password": password})


@pytest.fixture
def mfa_on(monkeypatch):
    monkeypatch.setattr(get_settings(), "mfa_reviewer_enabled", True)


def _code(outbox) -> str:
    return re.search(r">(\d{6})<", outbox[-1]["html"]).group(1)


# ---------------------------------------------------------------- 2단계 인증


def test_reviewer_needs_the_mailed_code(client, db, outbox, mfa_on):
    lead = make_user(db, "lead@example.com", "reviewer")
    first = _login(client, "lead@example.com")
    body = first.json()
    assert first.status_code == 200 and body["mfa_required"] is True and "access_token" not in body
    assert body["sent_to"] == "le***@example.com" and body["expires_in"] == 300
    assert outbox[-1]["to"] == "lead@example.com" and "인증 코드" in outbox[-1]["subject"]

    done = client.post("/api/auth/login/verify", json={"ticket": body["ticket"], "code": _code(outbox)})
    assert done.status_code == 200 and done.json()["user"]["role"] == "reviewer"
    headers = {"Authorization": f"Bearer {done.json()['access_token']}"}
    assert client.get("/api/admin/users", headers=headers).status_code == 200
    # 같은 ticket과 코드는 다시 쓸 수 없다
    again = client.post("/api/auth/login/verify", json={"ticket": body["ticket"], "code": _code(outbox)})
    assert again.status_code == 401 and again.json()["code"] == "MFA_FAILED"
    assert [e["result"] for e in events(db, "mfa_verify")] == ["allowed", "blocked"]
    assert lead.id == done.json()["user"]["id"]


def test_wrong_code_is_refused_and_attempts_are_limited(client, db, outbox, mfa_on, monkeypatch):
    monkeypatch.setattr(get_settings(), "mfa_max_attempts", 3)
    make_user(db, "lead@example.com", "reviewer")
    ticket = _login(client, "lead@example.com").json()["ticket"]
    right = _code(outbox)
    wrong = "000000" if right != "000000" else "111111"
    for _ in range(3):
        res = client.post("/api/auth/login/verify", json={"ticket": ticket, "code": wrong})
        assert res.status_code == 401 and res.json()["code"] == "MFA_FAILED"
    # 횟수를 다 쓰면 맞는 코드도 받지 않는다(다시 로그인해 새 코드를 받아야 한다)
    assert client.post("/api/auth/login/verify", json={"ticket": ticket, "code": right}).status_code == 401
    assert client.post("/api/auth/login/verify", json={"ticket": "not-a-ticket", "code": right}).status_code == 401
    assert client.post("/api/auth/login/verify", json={"ticket": ticket, "code": "12345"}).status_code == 400


def test_code_cannot_be_read_from_the_ticket(client, db, outbox, mfa_on):
    make_user(db, "lead@example.com", "reviewer")
    ticket = _login(client, "lead@example.com").json()["ticket"]
    import base64
    import json

    payload = ticket.split(".")[1]
    claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    assert _code(outbox) not in json.dumps(claims) and set(claims) >= {"jti", "mac", "exp"}


def test_other_roles_and_wrong_passwords_skip_the_second_step(client, db, outbox, mfa_on):
    make_user(db, "up@example.com", "uploader")
    make_user(db, "lead@example.com", "reviewer")
    make_user(db, "off@example.com", "reviewer", status="DISABLED")
    assert "access_token" in _login(client, "up@example.com").json()
    assert "access_token" in _login(client, "off@example.com").json()  # 비활성 검토자는 어차피 아무것도 못 한다
    assert _login(client, "lead@example.com", "wrong-password-1").status_code == 401
    assert outbox == []  # 비밀번호가 틀리면 코드를 보내지 않는다


def test_mail_failure_does_not_log_the_reviewer_in(client, db, outbox, mfa_on):
    make_user(db, "lead@example.com", "reviewer")
    outbox.fail_for = {"lead@example.com"}
    res = _login(client, "lead@example.com")
    assert res.status_code == 503 and res.json()["code"] == "MFA_MAIL_FAILED" and "access_token" not in res.text


# ---------------------------------------------------------------- 로그아웃·비밀번호 변경


def test_logout_revokes_issued_tokens(client, db):
    make_user(db, "up@example.com", "uploader")
    token = _login(client, "up@example.com").json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    assert client.get("/api/reports", headers=headers).status_code == 200
    assert client.post("/api/auth/logout", headers=headers).status_code == 204
    assert client.get("/api/reports", headers=headers).status_code == 401  # 로그아웃한 토큰은 받지 않는다
    assert events(db, "auth")[-1]["reason"] == "token_revoked"
    again = _login(client, "up@example.com").json()["access_token"]  # 바로 다시 로그인하면 새 토큰은 된다
    assert client.get("/api/reports", headers={"Authorization": f"Bearer {again}"}).status_code == 200
    assert client.post("/api/auth/logout").status_code == 401


def test_password_change_revokes_old_tokens_and_returns_a_new_one(client, db):
    user = make_user(db, "up@example.com", "uploader")
    old = auth(user)
    res = client.post(
        "/api/auth/password", json={"current_password": TEST_PASSWORD, "new_password": NEW_PASSWORD}, headers=old
    )
    assert res.status_code == 200
    new = {"Authorization": f"Bearer {res.json()['access_token']}"}
    assert client.get("/api/reports", headers=old).status_code == 401
    assert client.get("/api/reports", headers=new).status_code == 200
    assert _login(client, "up@example.com").status_code == 401  # 예전 비밀번호
    assert _login(client, "up@example.com", NEW_PASSWORD).status_code == 200
    assert events(db, "password_change")[-1]["result"] == "allowed"


def test_password_change_checks_current_password_and_policy(client, db):
    user = make_user(db, "up@example.com", "uploader")
    headers = auth(user)

    def change(current, new):
        return client.post("/api/auth/password", json={"current_password": current, "new_password": new}, headers=headers)

    wrong = change("wrong-password-1", NEW_PASSWORD)
    assert wrong.status_code == 400 and wrong.json()["code"] == "PASSWORD_MISMATCH"
    assert change(TEST_PASSWORD, "short").status_code == 400
    assert change(TEST_PASSWORD, TEST_PASSWORD).status_code == 400  # 같은 비밀번호
    assert client.get("/api/reports", headers=headers).status_code == 200  # 실패하면 토큰은 그대로다
    assert client.post("/api/auth/password", json={"current_password": "a", "new_password": NEW_PASSWORD}).status_code == 401
