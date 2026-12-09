"""전달·열람: API-10 재전달, API-15 전달 이력, API-22 읽음 기록, API-23 열람 현황, API-24 미열람 재알림.

경로가 /reports/{id}/... 이므로 prefix 없이 전체 경로를 적는다.
"""

from fastapi import APIRouter, BackgroundTasks, Request

from app.core import rate_limit
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.permissions import DbDep, UserDep, check_access
from app.models import Report
from app.schemas.delivery import DeliveryList, Queued, ReadCreated, ReadStatus
from app.services import delivery, reads, security_log
from app.services import reports as report_service

router = APIRouter(tags=["deliveries"])


def _for_reviewer(db, user, report_id: int, action: str) -> Report:
    """검토자 전용: 역할(403) → 존재(404)."""
    check_access(db, user, action, target=f"report:{report_id}", roles=["reviewer"])
    report = db.get(Report, report_id)
    if report is None:
        raise AppError(404, "NOT_FOUND", "보고서를 찾을 수 없습니다.")
    return report


def _not_mock(db, user, action: str, report: Report) -> None:
    """시험용 문장(mock) 보고서는 수신자에게 다시 보내지 않는다(409 MOCK_REPORT, T7-4-10).

    가짜 업체의 정해진 문장이 실제 보고서처럼 수신자에게 나가지 않게 한다. 숫자는 실제 집계라 화면에서는 볼 수 있다.
    """
    check_access(
        db, user, action, target=f"report:{report.id}", state_ok=not delivery.is_mock(report),
        state_code="MOCK_REPORT", state_message=delivery.MOCK_RESEND_BLOCKED,
    )


def _mail_interval(db, user, action: str, report_id: int) -> None:
    """같은 보고서의 재알림을 잇달아 누르지 못하게 한다(발신 계정 보호: T-23).

    재전달(API-10)은 묶지 않는다. 이미 받은 수신자에게는 다시 보내지 않아 중복이 없고, 실패 뒤 바로 다시 시도할 수 있어야 한다.
    """
    seconds = get_settings().remind_min_interval_seconds
    if not rate_limit.allow("remind", str(report_id), 1, seconds):
        security_log.record(db, action, security_log.BLOCKED, user_id=user.id, target=f"report:{report_id}", reason="rate_limit")
        raise rate_limit.too_many(f"같은 보고서의 재알림은 {max(1, seconds // 60)}분에 한 번만 보낼 수 있습니다.")


@router.post("/reports/{report_id}/deliveries", status_code=202, response_model=Queued, summary="API-10 링크 메일 전달·재전달")
async def redeliver(report_id: int, request: Request, user: UserDep, db: DbDep, tasks: BackgroundTasks):
    """아직 받지 못한 수신자에게 링크 메일을 다시 보낸다. 승인 전 보고서는 409이고 메일이 나가지 않는다(A4-1).

    시험용 문장(mock) 보고서는 409 MOCK_REPORT다(T7-4-10). 게시가 끝난(DELIVERED·DELIVERY_FAILED) 보고서만 받는다. 승인 직후 게시 중(APPROVED·AUTO_APPROVED)에는 409다(F-W3-01).
    다만 게시 시각이 REDELIVER_STALE_MINUTES(기본 10분)보다 오래됐는데 아직 게시 중이면 끊긴 게시로 보고 받는다(T7-4-6):
    발송 기록이 하나도 없는 수신자에게만 이어서 보낸다. 게시 시각이 비어 있으면(승인 직후 끊김) 승인 시각이
    설정 분보다 오래됐을 때 게시를 다시 실행한다(게시 선점은 publish의 조건부 UPDATE로 한 번만).

    받는 주소는 허용 목록에서만 고른다. 요청 본문에 주소를 넣어도 쓰지 않는다(A4-4).
    """
    target = f"report:{report_id}"
    report = _for_reviewer(db, user, report_id, "delivery")
    _not_mock(db, user, "delivery", report)
    check_access(
        db, user, "delivery", target=target, state_ok=delivery.can_redeliver(db, report),
        state_message=(
            f"게시 중입니다. 게시가 끝난 뒤 다시 시도해 주십시오. 게시 시각(게시가 시작되지 않았으면 승인 시각)에서 "
            f"{get_settings().redeliver_stale_minutes}분이 지나도 끝나지 않으면 재전달로 이어서 보낼 수 있습니다."
            if report.status in delivery.PUBLISHABLE else "게시된 보고서만 재전달할 수 있습니다."
        ),
    )
    if (await request.body()).strip() not in (b"", b"{}", b"null"):
        # 본문은 읽지 않고 버린다. 주소를 끼워 넣으려는 시도일 수 있어 기록만 남긴다
        security_log.record(db, "delivery", security_log.BLOCKED, user_id=user.id, target=target, reason="body_ignored")
    queued = len(delivery.pending_recipients(db, report))
    tasks.add_task(delivery.run_redeliver, report_id)
    return Queued(queued=queued)


@router.get("/reports/{report_id}/deliveries", response_model=DeliveryList, summary="API-15 전달 이력")
def list_deliveries(report_id: int, user: UserDep, db: DbDep):
    _for_reviewer(db, user, report_id, "delivery_list")
    return DeliveryList(items=delivery.list_deliveries(db, report_id))


@router.post("/reports/{report_id}/reads", status_code=201, response_model=ReadCreated, summary="API-22 읽음 기록")
def mark_read(report_id: int, user: UserDep, db: DbDep):
    """상세 화면을 열 때 본인의 열람을 기록한다. 사용자는 토큰에서 읽는다(다른 사람의 읽음을 만들 수 없다, A4-6)."""
    target = f"report:{report_id}"
    check_access(db, user, "read_mark", target=target, roles=["recipient"])  # 기록 대상은 수신자(잠정, 협의 8)
    report = db.get(Report, report_id)
    # 없는 보고서와 볼 수 없는 보고서(다른 그룹·게시 전)를 구분해 주지 않는다
    check_access(db, user, "read_mark", target=target, owned=report is not None and report_service.can_view(user, report))
    return ReadCreated(report_id=report_id, first_read_at=reads.mark_read(db, user, report_id))


@router.get("/reports/{report_id}/reads", response_model=ReadStatus, summary="API-23 열람 현황")
def read_status(report_id: int, user: UserDep, db: DbDep):
    report = _for_reviewer(db, user, report_id, "read_status")
    return ReadStatus(groups=reads.read_status(db, report))


@router.post("/reports/{report_id}/remind", status_code=202, response_model=Queued, summary="API-24 미열람 재알림")
def remind(report_id: int, user: UserDep, db: DbDep, tasks: BackgroundTasks):
    """미열람자에게만 다시 알린다. 게시 전 보고서는 409, 시험용 문장(mock) 보고서는 409 MOCK_REPORT(T7-4-10)."""
    report = _for_reviewer(db, user, report_id, "remind")
    _not_mock(db, user, "remind", report)
    check_access(
        db, user, "remind", target=f"report:{report_id}", state_ok=report.published_at is not None,
        state_message="게시된 보고서만 다시 알릴 수 있습니다.",
    )
    _mail_interval(db, user, "remind", report_id)
    queued = len(reads.remind_targets(db, report))
    tasks.add_task(reads.run_remind, report_id)
    return Queued(queued=queued)
