"""JWT 발급·확인, 비밀번호 해시 (S1-1, S1-3).

- 비밀번호는 bcrypt 해시로만 저장한다. 평문을 저장·로그에 남기지 않는다.
- 토큰에는 sub(사용자 id)와 발급·만료 시각만 넣는다. 역할·그룹·계정 상태는 요청마다 DB에서 읽는다
  (docs/prd.md 4.2, 부록 A-1). 그래서 중지·삭제는 기존 토큰에도 바로 적용된다(A1-5).
"""

from datetime import UTC, datetime, timedelta

import bcrypt
import jwt

from app.core.config import get_settings

_BCRYPT_MAX_BYTES = 72  # bcrypt는 72바이트까지만 쓴다. 넘으면 거부해 조용히 잘리는 일을 막는다
_ALGORITHM = "HS256"
ACCESS = "access"  # 접근 토큰의 typ. 다른 용도의 서명 토큰과 섞여 쓰이지 않게 구분한다


def password_fits(password: str) -> bool:
    return len(password.encode("utf-8")) <= _BCRYPT_MAX_BYTES


def hash_password(password: str) -> str:
    raw = password.encode("utf-8")
    if len(raw) > _BCRYPT_MAX_BYTES:
        raise ValueError("비밀번호가 너무 깁니다.")
    return bcrypt.hashpw(raw, bcrypt.gensalt()).decode("ascii")


def verify_password(password: str, password_hash: str) -> bool:
    raw = password.encode("utf-8")
    if len(raw) > _BCRYPT_MAX_BYTES:
        return False
    try:
        return bcrypt.checkpw(raw, password_hash.encode("ascii"))
    except ValueError:
        return False


# 없는 이메일로 로그인할 때도 해시 비교를 한 번 해서 응답 시간으로 계정 유무가 드러나지 않게 한다
_DUMMY_HASH = bcrypt.hashpw(b"dummy-password", bcrypt.gensalt()).decode("ascii")


def burn_password_check(password: str) -> None:
    verify_password(password, _DUMMY_HASH)


def create_access_token(
    user_id: int, now: datetime | None = None, version: int = 0, expires_at: int | None = None, typ: str = ACCESS
) -> str:
    """version은 users.token_version. 로그아웃·비밀번호 변경으로 값이 오르면 이전 토큰은 거부된다.

    expires_at을 주면 그 시각에 끝난다(새로고침으로 로그인을 되살릴 때 처음 로그인의 만료를 넘기지 않게).
    typ은 SESSION(새로고침용 쿠키)과 ACCESS(접근 토큰)를 구분한다. 서로 바꿔 쓸 수 없다.
    """
    settings = get_settings()
    issued = now or datetime.now(UTC)
    payload = {
        "sub": str(user_id),
        "ver": version,
        "typ": typ,
        "iat": int(issued.timestamp()),
        "exp": expires_at or int((issued + timedelta(minutes=settings.jwt_expire_minutes)).timestamp()),
    }
    key = settings.session_signing_key if typ == SESSION else settings.jwt_secret
    return jwt.encode(payload, key, algorithm=_ALGORITHM)


SESSION = "session"  # 새로고침해도 로그인을 되살리는 HttpOnly 쿠키의 typ(화면 스크립트는 읽을 수 없다)


def read_session_token(token: str | None) -> tuple[int, int, int] | None:
    """세션 쿠키가 올바르면 (사용자 id, 토큰 버전, 만료 시각), 아니면 None."""
    if not token:
        return None
    try:
        payload = jwt.decode(
            token, get_settings().session_signing_key, algorithms=[_ALGORITHM], options={"require": ["sub", "exp", "iat"]}
        )
        if payload.get("typ") != SESSION:
            return None
        return int(payload["sub"]), int(payload.get("ver", 0)), int(payload["exp"])
    except (jwt.PyJWTError, ValueError, TypeError):
        return None


def read_access_token(token: str) -> tuple[int, int, int] | None:
    """접근 토큰이 올바르면 (사용자 id, 발급 시각, 토큰 버전), 아니면 None.

    서명 오류·만료·형식 오류를 구분해 알리지 않는다. 다른 용도의 서명 토큰(typ이 다른 것)은 받지 않는다.
    """
    try:
        payload = jwt.decode(
            token, get_settings().jwt_secret, algorithms=[_ALGORITHM], options={"require": ["sub", "exp", "iat"]}
        )
        if payload.get("typ") != ACCESS:
            return None
        return int(payload["sub"]), int(payload["iat"]), int(payload.get("ver", 0))
    except (jwt.PyJWTError, ValueError, TypeError):
        return None


def decode_token(token: str) -> int | None:
    claims = read_access_token(token)
    return claims[0] if claims else None


def sign_short(typ: str, data: dict, seconds: int) -> str:
    """용도(typ)가 정해진 짧은 수명 서명 토큰. Google 로그인의 상태 쿠키와 교환권에 쓴다."""
    now = datetime.now(UTC)
    payload = {**data, "typ": typ, "iat": int(now.timestamp()), "exp": int((now + timedelta(seconds=seconds)).timestamp())}
    return jwt.encode(payload, get_settings().jwt_secret, algorithm=_ALGORITHM)


def read_short(typ: str, token: str | None) -> dict | None:
    if not token:
        return None
    try:
        payload = jwt.decode(token, get_settings().jwt_secret, algorithms=[_ALGORITHM], options={"require": ["exp"]})
    except jwt.PyJWTError:
        return None
    return payload if payload.get("typ") == typ else None
