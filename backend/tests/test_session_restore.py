"""새로고침 뒤 로그인 되살리기 (POST /auth/session, 2026-12-02 팀장 지시·점검).

접근 토큰은 화면 메모리에만 두고(T-08), 로그인 때 HttpOnly 세션 쿠키를 심어 새로고침하면 새 접근 토큰을 받는다.
쿠키: HttpOnly, SameSite=Strict, Path=/api/auth/session, https 주소면 Secure, 만료일 없음(브라우저를 닫으면 사라짐).
8시간 제한은 쿠키 안의 서명된 만료 시각으로 서버가 판정한다. 서버에 세션을 저장하지 않고, 토큰 버전으로 무효화한다.
"""

import time

import jwt
import pytest

from app.core.config import get_settings
from app.core.security import ACCESS, SESSION, create_access_token
from tests.conftest import TEST_PASSWORD
from tests.helpers import auth, events, make_user

COOKIE = "cs_session"
PATH = "/api/auth/session"
FRONT = "http://localhost:5173"  # 시험 설정의 APP_BASE_URL(기본값)


@pytest.fixture(autouse=True)
def _front(monkeypatch):
    monkeypatch.setattr(get_settings(), "app_base_url", FRONT)


def _login(client, email):
    return client.post("/api/auth/login", json={"email": email, "password": TEST_PASSWORD})


def _restore(client, origin=FRONT):
    return client.post(PATH, headers={"Origin": origin} if origin else {})


def _exp(token):
    return jwt.decode(token, get_settings().jwt_secret, algorithms=["HS256"])["exp"]


def test_cookie_attributes(client, db):
    make_user(db, "up@example.com", "uploader")
    header = _login(client, "up@example.com").headers["set-cookie"]
    assert header.startswith(f"{COOKIE}=")
    assert "HttpOnly" in header and "SameSite=strict" in header and f"Path={PATH}" in header
    assert "Max-Age" not in header and "expires" not in header.lower()  # 브라우저를 닫으면 사라진다
    assert "Secure" not in header  # http 주소(개발)에서는 Secure를 붙이지 않는다


def test_cookie_is_secure_on_https_front(client, db, monkeypatch):
    monkeypatch.setattr(get_settings(), "app_base_url", "https://cs.example.com")
    make_user(db, "up@example.com", "uploader")
    assert "Secure" in _login(client, "up@example.com").headers["set-cookie"]


def test_restore_returns_token_without_extending_expiry(client, db):
    make_user(db, "up@example.com", "uploader", name="작성자")
    first = _login(client, "up@example.com").json()["access_token"]
    res = _restore(client)
    assert res.status_code == 200
    body = res.json()
    assert body["user"]["role"] == "uploader"
    assert _exp(body["access_token"]) == _exp(first)  # 처음 로그인의 만료를 넘기지 않는다
    assert "set-cookie" not in res.headers  # 쿠키를 새로 심지 않는다(만료 연장 없음)
    assert client.get("/api/reports", headers={"Authorization": f"Bearer {body['access_token']}"}).status_code == 200


def test_get_is_not_allowed(client, db):
    make_user(db, "up@example.com", "uploader")
    _login(client, "up@example.com")
    assert client.get(PATH, headers={"Origin": FRONT}).status_code == 405


@pytest.mark.parametrize("origin", ["https://evil.example.com", "http://localhost:5174", None])
def test_other_or_missing_origin_is_rejected(client, db, origin):
    make_user(db, "up@example.com", "uploader")
    _login(client, "up@example.com")
    assert _restore(client, origin).status_code == 403
    assert any(e["action"] == "session_restore" and e["reason"] == "bad_origin" for e in events(db))


def test_cookie_copied_before_logout_is_401_after_logout(client, db):
    make_user(db, "up@example.com", "uploader")
    token = _login(client, "up@example.com").json()["access_token"]
    copied = client.cookies.get(COOKIE)  # 로그아웃 전에 복사해 둔 쿠키
    res = client.post("/api/auth/logout", headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 204 and f"{COOKIE}=" in res.headers["set-cookie"]  # 브라우저 쿠키도 지운다
    client.cookies.set(COOKIE, copied, path=PATH)
    assert _restore(client).status_code == 401


def test_cookie_after_eight_hours_is_401(client, db):
    user = make_user(db, "up@example.com", "uploader")
    expired = create_access_token(user.id, version=0, expires_at=int(time.time()) - 1, typ=SESSION)
    client.cookies.set(COOKIE, expired, path=PATH)
    assert _restore(client).status_code == 401
    # 로그인 때 만든 쿠키의 만료가 설정값(8시간=480분) 뒤인지도 확인한다
    client.cookies.clear()
    _login(client, "up@example.com")
    claims = jwt.decode(client.cookies.get(COOKIE), get_settings().jwt_secret, algorithms=["HS256"])
    assert claims["exp"] - claims["iat"] == get_settings().jwt_expire_minutes * 60 == 8 * 3600


def test_suspended_account_is_401(client, db):
    user = make_user(db, "up@example.com", "uploader")
    _login(client, "up@example.com")
    user.status = "SUSPENDED"
    db.commit()
    assert _restore(client).status_code == 401


def test_no_cookie_is_401_and_access_token_is_not_a_session(client, db):
    user = make_user(db, "up@example.com", "uploader")
    assert _restore(client).status_code == 401
    client.cookies.set(COOKIE, auth(user)["Authorization"].split()[1], path=PATH)
    assert ACCESS != SESSION and _restore(client).status_code == 401


def test_reviewer_gets_cookie_only_after_mfa(client, db, monkeypatch):
    monkeypatch.setattr(get_settings(), "mfa_reviewer_enabled", True)
    make_user(db, "lead@example.com", "reviewer")
    res = _login(client, "lead@example.com")
    assert res.json().get("mfa_required") is True
    assert COOKIE not in res.headers.get("set-cookie", "")
    assert _restore(client).status_code == 401
