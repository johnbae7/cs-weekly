"""게시와 메일 전달 (docs/prd.md 7.1의 8·9번, 7.4 / T4-4-1, T4-5-1, T5-2-1).

- publish(): 승인된(APPROVED) 또는 자동 게시(AUTO_APPROVED) 보고서를 게시하고 수신자에게 링크 메일을 보낸다.
  1트랙은 cs·ops·exec, 2트랙은 cs·ops. 결과를 deliveries에 남기고 DELIVERED 또는 DELIVERY_FAILED로 바꾼다.
- 전달 가드레일: ① 보고서 상태 확인 ② 수신 주소는 recipients의 active 행만(요청에 든 주소는 쓰지 않는다)
  ③ 같은 이메일의 계정이 DISABLED·SUSPENDED이면 제외(통제 2)
- 팀장 메일(검토·승인 요청, 자동 게시 알림)은 활성 검토자 계정의 이메일로 보낸다(부록 C).
- 메일 실패는 보고서 생성·승인을 되돌리지 않는다. 게시는 유지하고 이력에 FAILED로 남긴다.
"""

import logging
from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy import func, insert, select, update
from sqlalchemy.orm import Session

from app.core import database
from app.core.config import get_settings
from app.models import Delivery, Issue, Recipient, Report, Upload, User
from app.models.enums import DELIVERY_ERROR_MAX
from app.services import guardrails, mailer, report_builder, security_log
from app.services import issues as issue_service
from app.services.issues import DEPARTMENT_LABEL
from app.services.reports import GROUPS_BY_TRACK

logger = logging.getLogger(__name__)
KST = ZoneInfo("Asia/Seoul")
PUBLISHABLE = ("APPROVED", "AUTO_APPROVED")
# 같은 이메일의 계정이 이 상태면 수신자 목록에 켜져 있어도 보내지 않는다.
# 승인 전·거절은 팀장이 열람을 허락하지 않은 계정이다(2026-12-03 추가). 계정이 없는 주소는 목록만으로 받는다
BLOCKED_ACCOUNT_STATUSES = ("DISABLED", "SUSPENDED", "PENDING", "REJECTED")


def _md(day) -> str:
    return f"{day.month}/{day.day}"


def _context(db: Session, report: Report, upload: Upload) -> dict:
    metrics, sections = report.metrics_json or {}, report.sections_json or {}
    approver = db.get(User, report.approved_by) if report.approved_by else None
    return {
        "week_key": upload.week_key,
        "period_start": upload.period_start.isoformat(),
        "period_end": upload.period_end.isoformat(),
        "summary_lines": [line for line in (sections.get("summary") or "").split("\n") if line.strip()][:3],
        "kpi": metrics.get("kpi", {"total": 0, "completion_rate": None, "pending": 0}),
        "track": report.track,
        "risk_score": report.risk_score,  # 화면·보고서와 같은 코드 수식 점수
        # 코드 위험도 근거(2026-12-01 이후 형식에만 s_r2가 있다). 예전 AI 근거는 메일에 넣지 않는다
        "risk_reason": next(
            (r.get("reason") for r in (report.risk_reasons or []) if isinstance(r, dict) and "s_r2" in r), None
        ),
        "reasons": [r for r in (report.review_reasons or []) if isinstance(r, dict)],
        "issues": [
            {"title": title, "department": DEPARTMENT_LABEL.get(department, department)}
            for title, department in db.execute(
                select(Issue.title, Issue.department).where(Issue.report_id == report.id).order_by(Issue.id)
            )
        ],
        "issues_link": f"{get_settings().app_base_url.rstrip('/')}/issues",
        "link": f"{get_settings().app_base_url.rstrip('/')}/reports/{report.id}",
        "sent_at": datetime.now(KST).strftime("%Y-%m-%d %H:%M"),
        "approved_by": approver.name if approver else None,
        "reminder": False,
        # AI 작성 표시와 게시 방식(화면 보고서와 같은 문장). 검토 요청 메일은 게시 전이라 '팀장 검토 대기'가 된다
        "ai_notice": report_builder.AI_NOTICE,
        "edited_notice": report_builder.EDITED_NOTICE if report.edited_by is not None else None,
        "publish_note": report_builder.publish_note(report.status, report.track),
    }


