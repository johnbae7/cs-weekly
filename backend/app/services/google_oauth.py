"""Google 로그인 (OAuth 2.0 인가 코드 + PKCE, OpenID Connect).

흐름
  1) /auth/google/start    : Google 로그인 화면으로 보낸다. state·nonce·PKCE 검증값을 서명한 쿠키에 담는다.
  2) /auth/google/callback : state를 쿠키와 대조 → 코드를 토큰으로 교환 → ID 토큰 검증 → 계정 찾기·만들기
                             → 60초짜리 교환권을 주소의 # 뒤에 붙여 화면으로 돌려보낸다.
  3) /auth/google/exchange : 화면이 교환권을 보내면 우리 접근 토큰을 준다.

- 서버에 상태를 두지 않는다(백엔드가 여러 개 떠 있으므로). 쿠키와 교환권은 JWT_SECRET으로 서명한다.
- ID 토큰은 Google 공개키로 서명을 확인하고 발급자·대상(client id)·만료·nonce·이메일 확인 여부를 본다.
- 교환권을 # 뒤에 두는 이유: # 뒤는 서버로 전송되지 않아 접근 로그·Referer에 남지 않는다.
- 클라이언트 비밀값·코드·토큰은 로그에 남기지 않는다.
"""

import base64
import hashlib
import secrets
from urllib.parse import urlencode

import httpx
import jwt

from app.core.config import get_settings
from app.core.security import read_short, sign_short

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
JWKS_URL = "https://www.googleapis.com/oauth2/v3/certs"
ISSUERS = ("https://accounts.google.com", "accounts.google.com")
STATE_COOKIE = "cs_oauth_state"
STATE_SECONDS = 600
TICKET_SECONDS = 60
HTTP_TIMEOUT = 10

_jwks = jwt.PyJWKClient(JWKS_URL, cache_keys=True, timeout=HTTP_TIMEOUT)


class OAuthError(Exception):
    def __init__(self, reason: str):  # 보안 이벤트에 남길 짧은 사유
        self.reason = reason


def _has_control_char(value: str) -> bool:
    # 브라우저는 주소 속 탭·줄바꿈을 지우므로 '/\t/evil.example.com'이 '//evil.example.com'(외부)이 된다
    return any(ord(c) < 0x20 or ord(c) == 0x7F for c in value)


def safe_next(value: str | None) -> str:
    """로그인 뒤 돌아갈 주소는 앱 안의 경로만 허용한다(화면의 safeNext와 같은 규칙, T-10).

    '/'로 시작하지 않음(외부 주소), '//'로 시작, 역슬래시, 제어 문자(0x00~0x1F, 0x7F), 300자 초과,
    로그인·가입·Google 화면이면 첫 화면(/)으로 보낸다.
    """
    if (
        not value
        or not value.startswith("/")
        or value.startswith("//")
        or "\\" in value
        or _has_control_char(value)
        or len(value) > 300
    ):
        return "/"
    return "/" if value.startswith(("/login", "/signup", "/oauth")) else value


def redirect_uri() -> str:
    return f"{get_settings().app_base_url.rstrip('/')}/api/auth/google/callback"


def build_start(next_path: str | None) -> tuple[str, str]:
    """(Google 인가 주소, 상태 쿠키 값)."""
    settings = get_settings()
    state, nonce, verifier = (secrets.token_urlsafe(24) for _ in range(3))
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    query = {
        "client_id": settings.google_client_id,
        "redirect_uri": redirect_uri(),
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "nonce": nonce,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "prompt": "select_account",
    }
    cookie = sign_short("oauth_state", {"state": state, "nonce": nonce, "verifier": verifier, "next": safe_next(next_path)}, STATE_SECONDS)
    return f"{AUTH_URL}?{urlencode(query)}", cookie


def exchange_code(code: str, verifier: str) -> str:
    """인가 코드를 ID 토큰으로 바꾼다."""
    settings = get_settings()
    try:
        with httpx.Client(timeout=HTTP_TIMEOUT) as client:
            response = client.post(
                TOKEN_URL,
                data={
                    "code": code,
                    "client_id": settings.google_client_id,
                    "client_secret": settings.google_client_secret,
                    "redirect_uri": redirect_uri(),
                    "grant_type": "authorization_code",
                    "code_verifier": verifier,
                },
            )
        response.raise_for_status()
        token = response.json().get("id_token")
    except (httpx.HTTPError, ValueError):
        raise OAuthError("token_exchange") from None
    if not token:
        raise OAuthError("token_exchange")
    return token


def verify_id_token(id_token: str, nonce: str) -> dict:
    """ID 토큰의 서명·발급자·대상·만료·nonce·이메일 확인 여부를 검사하고 내용을 돌려준다."""
    settings = get_settings()
    try:
        key = _jwks.get_signing_key_from_jwt(id_token).key
        claims = jwt.decode(
            id_token, key, algorithms=["RS256"], audience=settings.google_client_id,
            options={"require": ["exp", "iat", "sub", "aud", "iss"]},
        )
    except (jwt.PyJWTError, httpx.HTTPError, OSError):
        raise OAuthError("id_token") from None
    if claims.get("iss") not in ISSUERS:
        raise OAuthError("issuer")
    if not nonce or not secrets.compare_digest(str(claims.get("nonce", "")), nonce):
        raise OAuthError("nonce")
    if claims.get("email_verified") is not True or not claims.get("email"):
        raise OAuthError("email_unverified")
    allowed = [d.strip().lower() for d in settings.google_allowed_domains.split(",") if d.strip()]
    if allowed and claims["email"].lower().rsplit("@", 1)[-1] not in allowed:
        raise OAuthError("domain")
    return claims


def finish(code: str | None, state: str | None, cookie: str | None) -> tuple[dict, str]:
    """콜백 처리: (검증된 Google 계정 정보, 돌아갈 경로). 실패하면 OAuthError."""
    saved = read_short("oauth_state", cookie)
    if saved is None:
        raise OAuthError("no_state")
    if not state or not secrets.compare_digest(state, saved["state"]):
        raise OAuthError("state")
    if not code:
        raise OAuthError("no_code")  # 사용자가 Google 화면에서 취소한 경우 포함
    claims = verify_id_token(exchange_code(code, saved["verifier"]), saved["nonce"])
    return claims, saved["next"]


def make_ticket(user_id: int) -> str:
    return sign_short("oauth_ticket", {"sub": str(user_id)}, TICKET_SECONDS)


def read_ticket(ticket: str) -> int | None:
    payload = read_short("oauth_ticket", ticket)
    try:
        return int(payload["sub"]) if payload else None
    except (KeyError, ValueError, TypeError):
        return None
