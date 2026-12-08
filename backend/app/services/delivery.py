"""게시와 메일 전달 (docs/prd.md 7.1의 8·9번, 7.4 / T4-4-1, T4-5-1, T5-2-1).

- publish(): 승인된(APPROVED) 또는 자동 게시(AUTO_APPROVED) 보고서를 게시하고 수신자에게 링크 메일을 보낸다.
  1트랙은 cs·ops·exec, 2트랙은 cs·ops. 결과를 deliveries에 남기고 DELIVERED 또는 DELIVERY_FAILED로 바꾼다.
- 전달 가드레일: ① 보고서 상태 확인 ② 수신 주소는 recipients의 active 행만(요청에 든 주소는 쓰지 않는다)
  ③ 같은 이메일의 계정이 DISABLED·SUSPENDED이면 제외(통제 2)
- 팀장 메일(검토·승인 요청, 자동 게시 알림)은 활성 검토자 계정의 이메일로 보낸다(부록 C).
- 메일 실패는 보고서 생성·승인을 되돌리지 않는다. 게시는 유지하고 이력에 FAILED로 남긴다.
"""

import logging
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, insert, select, update
from sqlalchemy.orm import Session

from app.core import database
from app.core.config import get_settings
from app.models import Delivery, Issue, Recipient, Report, Upload, User
from app.models.enums import DELIVERY_DISPLAY_SENDING, DELIVERY_ERROR_MAX
from app.services import guardrails, mailer, report_builder, security_log
from app.services import issues as issue_service
from app.services.issues import DEPARTMENT_LABEL
from app.services.reports import GROUPS_BY_TRACK

logger = logging.getLogger(__name__)
KST = ZoneInfo("Asia/Seoul")
PUBLISHABLE = ("APPROVED", "AUTO_APPROVED")
# 재전달은 게시가 끝난 보고서만 받는다(F-W3-01). APPROVED·AUTO_APPROVED는 게시 작업이 메일을 보내는 중이라
# 그때 재전달이 끼어들면 같은 수신자에게 두 번 나간다. 예외: 게시 시각이 REDELIVER_STALE_MINUTES보다 오래됐는데
# 아직 게시 중이면 게시가 끊긴 것으로 보고 이어서 보낸다(복구, is_stalled)
REDELIVERABLE = ("DELIVERED", "DELIVERY_FAILED")
# 같은 이메일의 계정이 이 상태면 수신자 목록에 켜져 있어도 보내지 않는다.
# 승인 전·거절은 팀장이 열람을 허락하지 않은 계정이다(2026-12-03 추가). 계정이 없는 주소는 목록만으로 받는다
BLOCKED_ACCOUNT_STATUSES = ("DISABLED", "SUSPENDED", "PENDING", "REJECTED")
# 시험용 문장(mock) 보고서(T7-4-10): AI 대신 가짜 업체가 정해진 문장을 넣은 보고서. 숫자는 실제 집계다.
# 메일에는 이 표시를 넣고, 재전달(API-10)·재알림(API-24)으로 수신자에게 다시 보내지 않는다
MOCK_NOTICE = "시험용 문장으로 만든 보고서입니다. 문장 절은 AI가 아니라 정해진 시험용 문장이고, 숫자는 실제 집계입니다."
MOCK_RESEND_BLOCKED = "시험용 문장으로 만든 보고서는 수신자에게 다시 보낼 수 없습니다(재전달·재알림 불가)."


def is_mock(report: Report) -> bool:
    """AI 대신 가짜 업체(mock)의 시험용 문장이 들어간 보고서인지(API-06 mock_text와 같은 기준)."""
    return report.llm_provider == "mock"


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
        "mock_notice": MOCK_NOTICE if is_mock(report) else None,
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


def _link_mail(db: Session, report: Report, upload: Upload, *, reminder: bool) -> tuple[str, str]:
    """수신자 링크 메일의 (제목, 본문)."""
    context = _context(db, report, upload) | {
        "heading": "CS 주간 보고서 다시 알림" if reminder else "CS 주간 보고서",
        "link_label": "보고서 보기",
        "reminder": reminder,
        # 수신자 링크는 열람 전용 화면(휴대폰 우선). 팀장·작성자 메일은 검토·다시 작성을 해야 하므로 상세 화면 그대로
        "link": view_link(report.id),
    }
    return _subject(upload, "다시 알림" if reminder else "게시"), mailer.render("report", **context)


