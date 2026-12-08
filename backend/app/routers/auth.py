"""인증·본인 계정: API-17 가입, API-01 로그인, API-28 탈퇴, Google 로그인 (S1-1, S1-3, S1-5)."""

import time
from urllib.parse import quote, urlsplit

from fastapi import APIRouter, Request, Response
from fastapi.responses import RedirectResponse
from sqlalchemy import func, update

from app.core import rate_limit
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.permissions import DbDep, UserDep, check_access
from app.core.security import SESSION, create_access_token, read_session_token
from app.models import User
from app.schemas.auth import (
    Accepted,
    LoginRequest,
    LoginResponse,
    MfaChallenge,
    MfaVerifyRequest,
    PasswordChangeRequest,
    PasswordForgotRequest,
    PasswordResetRequest,
    Providers,
    SignupRequest,
    SignupResponse,
    TicketExchange,
    UserBrief,
    UserStatusResponse,
    WithdrawRequest,
)
from app.services import accounts, google_oauth, mfa, security_log

router = APIRouter(prefix="/auth", tags=["auth"])


def _limit(db, request: Request, scope: str, limit: int, window: int) -> None:
    """같은 IP의 반복 시도를 막는다(무차별 대입·계정 열거·대량 가입, T-05)."""
    if not rate_limit.allow(scope, rate_limit.client_ip(request), limit, window):
        security_log.record(db, scope, security_log.BLOCKED, reason="rate_limit")
        raise rate_limit.too_many()


SESSION_COOKIE = "cs_session"


def _session_cookie_args() -> dict:
    """새로고침용 세션 쿠키. 화면 스크립트가 읽을 수 없고(HttpOnly), 다른 사이트에서 보낸 요청에는 실리지 않으며
    (SameSite=Strict), 세션 되살리기 주소로만 보낸다. 접근 토큰은 여전히 화면 메모리에만 둔다(T-08)."""
    return {
        "httponly": True,
        "samesite": "strict",
        "secure": get_settings().app_base_url.startswith("https://"),
        "path": f"{get_settings().api_prefix}/auth/session",
    }


def _front_origin() -> str:
    """허용하는 화면 주소의 출처(scheme://host[:port]). APP_BASE_URL에서 만든다."""
    parts = urlsplit(get_settings().app_base_url)
    return f"{parts.scheme}://{parts.netloc}"


def _login_response(user: User, response: Response | None = None, expires_at: int | None = None) -> LoginResponse:
    """로그인 응답. response를 주면 새로고침용 세션 쿠키도 심는다.

    쿠키에는 만료일(Max-Age·Expires)을 넣지 않는다: 브라우저를 닫으면 사라진다. 8시간 제한은 쿠키 안의
    서명된 만료 시각(exp)으로 서버가 판정한다(접근 토큰과 같은 값).
    """
    token = create_access_token(user.id, version=user.token_version, expires_at=expires_at)
    if response is not None:
        exp = expires_at or int(time.time()) + get_settings().jwt_expire_minutes * 60
        session = create_access_token(user.id, version=user.token_version, expires_at=exp, typ=SESSION)
        response.set_cookie(SESSION_COOKIE, session, **_session_cookie_args())
    return LoginResponse(access_token=token, user=UserBrief.model_validate(user), has_password=bool(user.password_hash))


def _clear_session(response: Response) -> None:
    args = _session_cookie_args()
    response.delete_cookie(
        SESSION_COOKIE, path=args["path"], secure=args["secure"], httponly=True, samesite=args["samesite"]
    )


@router.post("/signup", status_code=201, response_model=SignupResponse, summary="API-17 회원가입")
def signup(body: SignupRequest, request: Request, db: DbDep):
    """가입하면 PENDING(열람 승인 대기)으로 만들어진다. 요청에 든 role·recipient_group은 쓰지 않는다."""
    _limit(db, request, "signup", get_settings().rate_limit_signup_per_hour, 3600)
    user = accounts.signup(
        db,
        name=body.name,
        email=body.email,
        password=body.password,
        department=body.department,
        extra_fields=body.role is not None or body.recipient_group is not None,
    )
    return SignupResponse(id=user.id, status=user.status)


def _mark_login(db, user: User) -> None:
    """토큰을 내준 로그인만 기록한다(비밀번호, 검토자 인증 코드, Google). 새로고침으로 되살린 것은 세지 않는다."""
    db.execute(update(User).where(User.id == user.id).values(last_login_at=func.now()))
    db.commit()
    db.refresh(user)


