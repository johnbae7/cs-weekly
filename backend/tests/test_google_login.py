"""Google 로그인 (docs/prd.md 부록 C). Google 서버 호출은 가짜로 바꾼다(코드 교환, 공개키 조회)."""

import time
from urllib.parse import parse_qs, urlparse

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from sqlalchemy import text

from app.core.config import get_settings
from app.core.security import create_access_token, sign_short
from app.services import google_oauth
from tests.helpers import auth, events, make_recipient, make_user

CLIENT_ID = "test-client-id.apps.googleusercontent.com"
BASE = "http://cs.example.com"  # 시험 클라이언트가 HTTP라, HTTPS 전용 쿠키는 아래 한 시험에서만 확인한다


@pytest.fixture
def google(monkeypatch):
    """Google 로그인을 켜고, 코드 교환과 ID 토큰 검증의 바깥 호출을 가짜로 바꾼다.

    state["claims"]에 넣은 내용이 Google이 확인해 준 계정 정보가 된다.
    """
    settings = get_settings()
    monkeypatch.setattr(settings, "google_client_id", CLIENT_ID)
    monkeypatch.setattr(settings, "google_client_secret", "test-secret-value")
    monkeypatch.setattr(settings, "google_allowed_domains", "")
    monkeypatch.setattr(settings, "app_base_url", BASE)
    state = {"claims": {"sub": "g-100", "email": "Hong@Example.com", "email_verified": True, "name": "홍길동"}, "codes": []}

    def fake_exchange(code, verifier):
        state["codes"].append((code, verifier))
        if code == "bad-code":
            raise google_oauth.OAuthError("token_exchange")
        return "id-token-for-" + code

    def fake_verify(id_token, nonce):
        assert nonce  # 콜백은 쿠키에 담아 둔 nonce를 넘겨야 한다
        return dict(state["claims"])

    monkeypatch.setattr(google_oauth, "exchange_code", fake_exchange)
    monkeypatch.setattr(google_oauth, "verify_id_token", fake_verify)
    return state


def _start(client, next_path=None):
    res = client.get("/api/auth/google/start", params={"next": next_path} if next_path else None, follow_redirects=False)
    assert res.status_code == 302
    return res, parse_qs(urlparse(res.headers["location"]).query)


def _callback(client, **params):
    return client.get("/api/auth/google/callback", params=params, follow_redirects=False)


def _sign_in(client, next_path=None, code="good-code"):
    """시작 → 콜백 → 교환까지. (교환 응답, 돌아갈 경로)를 돌려준다."""
    _, query = _start(client, next_path)
    back = _callback(client, code=code, state=query["state"][0])
    assert back.status_code == 302
    location = back.headers["location"]
    if "#ticket=" not in location:
        return back, None
    fragment = parse_qs(location.split("#", 1)[1])
    res = client.post("/api/auth/google/exchange", json={"ticket": fragment["ticket"][0]})
    return res, fragment["next"][0]


# ---------------------------------------------------------------- 켜고 끄기


def test_disabled_without_client_settings(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "google_client_id", "")
    assert client.get("/api/auth/providers").json() == {"google": False}
    assert client.get("/api/auth/google/start", follow_redirects=False).status_code == 404
    assert _callback(client, code="x", state="y").status_code == 404


def test_start_redirects_to_google_with_pkce_and_state_cookie(client, google):
    assert client.get("/api/auth/providers").json() == {"google": True}
    res, query = _start(client, "/reports/3")
    assert res.headers["location"].startswith("https://accounts.google.com/o/oauth2/v2/auth?")
    assert query["client_id"] == [CLIENT_ID] and query["response_type"] == ["code"]
    assert query["redirect_uri"] == [f"{BASE}/api/auth/google/callback"]
    assert query["scope"] == ["openid email profile"] and query["code_challenge_method"] == ["S256"]
    assert len(query["state"][0]) >= 20 and len(query["nonce"][0]) >= 20 and len(query["code_challenge"][0]) == 43
    assert "test-secret-value" not in res.headers["location"]  # 비밀값은 브라우저로 나가지 않는다
    cookie = res.headers["set-cookie"]
    assert cookie.startswith("cs_oauth_state=") and "HttpOnly" in cookie and "Secure" not in cookie
    assert "SameSite=lax" in cookie and "Path=/api/auth/google" in cookie


