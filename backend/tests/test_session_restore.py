"""새로고침 뒤 로그인 되살리기 (POST /auth/session, 2026-12-02 팀장 지시).

접근 토큰은 화면 메모리에만 두고(T-08), 로그인 때 HttpOnly 세션 쿠키를 심어 새로고침하면 새 접근 토큰을 받는다.
"""

import jwt

from app.core.config import get_settings
from app.core.security import ACCESS
from tests.conftest import TEST_PASSWORD
from tests.helpers import auth, make_user

COOKIE = "cs_session"


def _login(client, email):
    return client.post("/api/auth/login", json={"email": email, "password": TEST_PASSWORD})


def _exp(token):
    return jwt.decode(token, get_settings().jwt_secret, algorithms=["HS256"])["exp"]


def test_login_sets_httponly_cookie_and_session_restores_without_extending(client, db):
    make_user(db, "up@example.com", "uploader", name="작성자")
    res = _login(client, "up@example.com")
    assert res.status_code == 200
    header = res.headers["set-cookie"]
    assert COOKIE in header and "HttpOnly" in header and "SameSite=strict" in header and "Path=/api/auth/session" in header
    first = res.json()["access_token"]

    again = client.post("/api/auth/session")
    assert again.status_code == 200
    body = again.json()
    assert body["user"]["role"] == "uploader"
    assert _exp(body["access_token"]) == _exp(first)  # 새로고침해도 처음 로그인의 만료를 넘기지 않는다
    assert client.get("/api/reports", headers={"Authorization": f"Bearer {body['access_token']}"}).status_code == 200


def test_no_cookie_or_logout_means_401(client, db):
    user = make_user(db, "up@example.com", "uploader")
    assert client.post("/api/auth/session").status_code == 401  # 처음 들어온 사람
    token = _login(client, "up@example.com").json()["access_token"]
    assert client.post("/api/auth/logout", headers={"Authorization": f"Bearer {token}"}).status_code == 204
    client.cookies.clear()  # 지운 쿠키를 다시 보내도(다른 탭에 남아 있던 값) 토큰 버전이 달라 거부된다
    stale = _session_cookie_for(user.id, version=0)
    client.cookies.set(COOKIE, stale, path="/api/auth/session")
    assert client.post("/api/auth/session").status_code == 401


def test_access_token_cannot_be_used_as_session_cookie(client, db):
    user = make_user(db, "up@example.com", "uploader")
    client.cookies.set(COOKIE, auth(user)["Authorization"].split()[1], path="/api/auth/session")
    assert client.post("/api/auth/session").status_code == 401


def test_suspended_account_cannot_restore(client, db):
    user = make_user(db, "up@example.com", "uploader")
    _login(client, "up@example.com")
    user.status = "SUSPENDED"
    db.commit()
    assert client.post("/api/auth/session").status_code == 401


def test_reviewer_gets_cookie_only_after_mfa(client, db, monkeypatch):
    monkeypatch.setattr(get_settings(), "mfa_reviewer_enabled", True)
    make_user(db, "lead@example.com", "reviewer")
    res = _login(client, "lead@example.com")
    assert res.json().get("mfa_required") is True
    assert COOKIE not in res.headers.get("set-cookie", "")
    assert client.post("/api/auth/session").status_code == 401


def _session_cookie_for(user_id, version):
    from app.core.security import SESSION, create_access_token

    assert SESSION != ACCESS
    return create_access_token(user_id, version=version, typ=SESSION)