def view_link(report_id: int) -> str:
    """수신자에게 보내는 열람 전용 화면 주소(2026-12-02). 예전 메일의 /reports/{id}는 화면이 수신자를 여기로 넘긴다."""
    return f"{get_settings().app_base_url.rstrip('/')}/view/{report_id}"


def _subject(upload: Upload, kind: str) -> str:
    return f"[존배몰 CS 주간리포트] {upload.week_key} ({_md(upload.period_start)}~{_md(upload.period_end)}) · {kind}"


def reviewer_emails(db: Session) -> list[str]:
    return list(
        db.scalars(select(User.email).where(User.role == "reviewer", User.status == "ACTIVE").order_by(User.id))
    )


def _notify_reviewers(db: Session, report: Report, upload: Upload, template: str, heading: str, kind: str, label: str) -> int:
    context = _context(db, report, upload) | {"heading": heading, "link_label": label}
    html = mailer.render(template, **context)
    sent = 0
    for email in reviewer_emails(db):
        try:
            mailer.send(email, _subject(upload, kind), html)
            sent += 1
        except mailer.MailError as exc:
            logger.warning("팀장 메일 실패: report=%s reason=%s", report.id, exc)
    return sent


REQUESTER_NOTICES = {
    # event: (제목에 붙는 말, 메일 머리글, 본문 문장, 요약을 보여 줄지)
    "published": ("게시 완료", "보고서 게시 완료", "만드신 보고서가 게시되어 수신자에게 알림이 나갔습니다.", True),
    "rejected": ("반려", "보고서 반려", "팀장이 보고서를 반려했습니다. 사유를 확인하고 필요하면 다시 생성해 주십시오.", False),
    "failed": ("생성 실패", "보고서 생성 실패", "보고서를 만들지 못했습니다. 잠시 후 다시 생성해 주십시오.", False),
}


def notify_requester(db: Session, report_id: int, event: str) -> bool:
    """작성자에게 처리 결과를 메일로 알린다(게시·반려·생성 실패). 보냈으면 True.

    작성자는 수신자 목록에 없어도 자기 보고서의 결과는 알아야 다음 일을 할 수 있다(반려되면 다시 생성).
    받는 주소는 보고서를 요청한 계정의 이메일뿐이다(요청에서 받은 주소를 쓰지 않는다).
    계정이 활성 작성자가 아니면 보내지 않는다. 메일 실패는 처리 결과를 되돌리지 않는다.
    """
    if not get_settings().notify_requester_enabled or event not in REQUESTER_NOTICES:
        return False
    report = db.get(Report, report_id)
    requester = db.get(User, report.requested_by) if report and report.requested_by else None
    if requester is None or requester.status != "ACTIVE" or requester.role != "uploader":
        return False
    upload = db.get(Upload, report.upload_id)
    kind, heading, message, show_summary = REQUESTER_NOTICES[event]
    reason = guardrails.mask_pii(report.rejected_reason)[0] if event == "rejected" and report.rejected_reason else None
    context = _context(db, report, upload) | {
        "heading": heading, "link_label": "보고서 보기", "message": message, "rejected_reason": reason,
        "show_summary": show_summary and bool(report.sections_json),
    }
    try:
        mailer.send(requester.email, _subject(upload, kind), mailer.render("requester_notice", **context))
        return True
    except mailer.MailError as exc:
        logger.warning("작성자 알림 메일 실패: report=%s reason=%s", report.id, exc)
        return False


def notify_review_request(db: Session, report_id: int) -> int:
    """1트랙: 승인 대기가 되면 팀장에게 검토·승인 요청 메일."""
    report = db.get(Report, report_id)
    if report is None or report.status != "PENDING_APPROVAL":
        return 0
    upload = db.get(Upload, report.upload_id)
    return _notify_reviewers(db, report, upload, "approval_request", "검토·승인 요청", "검토 요청", "보고서 검토하기")


