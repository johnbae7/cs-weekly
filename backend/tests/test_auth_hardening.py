"""인증 보완: 검토자 2단계 인증(T-07), 로그아웃·비밀번호 변경 시 토큰 무효화(T-04)."""

import re

import pytest
from sqlalchemy import text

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


# ---------------------------------------------------------------- 위협 목록 2026-12-01 수정판 (T-03, T-04, T-37)


def test_withdraw_failures_are_limited(client, db):
    """T-37: 탈취한 토큰으로 탈퇴 비밀번호를 여러 번 넣어 보면 막힌다. 틀리면 400(401이 아님)이고 계정은 그대로다."""
    user = make_user(db, "up@example.com", "uploader")
    headers = auth(user)

    def withdraw(password):
        return client.request("DELETE", "/api/auth/me", json={"password": password}, headers=headers)

    assert withdraw("").status_code == 400  # 비밀번호 없이
    for _ in range(4):
        res = withdraw("wrong-password-1")
        assert res.status_code == 400 and res.json()["code"] == "PASSWORD_MISMATCH"
    blocked = withdraw(TEST_PASSWORD)  # 5번 틀린 뒤에는 맞는 비밀번호도 잠시 받지 않는다
    assert blocked.status_code == 429 and blocked.json()["code"] == "TOO_MANY_REQUESTS"
    assert db.execute(text("SELECT status FROM users WHERE id = :i"), {"i": user.id}).scalar_one() == "ACTIVE"
    reasons = [e["reason"] for e in events(db, "withdraw")]
    assert reasons.count("bad_password") == 5 and reasons[-1] == "rate_limit"


def test_tokens_do_not_come_back_after_reactivation(client, db):
    """T-04: 중지했다가 복구해도 중지 전에 발급된 토큰은 받지 않는다."""
    lead = make_user(db, "lead@example.com", "reviewer")
    user = make_user(db, "up@example.com", "uploader")
    old = auth(user)
    lead_h = auth(lead)

    def set_status(status):
        return client.patch(f"/api/admin/users/{user.id}/status", json={"status": status}, headers=lead_h)

    assert set_status("SUSPENDED").status_code == 200
    assert client.get("/api/reports", headers=old).status_code == 401
    assert set_status("ACTIVE").status_code == 200
    assert client.get("/api/reports", headers=old).status_code == 401  # 예전 토큰은 살아나지 않는다
    fresh = _login(client, "up@example.com").json()["access_token"]
    assert client.get("/api/reports", headers={"Authorization": f"Bearer {fresh}"}).status_code == 200


@pytest.mark.parametrize("status", ["PENDING", "REJECTED", "DISABLED"])
def test_unapproved_accounts_can_only_withdraw_or_log_out(client, db, status):
    """T-03: 열람 승인 전·거절·비활성 계정의 토큰으로는 탈퇴와 로그아웃 말고 아무 보호 API도 부를 수 없다."""
    user = make_user(db, "x@example.com", "uploader" if status == "DISABLED" else None, status=status)
    headers = auth(user)
    for method, path in [
        ("GET", "/api/reports"), ("GET", "/api/issues"), ("GET", "/api/trends"), ("GET", "/api/uploads"),
        ("GET", "/api/compare/options"), ("GET", "/api/recipients"), ("GET", "/api/admin/users"),
    ]:
        res = client.request(method, path, headers=headers)
        assert res.status_code == 403 and res.json()["code"] == "NOT_APPROVED", path
    change = client.post(
        "/api/auth/password", json={"current_password": TEST_PASSWORD, "new_password": NEW_PASSWORD}, headers=headers
    )
    assert change.status_code == 403
    assert client.post("/api/auth/logout", headers=headers).status_code == 204


# ---------------------------------------------------------------- 이름 중복, 역할 변경