def test_state_cookie_is_https_only_when_served_over_https(client, google, monkeypatch):
    monkeypatch.setattr(get_settings(), "app_base_url", "https://cs.example.com")
    res, query = _start(client)
    assert "Secure" in res.headers["set-cookie"]
    assert query["redirect_uri"] == ["https://cs.example.com/api/auth/google/callback"]


# ---------------------------------------------------------------- 로그인·계정


def test_first_google_login_creates_pending_account(client, db, google):
    res, next_path = _sign_in(client, "/reports/3")
    assert res.status_code == 200 and next_path == "/reports/3"
    body = res.json()
    assert body["user"] == {"id": 1, "name": "홍길동", "role": None, "recipient_group": None, "status": "PENDING"}
    row = db.execute(text("SELECT email, google_sub, password_hash, status, role FROM users")).one()
    assert tuple(row) == ("hong@example.com", "g-100", "", "PENDING", None)  # 이메일은 소문자, 역할 없음
    headers = {"Authorization": f"Bearer {body['access_token']}"}
    assert client.get("/api/reports", headers=headers).status_code == 403  # 열람 승인 대기
    assert google["codes"][0][0] == "good-code" and len(google["codes"][0][1]) >= 20  # PKCE 검증값을 함께 보낸다
    assert [e["reason"] for e in events(db, "signup")] == ["google"]

    again, _ = _sign_in(client)  # 두 번째 로그인: 계정이 늘지 않는다
    assert again.json()["user"]["id"] == 1
    assert db.execute(text("SELECT count(*) FROM users")).scalar_one() == 1


def test_google_login_into_approved_account_keeps_role_and_password(client, db, google):
    user = make_user(db, "hong@example.com", "recipient", group="ops", name="홍엠디")
    res, _ = _sign_in(client)
    assert res.json()["user"] == {"id": user.id, "name": "홍엠디", "role": "recipient", "recipient_group": "ops", "status": "ACTIVE"}
    row = db.execute(text("SELECT google_sub, password_hash <> '' FROM users")).one()
    assert tuple(row) == ("g-100", True)  # 승인된 계정은 비밀번호 로그인도 그대로 된다
    assert client.post("/api/auth/login", json={"email": "hong@example.com", "password": "test-password-1"}).status_code == 200
    assert [e["action"] for e in events(db) if e["action"].startswith("oauth")] == ["oauth_link", "oauth_login"]


def test_pending_account_password_is_cleared_when_owner_signs_in_with_google(client, db, google):
    """다른 사람이 그 이메일로 먼저 가입해 둔 비밀번호가 남지 않게 한다(이메일 소유를 Google이 확인했다)."""
    client.post("/api/auth/signup", json={"name": "가로챈사람", "email": "hong@example.com", "password": "attacker-pass-77"})
    assert _sign_in(client)[0].status_code == 200
    assert client.post("/api/auth/login", json={"email": "hong@example.com", "password": "attacker-pass-77"}).status_code == 401
    assert db.execute(text("SELECT password_hash, google_sub FROM users")).one() == ("", "g-100")


@pytest.mark.parametrize("status", ["SUSPENDED", "DELETED"])
def test_blocked_accounts_cannot_use_google_login(client, db, google, status):
    make_user(db, "hong@example.com", "uploader", status=status)
    back, _ = _sign_in(client)
    assert back.headers["location"] == f"{BASE}/login?oauth_error=1"
    assert events(db, "oauth_login")[-1]["reason"] == f"account_{status.lower()}"


def test_same_email_with_different_google_account_is_rejected(client, db, google):
    make_user(db, "hong@example.com", "uploader")
    db.execute(text("UPDATE users SET google_sub = 'g-other'"))
    db.commit()
    back, _ = _sign_in(client)
    assert back.headers["location"].endswith("/login?oauth_error=1")


def test_account_is_matched_by_google_id_even_if_email_changed(client, db, google):
    _sign_in(client)
    google["claims"]["email"] = "new.address@example.com"
    res, _ = _sign_in(client)
    assert res.json()["user"]["id"] == 1
    assert db.execute(text("SELECT email FROM users")).scalar_one() == "hong@example.com"


# ---------------------------------------------------------------- 콜백 검증