def allowed_recipients(db: Session, track: str | None) -> list[Recipient]:
    """전달 가드레일 ②③: 허용 목록의 active 주소 중, 계정이 비활성·중지·승인 전·거절이 아닌 것."""
    groups = GROUPS_BY_TRACK.get(track or "", ())
    blocked = select(User.email).where(User.status.in_(BLOCKED_ACCOUNT_STATUSES))
    return list(
        db.scalars(
            select(Recipient)
            .where(Recipient.active.is_(True), Recipient.recipient_group.in_(groups), Recipient.email.not_in(blocked))
            .order_by(Recipient.recipient_group, Recipient.id)
        )
    )


def send_to_recipients(db: Session, report: Report, upload: Upload, recipients: list[Recipient], *, reminder: bool) -> int:
    """링크 메일을 보내고 deliveries에 남긴다. 실패 건수를 돌려준다. 커밋은 호출한 쪽이 한다."""
    context = _context(db, report, upload) | {
        "heading": "CS 주간 보고서 다시 알림" if reminder else "CS 주간 보고서",
        "link_label": "보고서 보기",
        "reminder": reminder,
        # 수신자 링크는 열람 전용 화면(휴대폰 우선). 팀장·작성자 메일은 검토·다시 작성을 해야 하므로 상세 화면 그대로
        "link": view_link(report.id),
    }
    html = mailer.render("report", **context)
    subject = _subject(upload, "다시 알림" if reminder else "게시")
    rows, failed = [], 0
    for recipient in recipients:
        try:
            mailer.send(recipient.email, subject, html)
            rows.append({"status": "SENT", "error": None})
        except mailer.MailError as exc:
            failed += 1
            rows.append({"status": "FAILED", "error": str(exc)[:DELIVERY_ERROR_MAX]})
        rows[-1] |= {"report_id": report.id, "recipient_id": recipient.id, "email": recipient.email}
    if rows:
        db.execute(insert(Delivery), rows)
        db.flush()
    return failed


def publish(db: Session, report_id: int, *, send_mail: bool = True) -> str | None:
    """게시하고 링크 메일을 보낸다. 바뀐 상태를 돌려준다(게시할 수 없는 상태면 None).

    send_mail=False: 게시만 하고 메일은 보내지 않는다. 지난 기간 보고서를 한꺼번에 만드는 스크립트 전용이다
    (수십 통이 한 번에 나가지 않게). 서비스의 요청 경로에서는 쓰지 않는다.
    """
    # 가드레일 ①: 상태가 맞을 때만 게시 시각을 찍는다. 승인 전 보고서는 여기서 걸러진다
    first = db.execute(
        update(Report)
        .where(Report.id == report_id, Report.status.in_(PUBLISHABLE), Report.published_at.is_(None))
        .values(published_at=func.now())
    )
    if first.rowcount == 0:
        # 게시를 먼저 차지한 작업만 발송한다(F-W3-01). 이미 게시 시각이 찍혔으면 다른 작업이 보내는 중이거나 보냈다.
        # 여기서 또 보내면 같은 수신자에게 메일이 두 번 나간다
        db.commit()
        report = db.get(Report, report_id)
        if report is not None:
            db.refresh(report)
        if report is None or report.status not in PUBLISHABLE:
            state = report.status if report else "missing"
            security_log.record(db, "delivery", security_log.BLOCKED, target=f"report:{report_id}", reason=f"state {state}")
        return None
    # 이슈는 처음 게시될 때 판정 사유(R2·R3)로 만든다. 게시 시각과 같은 트랜잭션(2026-12-02 팀장 결정:
    # 검토 대기·반려·시험 보고서에서는 담당 부서 이슈가 생기지 않게)
    issue_service.register_for_report(db, report_id)
    db.commit()
    report = db.get(Report, report_id)
    db.refresh(report)
    upload = db.get(Upload, report.upload_id)
    recipients = allowed_recipients(db, report.track) if send_mail else []
    failed = send_to_recipients(db, report, upload, recipients, reminder=False)
    new_status = "DELIVERY_FAILED" if failed else "DELIVERED"
    result = db.execute(
        update(Report).where(Report.id == report_id, Report.status.in_(PUBLISHABLE)).values(status=new_status)
    )
    db.commit()
    if result.rowcount == 0:  # 다른 서버가 먼저 끝냈다
        return None
    if report.track == "AUTO" and send_mail:  # 2트랙: 팀장에게 자동 게시 알림
        db.refresh(report)
        _notify_reviewers(db, report, upload, "auto_published", "자동 게시 알림", "자동 게시 알림", "보고서 보기")
    if send_mail:
        notify_requester(db, report_id, "published")
    logger.info("게시: report=%s recipients=%s failed=%s", report_id, len(recipients), failed)
    return new_status


