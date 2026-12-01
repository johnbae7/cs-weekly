"""권한 검사 (docs/prd.md 4.2). 보호 대상 API는 모두 이 파일의 두 단계만 쓴다.

  current_user(의존성)  1) JWT 확인                         → 401
                        2) 계정 상태와 토큰 버전을 요청마다 DB에서 확인 → 401 (SUSPENDED·DELETED, 로그아웃·비밀번호 변경 전 토큰)
  check_access(함수)    3) 열람 승인 여부(ACTIVE)            → 403
                        4) 역할                              → 403
                        5) 소유·수신 그룹                    → 403
                        6) 보고서·이슈·계정 상태             → 409

- 역할·수신 그룹·계정 상태는 토큰이 아니라 DB 값으로 판단한다.
- PENDING·REJECTED·DISABLED 계정이 부를 수 있는 보호 대상 API는 본인 탈퇴(API-28)와 로그아웃뿐이다
  (allow_unapproved=True는 그 두 API에서만 쓴다. 둘 다 본인 계정·본인 토큰을 버리는 동작이다).
- 거부는 모두 security_events에 기록하고 지표를 올린다. 응답 코드를 바꿀 때(예: 403을 404로 통일)는
  이 파일만 고친다.
"""

from collections.abc import Iterable
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.errors import AppError
from app.core.security import read_access_token
from app.models import User
from app.services import security_log

_bearer = HTTPBearer(auto_error=False)
_BLOCKED_LOGIN_STATUSES = {"SUSPENDED", "DELETED"}

MSG_UNAUTHORIZED = "로그인이 필요합니다."
MSG_NOT_APPROVED = "열람 승인 후 이용할 수 있습니다."
MSG_FORBIDDEN = "권한이 없습니다."
MSG_CONFLICT = "현재 상태에서는 할 수 없는 동작입니다."


DbDep = Annotated[Session, Depends(get_db)]


def current_user(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    db: DbDep,
) -> User:
    """1·2단계. 실패하면 사유를 구분하지 않고 같은 401을 낸다."""
    claims = read_access_token(credentials.credentials) if credentials else None
    if claims is None:
        security_log.record(db, "auth", security_log.BLOCKED, reason="no_token" if not credentials else "bad_token")
        raise AppError(401, "UNAUTHORIZED", MSG_UNAUTHORIZED)
    user_id, issued_at, version = claims
    user = db.get(User, user_id)
    if user is None or user.status in _BLOCKED_LOGIN_STATUSES:
        security_log.record(
            db, "auth", security_log.BLOCKED, user_id=user.id if user else None, reason="account_blocked"
        )
        raise AppError(401, "UNAUTHORIZED", MSG_UNAUTHORIZED)
    if version != user.token_version:  # 로그아웃했거나 비밀번호를 바꾼 뒤의 예전 토큰(T-04)
        security_log.record(db, "auth", security_log.BLOCKED, user_id=user.id, reason="token_revoked")
        raise AppError(401, "UNAUTHORIZED", MSG_UNAUTHORIZED)
    request.state.token_issued_at = issued_at
    return user


UserDep = Annotated[User, Depends(current_user)]


def check_access(
    db: Session,
    user: User,
    action: str,
    *,
    target: str | None = None,
    roles: Iterable[str] | None = None,
    allow_unapproved: bool = False,
    owned: bool | None = None,
    state_ok: bool | None = None,
    state_code: str = "STATE_CONFLICT",
    state_message: str = MSG_CONFLICT,
) -> None:
    """3~6단계를 순서대로 검사한다. 해당 없는 단계는 None으로 두면 건너뛴다.

    owned    : 소유·수신 그룹 검사 결과(작성자는 본인 것, 수신자는 자기 그룹). False면 403
    state_ok : 대상의 상태가 이 동작을 허용하는지. False면 409
    """

    def deny(status_code: int, code: str, message: str, reason: str) -> None:
        security_log.record(db, action, security_log.BLOCKED, user_id=user.id, target=target, reason=reason)
        raise AppError(status_code, code, message)

    if not allow_unapproved and user.status != "ACTIVE":
        deny(403, "NOT_APPROVED", MSG_NOT_APPROVED, f"account_{user.status.lower()}")
    if roles is not None and user.role not in set(roles):
        deny(403, "FORBIDDEN", MSG_FORBIDDEN, "role")
    if owned is False:
        deny(403, "FORBIDDEN", MSG_FORBIDDEN, "ownership")
    if state_ok is False:
        deny(409, state_code, state_message, "state")
