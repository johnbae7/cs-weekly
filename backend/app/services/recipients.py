"""수신자 허용 목록 관리 (API-11 / T5-5-1). 메일은 이 목록의 active 주소로만 나간다.

PUT은 목록 전체를 바꾼다: 보낸 항목은 이메일 기준으로 넣거나 고치고, 빠진 주소는 지우지 않고 active=false로 둔다
(앱 DB 계정에 DELETE 권한이 없고, 전달 이력이 그 행을 가리키기 때문이다).
"""

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError
from app.models import Recipient, User
from app.services import security_log


def list_recipients(db: Session) -> list[Recipient]:
    return list(db.scalars(select(Recipient).order_by(Recipient.recipient_group, Recipient.id)))


def _check_domains(db: Session, actor: User, items: list[dict]) -> None:
    """허용 도메인이 설정돼 있으면 그 밖의 주소는 목록에 넣지 못한다(T-21: 검토자 계정이 탈취돼도 외부로 못 보내게)."""
    allowed = {d.strip().lower() for d in get_settings().mail_allowed_domains.split(",") if d.strip()}
    if not allowed:
        return
    outside = [item["email"] for item in items if item["active"] and item["email"].rsplit("@", 1)[-1] not in allowed]
    if outside:
        security_log.record(
            db, "recipients_update", security_log.BLOCKED, user_id=actor.id, reason=f"domain_not_allowed={len(outside)}"
        )
        raise AppError(400, "DOMAIN_NOT_ALLOWED", "허용된 도메인의 이메일만 수신자로 넣을 수 있습니다.")


def replace_recipients(db: Session, actor: User, items: list[dict]) -> list[Recipient]:
    _check_domains(db, actor, items)
    existing = {r.email: r for r in db.scalars(select(Recipient))}
    keep = set()
    for item in items:
        keep.add(item["email"])
        row = existing.get(item["email"])
        if row is None:
            db.add(Recipient(**item))
        else:
            row.recipient_group, row.name, row.active = item["recipient_group"], item["name"], item["active"]
    dropped = [email for email in existing if email not in keep]
    if dropped:
        db.execute(update(Recipient).where(Recipient.email.in_(dropped)).values(active=False))
    security_log.record(
        db, "recipients_update", security_log.ALLOWED, user_id=actor.id,
        reason=f"items={len(items)} deactivated={len(dropped)}", commit=False,
    )
    db.commit()
    return list_recipients(db)