@router.post("/login", response_model=LoginResponse | MfaChallenge, summary="API-01 로그인")
def login(body: LoginRequest, request: Request, response: Response, db: DbDep):
    """열람 승인 전 계정도 로그인된다. 실패 응답은 사유와 상관없이 하나다.

    검토자는 비밀번호가 맞아도 토큰을 바로 받지 않는다. 메일로 받은 코드를 /auth/login/verify에 내야 한다(T-07).
    """
    _limit(db, request, "login", get_settings().rate_limit_login_per_minute, 60)
    user = accounts.login(db, email=body.email, password=body.password)
    if mfa.required_for(user):
        challenge = mfa.start(user)
        security_log.record(db, "mfa_challenge", security_log.ALLOWED, user_id=user.id, target=f"user:{user.id}")
        return MfaChallenge(**challenge)
    _mark_login(db, user)
    return _login_response(user, response)


@router.post("/login/verify", response_model=LoginResponse, summary="검토자 2단계 인증 코드 확인")
def login_verify(body: MfaVerifyRequest, request: Request, response: Response, db: DbDep):
    _limit(db, request, "login", get_settings().rate_limit_login_per_minute, 60)
    try:
        user_id = mfa.verify(body.ticket, body.code)
    except AppError:
        # 서명이 맞는 ticket이면 누구의 시도였는지 함께 남긴다(보안 1차 검증 기록 보완). 없는 계정이면 비워 둔다
        tried = mfa.ticket_user_id(body.ticket)
        if tried is not None and db.get(User, tried) is None:
            tried = None
        security_log.record(
            db, "mfa_verify", security_log.BLOCKED, user_id=tried,
            target=f"user:{tried}" if tried is not None else None, reason="bad_code",
        )
        raise
    user = db.get(User, user_id)
    if user is None or user.status in ("SUSPENDED", "DELETED"):
        security_log.record(db, "mfa_verify", security_log.BLOCKED, user_id=user_id, reason="account_blocked")
        raise mfa.FAILED
    security_log.record(db, "mfa_verify", security_log.ALLOWED, user_id=user.id, target=f"user:{user.id}")
    _mark_login(db, user)
    return _login_response(user, response)


@router.post("/session", response_model=LoginResponse, summary="새로고침 뒤 로그인 되살리기(세션 쿠키)")
def restore_session(request: Request, response: Response, db: DbDep):
    """새로고침하면 화면 메모리의 접근 토큰이 사라진다. 로그인 때 심은 HttpOnly 쿠키로 새 접근 토큰을 준다.

    처음 로그인의 만료 시각을 넘기지 않는다(쿠키를 새로 심지 않음). 로그아웃·비밀번호 변경·중지·삭제로
    토큰 버전이 오르면 쿠키도 더는 쓸 수 없다. 쿠키가 없거나 맞지 않으면 401(화면은 로그인 화면으로).
    """
    # 다른 사이트에서 보낸 요청은 거부한다. 브라우저는 POST에 Origin을 붙인다(없거나 다르면 403)
    origin = request.headers.get("origin")
    if origin != _front_origin():
        security_log.record(db, "session_restore", security_log.BLOCKED, reason="bad_origin")
        raise AppError(403, "FORBIDDEN", "허용되지 않은 요청입니다.")
    cookie = request.cookies.get(SESSION_COOKIE)
    claims = read_session_token(cookie)
    user = db.get(User, claims[0]) if claims else None
    if user is None or user.status in ("SUSPENDED", "DELETED") or claims[1] != user.token_version:
        if cookie:  # 쿠키가 있었는데 맞지 않는 것만 남긴다(처음 들어온 사람은 쿠키가 없다)
            security_log.record(db, "session_restore", security_log.BLOCKED, reason="invalid_session")
            _clear_session(response)
        raise AppError(401, "UNAUTHORIZED", "로그인이 필요합니다.")
    return _login_response(user, expires_at=claims[2])


@router.post("/logout", status_code=204, summary="로그아웃(발급된 토큰 무효화)")
def logout(user: UserDep, db: DbDep, response: Response):
    """이 계정으로 발급된 토큰을 모두 무효로 만든다. 다른 기기에서도 다시 로그인해야 한다(T-04).

    열람 승인 전·거절·비활성 계정도 부를 수 있다(본인 토큰을 버리는 동작뿐이라 탈퇴와 같은 예외로 둔다).
    """
    check_access(db, user, "logout", target=f"user:{user.id}", allow_unapproved=True)
    accounts.revoke_tokens(db, user, "logout")
    _clear_session(response)


@router.post("/password", response_model=LoginResponse, summary="본인 비밀번호 변경")
def change_password(body: PasswordChangeRequest, user: UserDep, db: DbDep, response: Response):
    """현재 비밀번호를 확인하고 바꾼다. 이전 토큰은 모두 무효가 되고, 응답으로 새 토큰을 준다.

    열람 승인된 계정만 쓸 수 있다. 승인 전·거절·비활성 계정이 부를 수 있는 보호 API는 탈퇴와 로그아웃뿐이다(T-03).
    """
    check_access(db, user, "password_change", target=f"user:{user.id}")
    # 토큰 버전이 올라 이전 세션 쿠키는 쓸 수 없게 되므로 새 쿠키를 심는다
    return _login_response(accounts.change_password(db, user, body.current_password, body.new_password), response)