def test_callback_rejects_wrong_or_missing_state(client, db, google):
    cases = [
        (lambda q: {"code": "good-code", "state": "forged-state"}, "state"),
        (lambda q: {"code": "good-code"}, "state"),
        (lambda q: {"state": q["state"][0]}, "no_code"),
        (lambda q: {"error": "access_denied", "state": q["state"][0]}, "no_code"),  # 사용자가 Google 화면에서 취소
    ]
    for make_params, reason in cases:
        _, query = _start(client)  # 상태 쿠키는 한 번 쓰면 지워지므로 매번 새로 시작한다
        back = _callback(client, **make_params(query))
        assert back.status_code == 302 and back.headers["location"] == f"{BASE}/login?oauth_error=1"
        assert events(db, "oauth_login")[-1]["reason"] == reason
        # 실패한 뒤에는 같은 state로 다시 시도해도 통하지 않는다
        assert _callback(client, code="good-code", state=query["state"][0]).headers["location"].endswith("oauth_error=1")
        assert events(db, "oauth_login")[-1]["reason"] == "no_state"
    _, query = _start(client)
    client.cookies.clear()  # 쿠키 없이(다른 브라우저에서) 온 콜백
    assert _callback(client, code="good-code", state=query["state"][0]).headers["location"].endswith("oauth_error=1")
    assert db.execute(text("SELECT count(*) FROM users")).scalar_one() == 0
    assert google["codes"] == []  # state가 맞지 않으면 Google에 코드를 보내지도 않는다


def test_failed_code_exchange_and_cookie_cleanup(client, db, google):
    back, _ = _sign_in(client, code="bad-code")
    assert back.headers["location"].endswith("/login?oauth_error=1")
    assert "cs_oauth_state=" in back.headers["set-cookie"] and "Max-Age=0" in back.headers["set-cookie"]  # 상태 쿠키는 한 번 쓰고 지운다


def test_next_must_be_an_internal_path(client, google):
    # 제어 문자(탭 등)는 링크에서 /%09/evil.example.com 처럼 들어온다. 브라우저가 탭을 지우면 //evil… (외부)이 된다
    for bad in ("https://evil.example/steal", "//evil.example", "/\\evil.example", "/login?next=/x",
                "/\t/evil.example.com", "/\n/evil.example.com", "/\x7f/evil.example.com", "/" + "a" * 300):
        assert _sign_in(client, bad)[1] == "/"
    assert _sign_in(client, "/issues")[1] == "/issues"


def test_allowed_domains(client, db, google, monkeypatch):
    """도메인 제한은 verify_id_token 안에서 한다(아래 실제 검증 시험). 여기서는 흐름이 거부로 이어지는지만 본다."""

    def reject(id_token, nonce):
        raise google_oauth.OAuthError("domain")

    monkeypatch.setattr(google_oauth, "verify_id_token", reject)
    back, _ = _sign_in(client)
    assert back.headers["location"].endswith("oauth_error=1") and events(db, "oauth_login")[-1]["reason"] == "domain"


# ---------------------------------------------------------------- 교환권


def test_ticket_and_access_token_are_not_interchangeable(client, db, google):
    user = make_user(db, "u@example.com", "uploader")
    access = create_access_token(user.id)
    assert client.post("/api/auth/google/exchange", json={"ticket": access}).status_code == 401  # 접근 토큰은 교환권이 아니다
    ticket = google_oauth.make_ticket(user.id)
    assert client.get("/api/uploads", headers={"Authorization": f"Bearer {ticket}"}).status_code == 401  # 교환권은 접근 토큰이 아니다
    assert client.post("/api/auth/google/exchange", json={"ticket": "garbage"}).status_code == 401
    expired = sign_short("oauth_ticket", {"sub": str(user.id)}, -1)
    assert client.post("/api/auth/google/exchange", json={"ticket": expired}).status_code == 401
    ok = client.post("/api/auth/google/exchange", json={"ticket": ticket})
    assert ok.status_code == 200 and ok.json()["user"]["id"] == user.id


def test_ticket_for_suspended_account_is_refused(client, db, google):
    user = make_user(db, "u@example.com", "uploader", status="SUSPENDED")
    assert client.post("/api/auth/google/exchange", json={"ticket": google_oauth.make_ticket(user.id)}).status_code == 401


# ---------------------------------------------------------------- ID 토큰 검증(실제 서명 확인)


