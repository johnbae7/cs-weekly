"""열람: 읽음 기록, 그룹별 열람 현황, 미열람 재알림 (API-22, 23, 24 / T5-3-1, T5-4-1).

- 읽음은 토큰의 본인 것만 만든다. 같은 사람이 다시 열어도 첫 시각을 유지한다(중복 없음).
- 열람 현황의 대상(잠정, 협의 7): 그 보고서를 받는 그룹의 ACTIVE 수신자 계정.
- 재알림은 미열람자 중 허용 목록(recipients)에 있는 주소로만 보낸다. 비활성·중지 계정은 대상이 아니다.
"""

import logging
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.core import database
from app.models import Report, ReportRead, Upload, User
from app.services import delivery
from app.services.reports import GROUPS_BY_TRACK

logger = logging.getLogger(__name__)


def mark_read(db: Session, user: User, report_id: int) -> datetime:
    db.execute(
        pg_insert(ReportRead)
        .values(report_id=report_id, user_id=user.id)
        .on_conflict_do_nothing(index_elements=["report_id", "user_id"])
    )
    db.commit()
    return db.scalar(
        select(ReportRead.first_read_at).where(ReportRead.report_id == report_id, ReportRead.user_id == user.id)
    )


def _audience(db: Session, report: Report) -> list[tuple[User, datetime | None]]:
    groups = GROUPS_BY_TRACK.get(report.track or "", ())
    return list(
        db.execute(
            select(User, ReportRead.first_read_at)
            .outerjoin(ReportRead, (ReportRead.user_id == User.id) & (ReportRead.report_id == report.id))
            .where(User.role == "recipient", User.status == "ACTIVE", User.recipient_group.in_(groups))
            .order_by(User.recipient_group, User.id)
        ).all()
    )


def read_status(db: Session, report: Report) -> list[dict]:
    groups = {group: [] for group in GROUPS_BY_TRACK.get(report.track or "", ())}
    for user, first_read_at in _audience(db, report):
        groups[user.recipient_group].append(
            {"name": user.name, "is_read": first_read_at is not None, "first_read_at": first_read_at}
        )
    return [
        {
            "recipient_group": group,
            "total": len(members),
            "read_count": sum(1 for m in members if m["is_read"]),
            "members": members,
        }
        for group, members in groups.items()
    ]


def remind_targets(db: Session, report: Report) -> list:
    """재알림 대상: 미열람자 중 허용 목록에 있는 주소."""
    unread = {user.email for user, first_read_at in _audience(db, report) if first_read_at is None}
    return [r for r in delivery.allowed_recipients(db, report.track) if r.email in unread]


def remind(db: Session, report_id: int) -> int:
    """미열람자에게만 다시 알린다. 보낸(시도한) 건수를 돌려준다. 이력은 deliveries에 남는다."""
    report = db.get(Report, report_id)
    if report is None or report.published_at is None:
        return 0
    targets = remind_targets(db, report)
    if targets:
        delivery.send_to_recipients(db, report, db.get(Upload, report.upload_id), targets, reminder=True)
        db.commit()
    return len(targets)


def run_remind(report_id: int) -> None:
    database.get_engine()
    with database.SessionLocal() as db:
        try:
            remind(db, report_id)
        except Exception:
            logger.exception("재알림 실패: report=%s", report_id)
            db.rollback()
