"""검토자 2단계 인증 (위협 목록 T-07). 비밀번호가 맞은 뒤 계정 이메일로 6자리 코드를 보내 한 번 더 확인한다.

- 대상: 열람 승인된 검토자(reviewer, ACTIVE)의 비밀번호 로그인. 검토자 계정 하나가 가입 승인·보고서 승인·
  수신자 변경을 모두 가지므로 비밀번호만으로는 들어올 수 없게 한다.
  Google 로그인은 Google이 본인 확인을 하므로 여기서 다시 묻지 않는다.
- DB에 코드를 저장하지 않는다. 짧은 수명의 서명 토큰(ticket)에 코드의 HMAC만 넣는다.
  ticket 내용은 누구나 읽을 수 있지만 서버 비밀값 없이는 HMAC에서 코드를 알아낼 수 없다.
- 틀린 횟수 제한과 한 번 쓴 ticket의 재사용 차단은 프로세스 메모리(core/rate_limit)에서 한다.
- 메일을 실제로 보내지 않는 설정(MAIL_PROVIDER=console)에서는 코드를 서버 로그에 남긴다(로컬 개발용).
"""

import hashlib
import hmac
import logging
import secrets

from app.core import rate_limit
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.security import read_short, sign_short
from app.models import User
from app.services import mailer

logger = logging.getLogger(__name__)
TICKET = "mfa"
FAILED = AppError(401, "MFA_FAILED", "인증 코드가 올바르지 않거나 만료되었습니다. 다시 로그인해 주십시오.")


def required_for(user: User) -> bool:
    return get_settings().mfa_reviewer_enabled and user.role == "reviewer" and user.status == "ACTIVE"


def _mac(jti: str, user_id: int, code: str) -> str:
    key = get_settings().jwt_secret.encode()
    return hmac.new(key, f"mfa:{jti}:{user_id}:{code}".encode(), hashlib.sha256).hexdigest()


def mask_email(email: str) -> str:
    local, _, domain = email.partition("@")
    return f"{local[:2]}***@{domain}"


def start(user: User) -> dict:
    """코드를 만들어 메일로 보내고 ticket을 돌려준다. 메일을 보내지 못하면 503."""
    settings = get_settings()
    code = f"{secrets.randbelow(1_000_000):06d}"
    jti = secrets.token_urlsafe(12)
    seconds = settings.mfa_code_minutes * 60
    ticket = sign_short(TICKET, {"sub": str(user.id), "jti": jti, "mac": _mac(jti, user.id, code)}, seconds)
    html = (
        "<p>CS처리 위클리 로그인 인증 코드입니다.</p>"
        f'<p style="font-size:24px;font-weight:700;letter-spacing:4px">{code}</p>'
        f"<p>{settings.mfa_code_minutes}분 안에 로그인 화면에 입력해 주십시오. "
        "본인이 로그인하지 않았다면 비밀번호를 바꿔 주십시오.</p>"
    )
    try:
        mailer.send(user.email, "[CS처리 위클리] 로그인 인증 코드", html, auth=True)
    except mailer.MailError:
        raise AppError(503, "MFA_MAIL_FAILED", "인증 코드 메일을 보내지 못했습니다. 잠시 후 다시 시도해 주십시오.") from None
    if mailer.provider_for(auth=True) != "smtp":
        logger.warning("[개발용] 메일을 보내지 않는 설정이라 2단계 인증 코드를 로그에 남깁니다: user=%s code=%s", user.id, code)
    return {"ticket": ticket, "sent_to": mask_email(user.email), "expires_in": seconds}


def ticket_user_id(ticket: str) -> int | None:
    """서명이 맞고 만료되지 않은 ticket이면 그 ticket의 사용자 id. 아니면 None.

    코드가 틀렸을 때 '누구의 로그인 시도였는지'를 보안 기록에 남기는 데만 쓴다(인증 판단에는 쓰지 않는다).
    """
    claims = read_short(TICKET, ticket)
    try:
        return int(claims["sub"]) if claims else None
    except (KeyError, TypeError, ValueError):
        return None


def verify(ticket: str, code: str) -> int:
    """맞으면 사용자 id. 틀리거나 만료·재사용이면 MFA_FAILED(사유를 구분해 알리지 않는다)."""
    claims = read_short(TICKET, ticket)
    if not claims or not claims.get("jti") or not claims.get("mac"):
        raise FAILED
    jti, user_id = str(claims["jti"]), int(claims["sub"])
    if not rate_limit.allow("mfa_try", jti, get_settings().mfa_max_attempts, 3600):
        raise FAILED  # 한 ticket으로 여러 번 틀리면 그 ticket은 버린다
    if not hmac.compare_digest(_mac(jti, user_id, code), str(claims["mac"])):
        raise FAILED
    if not rate_limit.allow("mfa_used", jti, 1, 3600):  # 한 번 쓴 ticket은 다시 쓰지 못한다
        raise FAILED
    return user_id