def send_to_recipients(db: Session, report: Report, upload: Upload, recipients: list[Recipient], *, reminder: bool) -> int:
    """링크 메일을 보내고 deliveries에 남긴다. 실패 건수를 돌려준다. 커밋은 호출한 쪽이 한다.

    모두 보낸 뒤 한 번에 기록하므로 도중에 끊기면 기록이 남지 않는다. 그래서 대상이 발송 기록으로 정해지지 않는
    미열람 재알림(API-24, 대상은 읽음 기록으로 정함)에만 쓴다. 게시·재전달은 수신자별로 기록을 먼저 커밋하는
    _send_one_claimed를 쓴다(T7-4-12).
    """
    subject, html = _link_mail(db, report, upload, reminder=reminder)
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


# 게시가 수신자 한 명에게 보내기 직전에 남기는 기록의 error 값(2026-12-08, T7-4-6). 보낸 뒤 SENT·FAILED로 바꾼다.
# 상태 값(SENT·FAILED)을 늘리지 않으려고(마이그레이션 없이) FAILED + 이 문구로 '보내는 중'을 나타낸다.
# 게시 작업이 보내는 도중 끊기면 이 기록이 남는다: 받았는지 알 수 없으므로 복구 재전달은 이 수신자를 건너뛴다
IN_FLIGHT_ERROR = "발송 결과 확인 전(게시 작업이 보내는 중이었음)"


def _lock(db: Session, report_id: int) -> Report | None:
    """보고서 행 잠금(SELECT … FOR UPDATE). 게시·재전달이 수신자를 고르고 보내는 구간을 서로 막는다."""
    return db.execute(
        select(Report).where(Report.id == report_id).with_for_update().execution_options(populate_existing=True)
    ).scalar_one_or_none()


# 수신자 1명을 차지할 때의 판정 결과(_send_one_claimed). SEND: 기록을 남기고 보낸다, SKIP: 이 사람은 건너뛴다,
# STOP: 보고서가 더 이상 이 작업으로 보낼 상태가 아니므로 남은 수신자도 보내지 않는다
SEND, SKIP, STOP = "send", "skip", "stop"


def _publish_claim(db: Session, report: Report, recipient: Recipient) -> str:
    """게시 작업: 게시 중일 때만, 그 수신자의 발송 기록이 하나도 없을 때만 보낸다(복구 재전달이 먼저 보냈을 수 있다)."""
    if report.status not in PUBLISHABLE:
        return STOP  # 복구 재전달이 게시를 마무리했다
    recorded = db.scalar(
        select(Delivery.id).where(Delivery.report_id == report.id, Delivery.recipient_id == recipient.id).limit(1)
    )
    return SKIP if recorded is not None else SEND


def _redeliver_claim(db: Session, report: Report, recipient: Recipient) -> str:
    """재전달: 잠금 안에서 지금의 상태로 대상(pending_recipients)을 다시 계산해, 그 수신자가 아직 대상일 때만 보낸다.

    동시에 들어온 다른 재전달·게시 작업이 이 수신자에게 '보내는 중' 기록이나 SENT를 먼저 남겼으면 건너뛴다.
    허용 목록에서 빠졌거나 계정이 막힌 수신자도 여기서 빠진다.
    """
    if report.status not in PUBLISHABLE + REDELIVERABLE:
        return STOP
    return SEND if any(r.id == recipient.id for r in pending_recipients(db, report)) else SKIP


