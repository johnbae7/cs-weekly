"""보안 이벤트 기록 (T7-4-4). security_events 저장과 지표 증가를 이 파일 한 곳에서 한다.

- 앱 DB 계정은 security_events에 INSERT 권한만 있다(scripts/db_roles.sql). 그래서 RETURNING이 붙지 않는
  SQL로 넣는다(ORM으로 넣으면 RETURNING id 때문에 SELECT 권한이 필요해 거부된다).
- 문의 원문·개인정보(이메일·이름)·토큰·비밀번호를 넣지 않는다. target은 'user:12' 같은 식별자,
  reason은 아래처럼 정해진 짧은 코드만 쓴다.
"""

from contextvars import ContextVar

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.metrics import SECURITY_EVENTS

ALLOWED = "allowed"
BLOCKED = "blocked"

_INSERT = text(
    "INSERT INTO security_events (user_id, action, target, result, reason, ip) "
    "VALUES (:user_id, :action, :target, :result, :reason, :ip)"
)
# 이 요청의 접속 IP. main.py의 미들웨어가 요청마다 넣는다(로그인·횟수 제한과 같은 규칙, core/rate_limit.client_ip).
# 요청 밖(스크립트·주기 작업)에서는 None이다
current_ip: ContextVar[str | None] = ContextVar("current_ip", default=None)
_MAX = 200


def record(
    db: Session,
    action: str,
    result: str,
    *,
    user_id: int | None = None,
    target: str | None = None,
    reason: str | None = None,
    commit: bool = True,
) -> None:
    """이벤트 1건 저장 + 지표 증가.

    거부 이벤트는 commit=True(기본)로 바로 남긴다. 계정 조치처럼 상태 변경과 함께 남길 때는
    commit=False로 넣고 호출한 쪽이 한 번에 커밋한다.
    """
    db.execute(
        _INSERT,
        {
            "user_id": user_id,
            "action": action[:_MAX],
            "target": target[:_MAX] if target else None,
            "result": result,
            "reason": reason[:_MAX] if reason else None,
            "ip": (current_ip.get() or "")[:64] or None,
        },
    )
    if commit:
        db.commit()
    SECURITY_EVENTS.labels(action, result).inc()
