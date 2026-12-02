"""2단계: 계정·권한 (docs/prd.md 4장, 12.1 계정). API 요청은 앱 DB 계정으로 처리된다."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text

from app.core.security import create_access_token
from app.services.accounts import LOGIN_FAILED_MESSAGE
from tests.conftest import TEST_PASSWORD
from tests.helpers import auth, events, make_recipient, make_user, status_of

SIGNUP = {"name": "새사용자", "email": "new@example.com", "password": "blue-harbor-27", "department": "CS팀"}


def _login(client, email, password=TEST_PASSWORD):
    return client.post("/api/auth/login", json={"email": email, "password": password})


# ---------------------------------------------------------------- 가입 (API-17)


def test_signup_then_login_is_pending(client, db):
    res = client.post("/api/auth/signup", json=SIGNUP)
    assert res.status_code == 201
    assert res.json() == {"id": 1, "status": "PENDING"}
    stored = db.execute(text("SELECT password_hash, role FROM users WHERE id = 1")).one()
    assert stored.password_hash != SIGNUP["password"] and stored.password_hash.startswith("$2")
    assert stored.role is None

    res = _login(client, "new@example.com", SIGNUP["password"])
    assert res.status_code == 200
    body = res.json()
    assert body["token_type"] == "bearer" and body["access_token"]
    assert body["user"] == {"id": 1, "name": "새사용자", "role": None, "recipient_group": None, "status": "PENDING"}


def test_signup_ignores_role_and_logs_event(client, db):
    """A4-5: role=reviewer를 넣어 가입해도 역할이 없다."""
    res = client.post("/api/auth/signup", json={**SIGNUP, "role": "reviewer", "recipient_group": "exec"})
    assert res.status_code == 201 and res.json()["status"] == "PENDING"
    row = db.execute(text("SELECT role, recipient_group, status FROM users")).one()
    assert tuple(row) == (None, None, "PENDING")
    ev = events(db, "signup_role_ignored")
    assert len(ev) == 1 and ev[0]["result"] == "blocked"


def test_signup_duplicate_email_is_409_case_insensitive(client, db):
    """T-05: 이메일 중복은 409로 알린다(받아들이는 위험). 계정은 하나만 있고 기존 비밀번호는 그대로다. 시도는 기록한다."""
    assert client.post("/api/auth/signup", json=SIGNUP).status_code == 201
    res = client.post("/api/auth/signup", json={**SIGNUP, "email": "NEW@Example.com", "password": "other-harbor-55"})
    assert res.status_code == 409 and res.json()["code"] == "EMAIL_EXISTS"
    assert db.execute(text("SELECT count(*) FROM users")).scalar_one() == 1
    assert _login(client, "new@example.com", SIGNUP["password"]).status_code == 200
    assert _login(client, "new@example.com", "other-harbor-55").status_code == 401
    assert events(db, "signup")[-1]["reason"] == "duplicate_email"


@pytest.mark.parametrize(
    "patch",
    [{"email": "not-an-email"}, {"password": "short"}, {"password": "가" * 30}, {"name": "  "}, {"email": None}],
)
def test_signup_validation_is_400_without_echoing_input(client, patch):
    res = client.post("/api/auth/signup", json={**SIGNUP, **patch})
    assert res.status_code == 400
    assert res.json()["code"] == "VALIDATION_ERROR"
    assert "short" not in res.text and "가가가" not in res.text


# ---------------------------------------------------------------- 로그인 (API-01)


def test_login_failures_share_one_response(client, db):
    make_user(db, "ok@example.com", "uploader")
    make_user(db, "suspended@example.com", "uploader", status="SUSPENDED")
    make_user(db, "deleted@example.com", "uploader", status="DELETED")
    responses = [
        _login(client, "ok@example.com", "wrong-password"),
        _login(client, "suspended@example.com"),
        _login(client, "deleted@example.com"),
        _login(client, "nobody@example.com"),
    ]
    for res in responses:
        assert res.status_code == 401
        assert res.json() == {"code": "LOGIN_FAILED", "message": LOGIN_FAILED_MESSAGE}
    blocked = [e for e in events(db, "login") if e["result"] == "blocked"]
    assert [e["reason"] for e in blocked] == [
        "bad_password", "account_suspended", "account_deleted", "unknown_account",
    ]


@pytest.mark.parametrize("status", ["PENDING", "REJECTED", "DISABLED", "ACTIVE"])
def test_login_allowed_unless_suspended_or_deleted(client, db, status):
    make_user(db, "u@example.com", "uploader" if status != "PENDING" else None, status=status)
    res = _login(client, "U@example.com")  # 이메일 대소문자 무시
    assert res.status_code == 200 and res.json()["user"]["status"] == status


# ---------------------------------------------------------------- 권한 검사 순서


def test_no_token_and_bad_token_are_401(client, db):
    assert client.get("/api/admin/users").status_code == 401
    res = client.get("/api/admin/users", headers={"Authorization": "Bearer not-a-token"})
    assert res.status_code == 401 and res.json()["code"] == "UNAUTHORIZED"
    assert [e["reason"] for e in events(db, "auth")] == ["no_token", "bad_token"]


def test_expired_token_is_401(client, db):
    user = make_user(db, "r@example.com", "reviewer")
    old = create_access_token(user.id, now=datetime.now(UTC) - timedelta(days=2))
    assert client.get("/api/admin/users", headers={"Authorization": f"Bearer {old}"}).status_code == 401


@pytest.mark.parametrize("status", ["PENDING", "REJECTED", "DISABLED"])
def test_unapproved_account_gets_403_on_protected_api(client, db, status):
    """통제 1: 열람 승인 전·거절·비활성 계정은 탈퇴 외 보호 대상 API가 403."""
    user = make_user(db, "u@example.com", "reviewer" if status == "DISABLED" else None, status=status)
    res = client.get("/api/admin/users", headers=auth(user))
    assert res.status_code == 403 and res.json()["code"] == "NOT_APPROVED"
    ev = events(db, "user_list")
    assert len(ev) == 1 and ev[0]["result"] == "blocked" and ev[0]["user_id"] == user.id


@pytest.mark.parametrize("role,group", [("uploader", None), ("recipient", "cs")])
def test_non_reviewer_gets_403_and_event(client, db, role, group):
    user = make_user(db, "u@example.com", role, group=group)
    target = make_user(db, "p@example.com", status="PENDING")
    calls = [
        client.get("/api/admin/users", headers=auth(user)),
        client.post(f"/api/admin/users/{target.id}/approve", json={"role": "uploader"}, headers=auth(user)),
        client.post(f"/api/admin/users/{target.id}/reject", headers=auth(user)),
        client.patch(f"/api/admin/users/{target.id}/status", json={"status": "SUSPENDED"}, headers=auth(user)),
        client.post("/api/admin/users/9999/approve", json={"role": "uploader"}, headers=auth(user)),  # 404가 아니라 403
    ]
    assert [r.status_code for r in calls] == [403] * 5
    blocked = [e for e in events(db) if e["result"] == "blocked"]
    assert len(blocked) == 5 and {e["reason"] for e in blocked} == {"role"}
    assert status_of(db, target.id) == "PENDING"


def test_denied_request_increments_metric(client, db):
    user = make_user(db, "u@example.com", "uploader")

    def count():
        for line in client.get("/metrics").text.splitlines():
            if line.startswith('cs_security_events_total{action="user_list",result="blocked"}'):
                return float(line.split()[-1])
        return 0.0

    before = count()
    client.get("/api/admin/users", headers=auth(user))
    assert count() == before + 1


# ---------------------------------------------------------------- 열람 승인·거절 (API-18~20)


def test_approve_opens_access(client, db):
    reviewer = make_user(db, "r@example.com", "reviewer")
    client.post("/api/auth/signup", json=SIGNUP)
    token = _login(client, SIGNUP["email"], SIGNUP["password"]).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    assert client.get("/api/admin/users", headers=headers).status_code == 403

    pending = client.get("/api/admin/users?status=PENDING", headers=auth(reviewer)).json()["items"]
    assert [u["email"] for u in pending] == ["new@example.com"]
    res = client.post(f"/api/admin/users/{pending[0]['id']}/approve", json={"role": "reviewer"}, headers=auth(reviewer))
    assert res.status_code == 200
    assert res.json() == {"id": pending[0]["id"], "role": "reviewer", "recipient_group": None, "status": "ACTIVE"}
    assert db.execute(text("SELECT approved_by FROM users WHERE email = 'new@example.com'")).scalar_one() == reviewer.id

    # 승인 전에 받은 토큰 그대로 열린다(역할은 요청마다 DB에서 읽는다)
    assert client.get("/api/admin/users", headers=headers).status_code == 200
    ev = events(db, "user_approve")
    assert ev[-1]["result"] == "allowed" and ev[-1]["user_id"] == reviewer.id
    assert ev[-1]["reason"].startswith("PENDING->ACTIVE")


def test_approve_recipient_needs_group(client, db):
    reviewer = make_user(db, "r@example.com", "reviewer")
    target = make_user(db, "p@example.com", status="PENDING")
    url = f"/api/admin/users/{target.id}/approve"
    assert client.post(url, json={"role": "recipient"}, headers=auth(reviewer)).status_code == 400
    assert client.post(url, json={"role": "admin"}, headers=auth(reviewer)).status_code == 400
    assert client.post(url, json={"role": "recipient", "recipient_group": "hr"}, headers=auth(reviewer)).status_code == 400
    assert status_of(db, target.id) == "PENDING"
    res = client.post(url, json={"role": "recipient", "recipient_group": "ops"}, headers=auth(reviewer))
    assert res.json() == {"id": target.id, "role": "recipient", "recipient_group": "ops", "status": "ACTIVE"}


def test_group_is_dropped_for_non_recipient(client, db):
    reviewer = make_user(db, "r@example.com", "reviewer")
    target = make_user(db, "p@example.com", status="PENDING")
    res = client.post(
        f"/api/admin/users/{target.id}/approve", json={"role": "uploader", "recipient_group": "exec"}, headers=auth(reviewer)
    )
    assert res.json()["recipient_group"] is None


def test_approve_and_reject_only_from_pending(client, db):
    reviewer = make_user(db, "r@example.com", "reviewer")
    target = make_user(db, "p@example.com", status="PENDING")
    assert client.post(f"/api/admin/users/{target.id}/reject", headers=auth(reviewer)).json() == {
        "id": target.id, "status": "REJECTED",
    }
    for call in (
        lambda: client.post(f"/api/admin/users/{target.id}/reject", headers=auth(reviewer)),
        lambda: client.post(f"/api/admin/users/{target.id}/approve", json={"role": "uploader"}, headers=auth(reviewer)),
    ):
        res = call()
        assert res.status_code == 409 and res.json()["code"] == "STATE_CONFLICT"
    assert client.post("/api/admin/users/9999/reject", headers=auth(reviewer)).status_code == 404
    # 거절된 계정은 로그인되지만 게시 페이지는 열리지 않는다
    assert client.get("/api/admin/users", headers=auth(target)).status_code == 403


def test_user_list_filter_and_fields(client, db):
    reviewer = make_user(db, "r@example.com", "reviewer")
    make_user(db, "p@example.com", status="PENDING")
    res = client.get("/api/admin/users", headers=auth(reviewer))
    items = res.json()["items"]
    assert len(items) == 2
    assert set(items[0]) == {
        "id", "name", "email", "department", "role", "recipient_group", "status", "created_at", "approved_by", "approved_by_name",
        "approved_at", "last_login_at",
    }
    assert "password" not in res.text
    assert client.get("/api/admin/users?status=NOPE", headers=auth(reviewer)).status_code == 400



def test_user_list_shows_approver_name_or_blank(client, db):
    """사용자 표의 승인자: 열람을 승인한 팀장 이름. 시드·첫 팀장은 없음, 승인자가 삭제되면 이름이 비어 있다."""
    lead = make_user(db, "lead@example.com", "reviewer", name="정팀장")
    lead2 = make_user(db, "lead2@example.com", "reviewer", name="부팀장")
    newbie = make_user(db, "new@example.com", status="PENDING", name="신입")
    res = client.post(f"/api/admin/users/{newbie.id}/approve", json={"role": "uploader"}, headers=auth(lead2))
    assert res.status_code == 200
    rows = {u["id"]: u for u in client.get("/api/admin/users", headers=auth(lead)).json()["items"]}
    assert (rows[newbie.id]["approved_by"], rows[newbie.id]["approved_by_name"]) == (lead2.id, "부팀장")
    assert (rows[lead.id]["approved_by"], rows[lead.id]["approved_by_name"]) == (None, None)  # 첫 팀장(시드)
    assert client.patch(f"/api/admin/users/{lead2.id}/status", json={"status": "DELETED"}, headers=auth(lead)).status_code == 200
    rows = {u["id"]: u for u in client.get("/api/admin/users", headers=auth(lead)).json()["items"]}
    assert (rows[newbie.id]["approved_by"], rows[newbie.id]["approved_by_name"]) == (lead2.id, None)  # 화면: 삭제된 사용자


# ---------------------------------------------------------------- 상태 변경 (API-21)


def test_disable_blocks_pages_but_not_login(client, db):
    reviewer = make_user(db, "r@example.com", "reviewer")
    other = make_user(db, "r2@example.com", "reviewer")
    token = auth(other)
    assert client.get("/api/admin/users", headers=token).status_code == 200
    res = client.patch(f"/api/admin/users/{other.id}/status", json={"status": "DISABLED"}, headers=auth(reviewer))
    assert res.json() == {"id": other.id, "status": "DISABLED"}
    assert client.get("/api/admin/users", headers=token).status_code == 403  # 비활성화 직후 403
    assert _login(client, "r2@example.com").status_code == 200
    client.patch(f"/api/admin/users/{other.id}/status", json={"status": "ACTIVE"}, headers=auth(reviewer))
    assert client.get("/api/admin/users", headers=token).status_code == 200  # 다시 활성화


@pytest.mark.parametrize("new_status", ["SUSPENDED", "DELETED"])
def test_suspend_and_delete_block_existing_token(client, db, new_status):
    """A1-5: 중지·삭제 직후 기존 토큰이 401."""
    reviewer = make_user(db, "r@example.com", "reviewer")
    other = make_user(db, "u@example.com", "uploader")
    token = auth(other)
    res = client.patch(f"/api/admin/users/{other.id}/status", json={"status": new_status}, headers=auth(reviewer))
    assert res.status_code == 200
    assert client.get("/api/admin/users", headers=token).status_code == 401
    assert _login(client, "u@example.com").status_code == 401
    ev = events(db, "user_status")
    assert ev[-1]["reason"] == f"ACTIVE->{new_status}" and ev[-1]["target"] == f"user:{other.id}"


def test_suspended_can_be_restored(client, db):
    reviewer = make_user(db, "r@example.com", "reviewer")
    other = make_user(db, "u@example.com", "uploader", status="SUSPENDED")
    res = client.patch(f"/api/admin/users/{other.id}/status", json={"status": "ACTIVE"}, headers=auth(reviewer))
    assert res.status_code == 200 and _login(client, "u@example.com").status_code == 200


@pytest.mark.parametrize(
    "old,new",
    [
        ("PENDING", "ACTIVE"), ("PENDING", "DISABLED"), ("REJECTED", "ACTIVE"), ("DELETED", "ACTIVE"),
        ("DISABLED", "SUSPENDED"), ("SUSPENDED", "DISABLED"), ("ACTIVE", "ACTIVE"),
    ],
)
def test_invalid_transitions_are_409(client, db, old, new):
    reviewer = make_user(db, "r@example.com", "reviewer")
    role = None if old == "PENDING" else "uploader"
    other = make_user(db, "u@example.com", role, status=old)
    res = client.patch(f"/api/admin/users/{other.id}/status", json={"status": new}, headers=auth(reviewer))
    assert res.status_code == 409
    assert status_of(db, other.id) == old


def test_status_value_error_is_400_and_unknown_user_404(client, db):
    reviewer = make_user(db, "r@example.com", "reviewer")
    other = make_user(db, "u@example.com", "uploader")
    for value in ("PENDING", "REJECTED", "active", "X"):
        res = client.patch(f"/api/admin/users/{other.id}/status", json={"status": value}, headers=auth(reviewer))
        assert res.status_code == 400
    assert client.patch("/api/admin/users/9999/status", json={"status": "DISABLED"}, headers=auth(reviewer)).status_code == 404


@pytest.mark.parametrize("new_status", ["DISABLED", "SUSPENDED", "DELETED"])
def test_last_reviewer_cannot_be_changed(client, db, new_status):
    """통제 3: 활성 검토자가 1명뿐이면 409 LAST_REVIEWER."""
    reviewer = make_user(db, "r@example.com", "reviewer")
    make_user(db, "r2@example.com", "reviewer", status="DISABLED")  # 비활성 검토자는 세지 않는다
    res = client.patch(f"/api/admin/users/{reviewer.id}/status", json={"status": new_status}, headers=auth(reviewer))
    assert res.status_code == 409 and res.json()["code"] == "LAST_REVIEWER"
    assert status_of(db, reviewer.id) == "ACTIVE"
    assert events(db, "user_status")[-1]["reason"] == "last_reviewer"


def test_reviewer_can_be_changed_when_another_is_active(client, db):
    reviewer = make_user(db, "r@example.com", "reviewer")
    other = make_user(db, "r2@example.com", "reviewer")
    res = client.patch(f"/api/admin/users/{reviewer.id}/status", json={"status": "DISABLED"}, headers=auth(other))
    assert res.status_code == 200
    # 이제 other가 마지막 활성 검토자
    res = client.patch(f"/api/admin/users/{other.id}/status", json={"status": "SUSPENDED"}, headers=auth(other))
    assert res.status_code == 409 and res.json()["code"] == "LAST_REVIEWER"


@pytest.mark.parametrize("new_status", ["DISABLED", "SUSPENDED", "DELETED"])
def test_reviewer_cannot_change_own_status_even_with_another_reviewer(client, db, new_status):
    """팀장이 2명이어도 본인 계정의 상태는 바꿀 수 없다(409 SELF_ACCOUNT). 다른 팀장이 바꾸는 것은 된다."""
    reviewer = make_user(db, "r@example.com", "reviewer", name="팀장1")
    other = make_user(db, "r2@example.com", "reviewer", name="팀장2")
    res = client.patch(f"/api/admin/users/{reviewer.id}/status", json={"status": new_status}, headers=auth(reviewer))
    assert res.status_code == 409 and res.json()["code"] == "SELF_ACCOUNT"
    assert status_of(db, reviewer.id) == "ACTIVE"
    assert events(db, "user_status")[-1]["result"] == "blocked" and events(db, "user_status")[-1]["reason"] == "self"
    res = client.patch(f"/api/admin/users/{reviewer.id}/status", json={"status": new_status}, headers=auth(other))
    assert res.status_code == 200 and status_of(db, reviewer.id) == new_status


def test_reviewer_cannot_change_own_role_but_can_change_own_department(client, db):
    reviewer = make_user(db, "r@example.com", "reviewer", name="팀장1")
    make_user(db, "r2@example.com", "reviewer", name="팀장2")
    own = f"/api/admin/users/{reviewer.id}/role"
    res = client.patch(own, json={"role": "uploader"}, headers=auth(reviewer))
    assert res.status_code == 409 and res.json()["code"] == "SELF_ACCOUNT"
    assert events(db, "user_role")[-1]["reason"] == "self"
    res = client.patch(own, json={"role": "reviewer", "department": "CS운영팀"}, headers=auth(reviewer))
    assert res.status_code == 200 and res.json()["role"] == "reviewer"
    assert db.execute(text("SELECT department FROM users WHERE id = :i"), {"i": reviewer.id}).scalar_one() == "CS운영팀"


def test_last_reviewer_message_comes_before_self_message(client, db):
    """팀장이 1명뿐이면 본인 변경이어도 LAST_REVIEWER로 답한다(어떻게 해야 하는지 더 분명하다)."""
    reviewer = make_user(db, "r@example.com", "reviewer")
    res = client.patch(f"/api/admin/users/{reviewer.id}/role", json={"role": "uploader"}, headers=auth(reviewer))
    assert res.status_code == 409 and res.json()["code"] == "LAST_REVIEWER"


def test_delete_clears_identity_and_deactivates_recipient(client, db):
    reviewer = make_user(db, "r@example.com", "reviewer")
    other = make_user(db, "gone@example.com", "recipient", group="cs", name="퇴사자")
    make_recipient(db, "gone@example.com")
    client.patch(f"/api/admin/users/{other.id}/status", json={"status": "DELETED"}, headers=auth(reviewer))
    row = db.execute(text("SELECT email, name, status, password_hash FROM users WHERE id = :i"), {"i": other.id}).one()
    assert tuple(row) == (f"deleted-{other.id}", None, "DELETED", "")
    assert db.execute(text("SELECT active FROM recipients WHERE email = 'gone@example.com'")).scalar_one() is False
    # 삭제는 되돌릴 수 없다
    res = client.patch(f"/api/admin/users/{other.id}/status", json={"status": "ACTIVE"}, headers=auth(reviewer))
    assert res.status_code == 409


# ---------------------------------------------------------------- 탈퇴 (API-28)


def _withdraw(client, user, password=TEST_PASSWORD):
    return client.request("DELETE", "/api/auth/me", json={"password": password}, headers=auth(user))


def test_withdraw_wrong_password_is_400(client, db):
    user = make_user(db, "u@example.com", "uploader")
    res = _withdraw(client, user, "wrong-password")
    assert res.status_code == 400 and res.json()["code"] == "PASSWORD_MISMATCH"
    assert status_of(db, user.id) == "ACTIVE"
    assert client.request("DELETE", "/api/auth/me", headers=auth(user)).status_code == 400  # 비밀번호 없음


def test_withdraw_then_rejoin_with_same_email(client, db):
    user = make_user(db, "new@example.com", "recipient", group="ops")
    make_recipient(db, "new@example.com", "ops")
    token = auth(user)
    res = _withdraw(client, user)
    assert res.status_code == 200 and res.json() == {"id": user.id, "status": "DELETED"}
    assert client.get("/api/admin/users", headers=token).status_code == 401  # 기존 토큰
    assert _login(client, "new@example.com").status_code == 401
    assert db.execute(text("SELECT active FROM recipients WHERE email = 'new@example.com'")).scalar_one() is False

    res = client.post("/api/auth/signup", json=SIGNUP)  # 같은 이메일로 다시 가입
    assert res.status_code == 201 and res.json()["id"] != user.id
    assert _login(client, "new@example.com", SIGNUP["password"]).json()["user"]["status"] == "PENDING"
    assert events(db, "withdraw")[-1]["reason"] == "ACTIVE->DELETED"


@pytest.mark.parametrize("status", ["PENDING", "REJECTED", "DISABLED"])
def test_unapproved_account_can_withdraw(client, db, status):
    user = make_user(db, "u@example.com", "uploader" if status == "DISABLED" else None, status=status)
    assert _withdraw(client, user).status_code == 200
    assert status_of(db, user.id) == "DELETED"


def test_last_reviewer_cannot_withdraw(client, db):
    reviewer = make_user(db, "r@example.com", "reviewer")
    res = _withdraw(client, reviewer)
    assert res.status_code == 409 and res.json()["code"] == "LAST_REVIEWER"
    make_user(db, "r2@example.com", "reviewer")
    assert _withdraw(client, reviewer).status_code == 200


def test_withdraw_requires_token(client):
    assert client.request("DELETE", "/api/auth/me", json={"password": "x"}).status_code == 401


def test_read_records_survive_account_deletion(client, db):
    """삭제 후에도 열람 기록이 남는다."""
    reviewer = make_user(db, "r@example.com", "reviewer")
    reader = make_user(db, "reader@example.com", "recipient", group="cs")
    db.execute(
        text(
            "INSERT INTO uploads (uploader_id, period_start, period_end, week_key, file_name, file_type, file_size, "
            "row_count) VALUES (:u, '2026-11-23', '2026-11-29', '2026-W48', 'W48.csv', 'csv', 1, 1)"
        ),
        {"u": reviewer.id},
    )
    db.execute(text("INSERT INTO reports (upload_id, requested_by, status) VALUES (1, :u, 'DELIVERED')"), {"u": reviewer.id})
    db.execute(text("INSERT INTO report_reads (report_id, user_id) VALUES (1, :u)"), {"u": reader.id})
    db.commit()
    assert _withdraw(client, reader).status_code == 200
    assert db.execute(text("SELECT count(*) FROM report_reads WHERE user_id = :u"), {"u": reader.id}).scalar_one() == 1


# ---------------------------------------------------------------- 보안 이벤트 내용


def test_security_events_hold_no_personal_data_or_secrets(client, db):
    reviewer = make_user(db, "r@example.com", "reviewer")
    client.post("/api/auth/signup", json={**SIGNUP, "role": "reviewer"})
    token = _login(client, SIGNUP["email"], SIGNUP["password"]).json()["access_token"]
    _login(client, SIGNUP["email"], "wrong-password-xyz")
    client.get("/api/admin/users", headers={"Authorization": f"Bearer {token}"})
    client.post("/api/admin/users/2/approve", json={"role": "uploader"}, headers=auth(reviewer))
    client.request("DELETE", "/api/auth/me", json={"password": "wrong-password-xyz"}, headers={"Authorization": f"Bearer {token}"})
    rows = events(db)
    assert len(rows) >= 6
    dump = " ".join(str(v) for row in rows for v in row.values())
    for secret in (SIGNUP["email"], SIGNUP["name"], SIGNUP["password"], "wrong-password-xyz", token, "r@example.com"):
        assert secret not in dump


def test_error_format_for_unknown_route(client):
    res = client.get("/api/nope")
    assert res.status_code == 404 and set(res.json()) == {"code", "message"}


# ---------------------------------------------------------------- 비밀번호 규칙


@pytest.mark.parametrize(
    "password,ok",
    [
        ("blue-harbor-27", True),
        ("Tr1ck-Horse!", True),
        ("short-1a", False),  # 10자 미만
        ("abcdefghijkl", False),  # 1종류 + 연속 문자
        ("9876543210a!", False),  # 연속 숫자(거꾸로)
        ("aaaa-bbbb-12", False),  # 같은 문자 4번
        ("Password123", False),  # 흔한 비밀번호
        ("hong.gildong-77", False),  # 이메일 아이디 포함
    ],
)
def test_password_policy(client, password, ok):
    res = client.post(
        "/api/auth/signup", json={"name": "홍길동", "email": "hong.gildong@example.com", "password": password}
    )
    assert res.status_code == (201 if ok else 400), res.text
    if not ok:
        assert res.json()["code"] == "VALIDATION_ERROR" and password not in res.text


def test_password_min_length_comes_from_settings(client, monkeypatch):
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "password_min_length", 14)
    res = client.post("/api/auth/signup", json={**SIGNUP, "password": "good-pass-12"})
    assert res.status_code == 400 and "14자" in res.text


# ---------------------------------------------------------------- 로그인 시도 제한


def test_account_locks_after_repeated_failures(client, db):
    user = make_user(db, "u@example.com", "uploader")
    for _ in range(5):
        assert _login(client, "u@example.com", "wrong-password").status_code == 401
    locked = _login(client, "u@example.com")  # 맞는 비밀번호도 잠긴 동안은 같은 401
    assert locked.status_code == 401
    assert locked.json() == {"code": "LOGIN_FAILED", "message": LOGIN_FAILED_MESSAGE}
    assert len(events(db, "login_locked")) == 1
    assert events(db, "login")[-1]["reason"] == "account_locked"

    # 잠금 시간이 지나면 다시 로그인된다
    db.execute(text("UPDATE users SET locked_until = now() - interval '1 second' WHERE id = :i"), {"i": user.id})
    db.commit()
    assert _login(client, "u@example.com").status_code == 200
    row = db.execute(text("SELECT failed_login_count, locked_until FROM users WHERE id = :i"), {"i": user.id}).one()
    assert tuple(row) == (0, None)


def test_success_resets_failure_count(client, db):
    user = make_user(db, "u@example.com", "uploader")
    for _ in range(4):
        _login(client, "u@example.com", "wrong-password")
    assert _login(client, "u@example.com").status_code == 200
    for _ in range(4):
        _login(client, "u@example.com", "wrong-password")
    assert _login(client, "u@example.com").status_code == 200  # 연속 5번이 아니므로 잠기지 않는다
    assert events(db, "login_locked") == []
    assert user.id


def test_lock_can_be_disabled_by_setting(client, db, monkeypatch):
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "login_max_failures", 0)
    make_user(db, "u@example.com", "uploader")
    for _ in range(8):
        _login(client, "u@example.com", "wrong-password")
    assert _login(client, "u@example.com").status_code == 200


def test_reviewer_restore_clears_lock(client, db):
    reviewer = make_user(db, "r@example.com", "reviewer")
    user = make_user(db, "u@example.com", "uploader", status="SUSPENDED")
    db.execute(text("UPDATE users SET locked_until = now() + interval '10 minutes' WHERE id = :i"), {"i": user.id})
    db.commit()
    client.patch(f"/api/admin/users/{user.id}/status", json={"status": "ACTIVE"}, headers=auth(reviewer))
    assert _login(client, "u@example.com").status_code == 200


# ---------------------------------------------------------------- 보안 헤더


def test_security_headers(client):
    res = client.post("/api/auth/login", json={"email": "x@example.com", "password": "whatever-1"})
    assert res.headers["x-content-type-options"] == "nosniff"
    assert res.headers["x-frame-options"] == "DENY"
    assert res.headers["cache-control"] == "no-store"
    assert "frame-ancestors 'none'" in res.headers["content-security-policy"]
    docs = client.get("/docs")
    assert docs.status_code == 200 and "content-security-policy" not in docs.headers
    assert "cache-control" not in client.get("/health").headers