def _send_one_claimed(
    db: Session, report_id: int, recipient: Recipient, subject: str, html: str, claim=_publish_claim
) -> bool:
    """수신자 1명 발송(게시 작업·재전달 공용, F-W3-01·T7-4-12). 남은 수신자를 계속 보내도 되면 True, 멈추면 False.

    불변식: ① 메일을 보내기 전에 그 수신자의 '보내는 중' 기록이 커밋되어 있다 ② 보고서 행 잠금을 쥔 구간에서
    mailer.send()를 부르지 않는다. 잠금 안에서 claim으로 보낼지 정하고 기록을 남긴 뒤 커밋(잠금 풀림)하고 보낸다.
    그래서 어디서 끊겨도(MailError가 아닌 예외, 프로세스 종료) 이미 보낸 수신자의 기록이 남아 다음 재전달이
    그 사람을 건너뛴다. 끊긴 순간 보내던 수신자만 '보내는 중'으로 남는다(받았는지 알 수 없음, memo-security 7.7).
    """
    report = _lock(db, report_id)
    decision = STOP if report is None else claim(db, report, recipient)
    if decision != SEND:
        db.commit()
        return decision == SKIP
    row_id = db.scalar(
        insert(Delivery)
        .values(report_id=report_id, recipient_id=recipient.id, email=recipient.email, status="FAILED", error=IN_FLIGHT_ERROR)
        .returning(Delivery.id)
    )
    db.commit()  # 기록을 먼저 커밋하고 잠금을 푼 뒤 보낸다
    try:
        mailer.send(recipient.email, subject, html)
        result = {"status": "SENT", "error": None}
    except mailer.MailError as exc:
        result = {"status": "FAILED", "error": str(exc)[:DELIVERY_ERROR_MAX]}
    db.execute(update(Delivery).where(Delivery.id == row_id).values(**result, sent_at=func.now()))
    db.commit()
    return True


def _unsent(db: Session, report_id: int, recipients: list[Recipient]) -> list[Recipient]:
    sent = set(db.scalars(select(Delivery.recipient_id).where(Delivery.report_id == report_id, Delivery.status == "SENT")))
    return [r for r in recipients if r.id not in sent]


def _settle(db: Session, report_id: int, recipients: list[Recipient] | None = None) -> str | None:
    """잠금 안에서 발송 기록으로 게시 결과(DELIVERED·DELIVERY_FAILED)를 정하고 커밋한다. 바꾸기 전 상태를 돌려준다.

    recipients를 주면 그 목록, 없으면 지금의 허용 수신자 가운데 SENT가 없는 사람이 있으면 DELIVERY_FAILED.
    게시와 복구 재전달이 겹쳐도 각자 보낸 뒤 이 함수를 부르므로, 마지막에 부른 쪽이 모든 기록을 보고 정한다.
    """
    report = _lock(db, report_id)
    if report is None or report.status not in PUBLISHABLE + REDELIVERABLE:
        db.commit()
        return report.status if report else None
    before = report.status
    targets = allowed_recipients(db, report.track) if recipients is None else recipients
    new_status = "DELIVERY_FAILED" if _unsent(db, report_id, targets) else "DELIVERED"
    if new_status != before:
        db.execute(update(Report).where(Report.id == report_id).values(status=new_status))
    db.commit()  # 잠금은 여기서 풀린다
    return before


def _after_publish(db: Session, report_id: int) -> None:
    """게시를 마친 쪽(게시 작업 또는 복구 재전달) 한 곳만 부른다: 2트랙 팀장 알림, 작성자 알림."""
    report = db.get(Report, report_id)
    db.refresh(report)
    upload = db.get(Upload, report.upload_id)
    if report.track == "AUTO":  # 2트랙: 팀장에게 자동 게시 알림
        _notify_reviewers(db, report, upload, "auto_published", "자동 게시 알림", "자동 게시 알림", "보고서 보기")
    notify_requester(db, report_id, "published")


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
    subject, html = _link_mail(db, report, upload, reminder=False)
    # 수신자마다 잠금 안에서 '보내는 중' 기록을 남긴 뒤 보낸다(T7-4-6). 게시가 끊기면 복구 재전달이 남은 사람에게 잇는다
    for recipient in recipients:
        if not _send_one_claimed(db, report_id, recipient, subject, html):
            break  # 복구 재전달이 게시를 마무리했다
    before = _settle(db, report_id, recipients)
    if before not in PUBLISHABLE:  # 복구 재전달이 먼저 마무리했다(알림도 그쪽이 보냈다)
        return None
    db.refresh(report)
    if send_mail:
        _after_publish(db, report_id)
    logger.info("게시: report=%s recipients=%s status=%s", report_id, len(recipients), report.status)
    return report.status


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