def run_publish(report_id: int) -> None:
    """백그라운드 작업(승인 직후). 요청과 다른 DB 세션을 쓴다."""
    database.get_engine()
    with database.SessionLocal() as db:
        try:
            publish(db, report_id)
        except Exception:
            logger.exception("게시 실패: report=%s", report_id)
            db.rollback()


# ── 전달 이력·재전달 (API-15, API-10 / T5-2-3) ──────────────────────────────

# 재전달은 게시가 끝난 보고서만 받는다(F-W3-01). APPROVED·AUTO_APPROVED는 게시 작업이 메일을 보내는 중이라
# 그때 재전달이 끼어들면 같은 수신자에게 두 번 나간다
REDELIVERABLE = ("DELIVERED", "DELIVERY_FAILED")


def list_deliveries(db: Session, report_id: int) -> list[dict]:
    rows = db.execute(
        select(Delivery, Recipient.recipient_group, Recipient.name)
        .outerjoin(Recipient, Recipient.id == Delivery.recipient_id)
        .where(Delivery.report_id == report_id)
        .order_by(Delivery.sent_at.desc(), Delivery.id.desc())
    ).all()
    return [
        {
            "id": d.id, "recipient_group": group, "name": name, "email": d.email, "status": d.status,
            "error": d.error, "sent_at": d.sent_at,
        }
        for d, group, name in rows
    ]


def pending_recipients(db: Session, report: Report) -> list[Recipient]:
    """아직 링크 메일을 받지 못한(SENT 이력이 없는) 허용 수신자. 재전달 대상이다."""
    sent = set(db.scalars(select(Delivery.recipient_id).where(Delivery.report_id == report.id, Delivery.status == "SENT")))
    return [r for r in allowed_recipients(db, report.track) if r.id not in sent]


def redeliver(db: Session, report_id: int) -> int:
    """실패했거나 아직 받지 못한 수신자에게만 다시 보낸다. 보낸(시도한) 건수를 돌려준다.

    수신 주소는 허용 목록에서만 고른다. 상태는 여기서 다시 확인한다(게시가 끝나지 않았으면 아무것도 보내지 않는다).
    대상 계산과 발송은 보고서 행 잠금(SELECT … FOR UPDATE) 안에서 한다(F-W3-01): 재전달이 동시에 두 번 들어와도
    뒤의 것은 앞의 것이 남긴 SENT 이력을 보고 대상을 고르므로 같은 수신자에게 두 번 가지 않는다.
    """
    report = db.execute(
        select(Report).where(Report.id == report_id).with_for_update().execution_options(populate_existing=True)
    ).scalar_one_or_none()
    if report is None or report.status not in REDELIVERABLE:
        db.rollback()
        return 0
    upload = db.get(Upload, report.upload_id)
    targets = pending_recipients(db, report)
    send_to_recipients(db, report, upload, targets, reminder=False)
    still_pending = len(pending_recipients(db, report))
    db.execute(
        update(Report)
        .where(Report.id == report_id, Report.status.in_(REDELIVERABLE))
        .values(status="DELIVERY_FAILED" if still_pending else "DELIVERED")
    )
    db.commit()  # 잠금은 여기서 풀린다
    return len(targets)


def run_redeliver(report_id: int) -> None:
    database.get_engine()
    with database.SessionLocal() as db:
        try:
            redeliver(db, report_id)
        except Exception:
            logger.exception("재전달 실패: report=%s", report_id)
            db.rollback()