def test_signup_refuses_a_name_that_is_already_used(client, db):
    """동명이인이 화면에서 섞이지 않게 같은 이름(띄어쓰기·대소문자 무시)은 받지 않는다. 삭제된 계정의 이름은 다시 쓸 수 있다."""
    lead = make_user(db, "lead@example.com", "reviewer", name="팀장")
    old = make_user(db, "old@example.com", "uploader", name="홍길동")

    def signup(name, email):
        return client.post("/api/auth/signup", json={"name": name, "email": email, "password": "blue-harbor-27"})

    res = signup("홍 길동", "a@example.com")
    assert res.status_code == 409 and res.json()["code"] == "NAME_EXISTS" and "소속" in res.json()["message"]
    assert signup("홍길동(CS팀)", "a@example.com").status_code == 201
    assert client.patch(f"/api/admin/users/{old.id}/status", json={"status": "DELETED"}, headers=auth(lead)).status_code == 200
    assert signup("홍길동", "b@example.com").status_code == 201


def test_reviewer_can_change_role_and_group_after_approval(client, db):
    lead = make_user(db, "lead@example.com", "reviewer", name="팀장")
    user = make_user(db, "who@example.com", "recipient", group="cs", name="사용자")
    db.execute(text("INSERT INTO recipients (recipient_group, name, email) VALUES ('cs', '사용자', 'who@example.com')"))
    db.commit()
    lead_h, user_h = auth(lead), auth(user)

    def change(target, **body):
        return client.patch(f"/api/admin/users/{target.id}/role", json=body, headers=lead_h)

    assert client.get("/api/uploads", headers=user_h).status_code == 403  # 수신자는 업로드 화면을 쓸 수 없다
    res = change(user, role="uploader")
    assert res.status_code == 200 and res.json() == {"id": user.id, "role": "uploader", "recipient_group": None, "status": "ACTIVE"}
    assert client.get("/api/uploads", headers=user_h).status_code == 200  # 같은 토큰으로 바로 적용된다
    assert db.execute(text("SELECT active FROM recipients WHERE email = 'who@example.com'")).scalar_one() is False

    assert change(user, role="recipient").status_code == 400  # 수신자는 그룹이 필요하다
    assert change(user, role="recipient", recipient_group="ops").json()["recipient_group"] == "ops"
    assert db.execute(text("SELECT recipient_group FROM recipients WHERE email = 'who@example.com'")).scalar_one() == "ops"
    assert events(db, "user_role")[-1]["reason"] == "uploader/-->recipient/ops"

    # 권한: 검토자만. 마지막 검토자는 다른 역할로 바꿀 수 없다. 활성 계정만 바꾼다
    assert client.patch(f"/api/admin/users/{lead.id}/role", json={"role": "reviewer"}, headers=user_h).status_code == 403
    last = change(lead, role="uploader")
    assert last.status_code == 409 and last.json()["code"] == "LAST_REVIEWER"
    pending = make_user(db, "p@example.com", None, status="PENDING", name="대기")
    assert change(pending, role="uploader").status_code == 409
    assert change(user, role="admin").status_code == 400


def test_recipient_list_follows_approval_and_role(client, db, outbox):
    """수신자로 승인하면 수신자 목록에 자동으로 들어가고, 역할·그룹·소속을 바꾸면 목록도 따라간다."""
    lead = make_user(db, "lead@example.com", "reviewer", name="팀장")
    new = make_user(db, "new@example.com", None, status="PENDING", name="새수신자")
    # 예전에 같은 주소가 목록에 있다가 꺼진 경우(이전 계정 삭제)에도 다시 켜진다
    db.execute(text("INSERT INTO recipients (recipient_group, name, email, active) VALUES ('ops', '예전', 'new@example.com', false)"))
    db.commit()
    lead_h = auth(lead)

    def row():
        return db.execute(text("SELECT recipient_group, name, active FROM recipients WHERE email = 'new@example.com'")).one()

    body = {"role": "recipient", "recipient_group": "cs"}
    assert client.post(f"/api/admin/users/{new.id}/approve", json=body, headers=lead_h).status_code == 200
    assert tuple(row()) == ("cs", "새수신자", True)

    res = client.patch(
        f"/api/admin/users/{new.id}/role", json={"role": "recipient", "recipient_group": "exec", "department": " 경영지원 "},
        headers=lead_h,
    )
    assert res.status_code == 200 and tuple(row()) == ("exec", "새수신자", True)
    listed = {u["email"]: u for u in client.get("/api/admin/users", headers=lead_h).json()["items"]}
    assert listed["new@example.com"]["department"] == "경영지원"

    assert client.patch(f"/api/admin/users/{new.id}/role", json={"role": "uploader"}, headers=lead_h).status_code == 200
    assert row().active is False
    listed = {u["email"]: u for u in client.get("/api/admin/users", headers=lead_h).json()["items"]}
    assert listed["new@example.com"]["department"] == "경영지원"  # department를 보내지 않으면 그대로다

    other = make_user(db, "p2@example.com", None, status="PENDING", name="작성자후보")
    assert client.post(f"/api/admin/users/{other.id}/approve", json={"role": "uploader"}, headers=lead_h).status_code == 200
    assert db.execute(text("SELECT count(*) FROM recipients WHERE email = 'p2@example.com'")).scalar_one() == 0