@pytest.fixture
def signer(monkeypatch):
    """시험용 RSA 키로 ID 토큰을 만들고, Google 공개키 조회만 이 키로 바꾼다."""
    monkeypatch.setattr(get_settings(), "google_client_id", CLIENT_ID)
    monkeypatch.setattr(get_settings(), "google_allowed_domains", "")
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    class FakeJwks:
        def get_signing_key_from_jwt(self, token):
            return type("K", (), {"key": key.public_key()})()

    monkeypatch.setattr(google_oauth, "_jwks", FakeJwks())

    def make(private_key=key, **overrides):
        claims = {
            "iss": "https://accounts.google.com", "aud": CLIENT_ID, "sub": "g-1", "email": "a@example.com",
            "email_verified": True, "nonce": "n-123", "iat": int(time.time()), "exp": int(time.time()) + 300,
        } | overrides
        return jwt.encode(claims, private_key, algorithm="RS256")

    return make


def test_valid_id_token_passes(signer):
    assert google_oauth.verify_id_token(signer(), "n-123")["email"] == "a@example.com"


@pytest.mark.parametrize(
    "overrides,reason",
    [
        ({"aud": "someone-else.apps.googleusercontent.com"}, "id_token"),  # 다른 앱에 발급된 토큰
        ({"iss": "https://evil.example"}, "issuer"),
        ({"exp": int(time.time()) - 10}, "id_token"),
        ({"nonce": "other"}, "nonce"),
        ({"email_verified": False}, "email_unverified"),
        ({"email_verified": "true"}, "email_unverified"),
        ({"email": ""}, "email_unverified"),
    ],
)
def test_bad_id_tokens_are_rejected(signer, overrides, reason):
    with pytest.raises(google_oauth.OAuthError) as exc:
        google_oauth.verify_id_token(signer(**overrides), "n-123")
    assert exc.value.reason == reason


def test_id_token_signed_by_another_key_or_algorithm_is_rejected(signer):
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    with pytest.raises(google_oauth.OAuthError):
        google_oauth.verify_id_token(signer(private_key=other), "n-123")
    forged = jwt.encode({"iss": "https://accounts.google.com", "aud": CLIENT_ID, "sub": "x", "exp": int(time.time()) + 60, "iat": int(time.time())}, "shared-secret-for-hs256-forgery-attempt", algorithm="HS256")
    with pytest.raises(google_oauth.OAuthError):
        google_oauth.verify_id_token(forged, "n-123")


def test_domain_restriction(signer, monkeypatch):
    monkeypatch.setattr(get_settings(), "google_allowed_domains", "example.com, corp.example")
    assert google_oauth.verify_id_token(signer(), "n-123")
    with pytest.raises(google_oauth.OAuthError) as exc:
        google_oauth.verify_id_token(signer(email="a@gmail.com"), "n-123")
    assert exc.value.reason == "domain"


# ---------------------------------------------------------------- 비밀번호 없는 계정의 탈퇴


def test_google_only_account_withdraws_with_recent_login(client, db, google):
    res, _ = _sign_in(client)
    headers = {"Authorization": f"Bearer {res.json()['access_token']}"}
    make_recipient(db, "hong@example.com", "cs")
    assert client.request("DELETE", "/api/auth/me", json={}, headers=headers).status_code == 200  # 방금 로그인: 비밀번호 없이 가능
    assert db.execute(text("SELECT status, email, google_sub FROM users")).one()[:2] == ("DELETED", "deleted-1")
    assert db.execute(text("SELECT active FROM recipients")).scalar_one() is False


def test_google_only_account_needs_fresh_login_to_withdraw(client, db, google):
    from datetime import UTC, datetime, timedelta

    _sign_in(client)
    old = create_access_token(1, now=datetime.now(UTC) - timedelta(minutes=11))
    res = client.request("DELETE", "/api/auth/me", json={"password": "anything"}, headers={"Authorization": f"Bearer {old}"})
    assert res.status_code == 400 and res.json()["code"] == "RELOGIN_REQUIRED"
    assert db.execute(text("SELECT status FROM users")).scalar_one() == "PENDING"
    assert events(db, "withdraw")[-1]["reason"] == "stale_login"


def test_password_account_still_needs_password_to_withdraw(client, db):
    user = make_user(db, "u@example.com", "uploader")
    assert client.request("DELETE", "/api/auth/me", json={}, headers=auth(user)).status_code == 400
    assert client.request("DELETE", "/api/auth/me", json={"password": "test-password-1"}, headers=auth(user)).status_code == 200
