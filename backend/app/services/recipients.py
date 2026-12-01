"""수신자 허용 목록 관리 (API-11 / T5-5-1). 메일은 이 목록의 active 주소로만 나간다.

PUT은 목록 전체를 바꾼다: 보낸 항목은 이메일 기준으로 넣거나 고치고, 빠진 주소는 지우지 않고 active=false로 둔다
(앱 DB 계정에 DELETE 권한이 없고, 전달 이력이 그 행을 가리키기 때문이다).
"""

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models import Recipient, User
from app.services import security_log


def list_recipients(db: Session) -> list[Recipient]:
    return list(db.scalars(select(Recipient).order_by(Recipient.recipient_group, Recipient.id)))


def replace_recipients(db: Session, actor: User, items: list[dict]) -> list[Recipient]:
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