def test_recipient_sync_respects_allowed_domains(client, db, monkeypatch):
    monkeypatch.setattr(get_settings(), "mail_allowed_domains", "example.com")
    lead = make_user(db, "lead@example.com", "reviewer", name="팀장")
    outside = make_user(db, "who@other.test", None, status="PENDING", name="외부")
    body = {"role": "recipient", "recipient_group": "cs"}
    assert client.post(f"/api/admin/users/{outside.id}/approve", json=body, headers=auth(lead)).status_code == 200
    assert db.execute(text("SELECT count(*) FROM recipients WHERE email = 'who@other.test'")).scalar_one() == 0


def test_deleted_accounts_are_hidden_from_the_default_list(client, db):
    """삭제된 계정은 평소 목록에 나오지 않고 status=DELETED로만 본다. 행은 남는다(기록이 가리킨다)."""
    lead = make_user(db, "lead@example.com", "reviewer", name="팀장")
    gone = make_user(db, "gone@example.com", "uploader", name="떠난사람")
    lead_h = auth(lead)
    assert client.patch(f"/api/admin/users/{gone.id}/status", json={"status": "DELETED"}, headers=lead_h).status_code == 200
    assert [u["id"] for u in client.get("/api/admin/users", headers=lead_h).json()["items"]] == [lead.id]
    deleted = client.get("/api/admin/users?status=DELETED", headers=lead_h).json()["items"]
    assert [u["id"] for u in deleted] == [gone.id] and deleted[0]["name"] is None
    assert db.execute(text("SELECT count(*) FROM users")).scalar_one() == 2


def test_reviewer_can_clear_deleted_accounts_from_the_list(client, db):
    """삭제된 계정은 '목록에서 지우기'를 하면 어느 목록에도 나오지 않는다. 행과 기록은 남는다."""
    lead = make_user(db, "lead@example.com", "reviewer", name="팀장")
    gone = make_user(db, "gone@example.com", "uploader", name="떠난사람")
    alive = make_user(db, "stay@example.com", "uploader", name="남은사람")
    lead_h = auth(lead)
    assert client.delete(f"/api/admin/users/{alive.id}", headers=lead_h).status_code == 409  # 삭제된 계정만
    assert client.patch(f"/api/admin/users/{gone.id}/status", json={"status": "DELETED"}, headers=lead_h).status_code == 200
    assert client.delete(f"/api/admin/users/{gone.id}", headers=auth(alive)).status_code == 403  # 검토자만
    assert client.delete(f"/api/admin/users/{gone.id}", headers=lead_h).status_code == 204
    assert client.get("/api/admin/users?status=DELETED", headers=lead_h).json()["items"] == []
    assert client.delete(f"/api/admin/users/{gone.id}", headers=lead_h).status_code == 409  # 두 번은 안 된다
    assert client.delete("/api/admin/users/9999", headers=lead_h).status_code == 404
    assert db.execute(text("SELECT count(*) FROM users")).scalar_one() == 3  # 행은 그대로다
    assert events(db, "user_purge")[-1]["target"] == f"user:{gone.id}"