def _db_now(db: Session) -> datetime:
    return db.scalar(select(func.now()))


def _older_than_stale(db: Session, at: datetime | None) -> bool:
    return at is not None and at < _db_now(db) - timedelta(minutes=get_settings().redeliver_stale_minutes)


def is_stalled(db: Session, report: Report) -> bool:
    """게시가 보내는 도중 끊긴 보고서인가: 게시 중(APPROVED·AUTO_APPROVED)이고 게시 시각이 설정 분보다 오래됐다.
    시각은 DB 기준."""
    return report.status in PUBLISHABLE and report.published_at is not None and _older_than_stale(db, report.published_at)


def is_unpublished_stalled(db: Session, report: Report) -> bool:
    """승인 직후 끊긴 보고서인가: 게시 중인데 게시 시각이 비어 있고(게시 작업이 선점도 못 함), 승인 시각
    (approved_at, 자동 게시는 생성이 끝난 시각)이 설정 분보다 오래됐다. 재전달이 게시(publish)를 다시 실행한다."""
    return report.status in PUBLISHABLE and report.published_at is None and _older_than_stale(db, report.approved_at)


def can_redeliver(db: Session, report: Report) -> bool:
    return report.status in REDELIVERABLE or is_stalled(db, report) or is_unpublished_stalled(db, report)


def list_deliveries(db: Session, report_id: int) -> list[dict]:
    rows = db.execute(
        select(Delivery, Recipient.recipient_group, Recipient.name)
        .outerjoin(Recipient, Recipient.id == Delivery.recipient_id)
        .where(Delivery.report_id == report_id)
        .order_by(Delivery.sent_at.desc(), Delivery.id.desc())
    ).all()
    return [
        {
            "id": d.id, "recipient_group": group, "name": name, "email": d.email, "status": display_status(d),
            "error": d.error, "sent_at": d.sent_at,
        }
        for d, group, name in rows
    ]


def is_in_flight(row: Delivery) -> bool:
    """게시 작업이 보내기 직전에 남긴 '보내는 중' 기록인가. DB 상태 값은 FAILED지만 발송 실패가 아니다."""
    return row.status == "FAILED" and row.error == IN_FLIGHT_ERROR


def display_status(row: Delivery) -> str:
    """API-15에 보이는 상태. '보내는 중' 기록은 SENDING으로 보여 실패로 세지 않게 한다(DB 값은 그대로 FAILED).
    DB CHECK 제약(0001 ck_deliveries_status: SENT·FAILED)이 있어 SENDING을 저장하려면 마이그레이션이 필요하다."""
    return DELIVERY_DISPLAY_SENDING if is_in_flight(row) else row.status


def pending_recipients(db: Session, report: Report) -> list[Recipient]:
    """재전달 대상 허용 수신자.

    - 게시가 끝난 보고서(DELIVERED·DELIVERY_FAILED): SENT 기록이 없는 사람. 다만 게시 작업이 지금 보내는 중인 기록
      (IN_FLIGHT_ERROR, 설정 분 안의 것)이 있는 사람은 뺀다(복구 뒤에도 느린 게시가 아직 보내는 중일 수 있다).
    - 게시가 끊긴 보고서(복구): 발송 기록이 하나라도 있는 사람은 뺀다(보내는 중에 끊겨 받았는지 모르는 사람 포함).
    """
    if report.status in PUBLISHABLE:
        done = select(Delivery.recipient_id).where(Delivery.report_id == report.id)
    else:
        cutoff = _db_now(db) - timedelta(minutes=get_settings().redeliver_stale_minutes)
        done = select(Delivery.recipient_id).where(
            Delivery.report_id == report.id,
            (Delivery.status == "SENT") | ((Delivery.error == IN_FLIGHT_ERROR) & (Delivery.sent_at > cutoff)),
        )
    skip = set(db.scalars(done))
    return [r for r in allowed_recipients(db, report.track) if r.id not in skip]