@router.post("/password/forgot", status_code=202, response_model=Accepted, summary="비밀번호 찾기(재설정 메일 요청)")
def password_forgot(body: PasswordForgotRequest, request: Request, db: DbDep):
    """계정이 있으면 재설정 링크를 메일로 보낸다. 계정이 있든 없든 응답은 같다(계정 유무를 드러내지 않는다)."""
    _limit(db, request, "password_forgot", 5, 3600)
    email = body.email.strip().lower()
    if rate_limit.allow("password_forgot_email", email, 3, 3600):  # 같은 주소로 메일을 계속 보내지 못하게
        accounts.start_password_reset(db, email)
    return Accepted()


@router.post("/password/reset", status_code=204, summary="비밀번호 재설정(메일 링크)")
def password_reset(body: PasswordResetRequest, request: Request, db: DbDep):
    _limit(db, request, "password_reset", 10, 3600)
    accounts.finish_password_reset(db, body.ticket, body.new_password)


@router.delete("/me", response_model=UserStatusResponse, summary="API-28 본인 탈퇴")
def withdraw(body: WithdrawRequest, request: Request, user: UserDep, db: DbDep):
    """열람 승인 전·거절·비활성 계정도 부를 수 있는 유일한 보호 대상 API."""
    check_access(db, user, "withdraw", target=f"user:{user.id}", allow_unapproved=True)
    accounts.withdraw(db, user, body.password, getattr(request.state, "token_issued_at", None))
    return UserStatusResponse(id=user.id, status="DELETED")


# ── Google 로그인 (시트의 API 28개 밖. docs/prd.md 부록 C) ──────────────────────────────


@router.get("/providers", response_model=Providers, summary="로그인 방법(Google 사용 여부)")
def providers():
    """로그인 화면이 Google 버튼을 보여 줄지 정할 때 쓴다. 비밀값은 내보내지 않는다."""
    return Providers(google=get_settings().google_enabled)


def _front(path: str) -> str:
    return f"{get_settings().app_base_url.rstrip('/')}{path}"


def _cookie_args() -> dict:
    return {
        "httponly": True,
        "samesite": "lax",  # Google에서 돌아오는 최상위 이동(GET)에는 쿠키가 실린다
        "secure": get_settings().app_base_url.startswith("https://"),
        "path": f"{get_settings().api_prefix}/auth/google",
    }


@router.get("/google/start", summary="Google 로그인 시작")
def google_start(next: str | None = None):
    if not get_settings().google_enabled:
        raise AppError(404, "NOT_FOUND", "Google 로그인을 쓰지 않습니다.")
    url, cookie = google_oauth.build_start(next)
    response = RedirectResponse(url, status_code=302)
    response.set_cookie(google_oauth.STATE_COOKIE, cookie, max_age=google_oauth.STATE_SECONDS, **_cookie_args())
    return response


@router.get("/google/callback", summary="Google 로그인 콜백")
def google_callback(request: Request, db: DbDep, code: str | None = None, state: str | None = None):
    """Google이 돌려보내는 주소. 성공하면 60초짜리 교환권을 화면에 넘기고, 실패하면 로그인 화면으로 보낸다.

    실패 사유는 화면에 구분해 알리지 않는다(보안 이벤트에만 남긴다).
    """
    if not get_settings().google_enabled:
        raise AppError(404, "NOT_FOUND", "Google 로그인을 쓰지 않습니다.")
    try:
        claims, next_path = google_oauth.finish(code, state, request.cookies.get(google_oauth.STATE_COOKIE))
        user = accounts.login_with_google(db, sub=str(claims["sub"]), email=claims["email"], name=claims.get("name"))
        target = _front(f"/oauth/callback#ticket={google_oauth.make_ticket(user.id)}&next={quote(next_path, safe='')}")
    except google_oauth.OAuthError as exc:
        security_log.record(db, "oauth_login", security_log.BLOCKED, reason=exc.reason)
        target = _front("/login?oauth_error=1")
    except AppError:
        target = _front("/login?oauth_error=1")
    response = RedirectResponse(target, status_code=302)
    response.delete_cookie(google_oauth.STATE_COOKIE, path=_cookie_args()["path"])
    return response


@router.post("/google/exchange", response_model=LoginResponse, summary="Google 로그인 교환권 → 접근 토큰")
def google_exchange(body: TicketExchange, response: Response, db: DbDep):
    user_id = google_oauth.read_ticket(body.ticket)
    user = db.get(User, user_id) if user_id is not None else None
    if user is None or user.status in ("SUSPENDED", "DELETED"):
        security_log.record(db, "oauth_login", security_log.BLOCKED, reason="bad_ticket")
        raise AppError(401, "LOGIN_FAILED", accounts.LOGIN_FAILED_MESSAGE)
    _mark_login(db, user)
    return _login_response(user, response)