def redeliver(db: Session, report_id: int) -> int:
    """아직 받지 못한 수신자에게만 보낸다. 보내려고 고른 대상 수를 돌려준다.

    반환값의 뜻(로그·시험에서만 쓴다. API-10 응답의 queued는 라우터가 따로 센다):
      - 게시가 끝났거나 끊긴 보고서: 잠금 안에서 고른 대상 후보 수. 수신자마다 다시 판정하므로 실제로 보낸 수보다
        클 수 있다(다른 작업이 먼저 보냈으면 건너뜀). 실패한 발송도 센다
      - 승인 직후 끊김(게시 다시 실행): 지금 허용 수신자 수. publish()의 실제 발송 결과와 무관하다.
        게시를 다른 작업이 먼저 차지했으면 0
      - 재전달할 수 없는 상태: 0

    수신 주소는 허용 목록에서만 고른다. 상태는 여기서 다시 확인한다(게시가 끝났거나 끊긴 보고서만, can_redeliver).
    상태 판정과 대상 후보 계산은 보고서 행 잠금(SELECT … FOR UPDATE) 안에서 하고, 발송은 게시 작업과 같은 수신자별
    방식(_send_one_claimed + _redeliver_claim)으로 한다(F-W3-01, T7-4-6, T7-4-12): 수신자마다 잠금 안에서 아직
    대상인지 다시 보고 '보내는 중' 기록을 커밋한 뒤 잠금 밖에서 보낸다. 재전달이 동시에 두 번 들어와도, 게시 작업이
    아직 돌고 있어도, 도중에 끊겨도 같은 수신자에게 두 번 가지 않는다(끊긴 순간 보내던 1명은 '보내는 중'으로 남음).
    끊긴 게시를 이어서 마무리했으면 게시 작업 대신 팀장·작성자 알림도 보낸다.
    """
    report = _lock(db, report_id)
    if report is None or not can_redeliver(db, report) or is_mock(report):
        # 시험용 문장(mock) 보고서는 다시 보내지 않는다(T7-4-10). API-10은 라우터에서 409 MOCK_REPORT로 먼저 막고,
        # 여기서도 한 번 더 막는다(복구 재전달·게시 다시 실행 경로 포함)
        db.rollback()
        return 0
    if report.published_at is None:
        # 승인 직후 끊김(T7-4-6 보완): 게시를 처음부터 다시 실행한다. 게시 선점은 publish()의 조건부 UPDATE
        # (published_at IS NULL일 때만 찍음) 그대로라 원래 게시 작업이 늦게 돌아도 한쪽만 보낸다
        count = len(allowed_recipients(db, report.track))
        db.rollback()  # 잠금을 풀고 게시에 맡긴다
        logger.warning("승인 뒤 게시가 시작되지 않은 보고서 복구 게시: report=%s", report_id)
        return count if publish(db, report_id) is not None else 0
    recovering = report.status in PUBLISHABLE
    if recovering:
        logger.warning("게시가 끊긴 보고서 복구 재전달: report=%s published_at=%s", report_id, report.published_at)
    upload = db.get(Upload, report.upload_id)
    targets = pending_recipients(db, report)
    subject, html = _link_mail(db, report, upload, reminder=False)
    db.commit()  # 대상 후보만 정하고 잠금을 푼다. 보낼지는 수신자마다 잠금 안에서 다시 판정한다(_redeliver_claim)
    for recipient in targets:
        if not _send_one_claimed(db, report_id, recipient, subject, html, claim=_redeliver_claim):
            break
    before = _settle(db, report_id)  # 상태를 정하고 커밋한다
    if recovering and before in PUBLISHABLE:
        _after_publish(db, report_id)
    return len(targets)


def run_redeliver(report_id: int) -> None:
    database.get_engine()
    with database.SessionLocal() as db:
        try:
            redeliver(db, report_id)
        except Exception:
            logger.exception("재전달 실패: report=%s", report_id)
            db.rollback()
