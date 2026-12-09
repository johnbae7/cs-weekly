"""보고서: API-04 생성 요청, API-05 목록, API-06 상세, API-07 문장 수정, API-08 승인, API-09 반려."""

from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, BackgroundTasks, Query
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.core import rate_limit
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.permissions import DbDep, UserDep, check_access
from app.models import Report, Upload
from app.schemas.reports import (
    ApproveBody,
    RejectBody,
    ReportAccepted,
    ReportCreate,
    ReportDetail,
    ReportEditBody,
    ReportList,
    ReportStatusResponse,
)
from app.services import delivery, generation, report_builder, review, security_log
from app.services import reports as report_service
from app.services.review_rules import RISK_MAX, r3_types

router = APIRouter(prefix="/reports", tags=["reports"])

ReportStatus = Literal[
    "GENERATING", "GENERATION_FAILED", "PENDING_APPROVAL", "APPROVED", "AUTO_APPROVED", "REJECTED",
    "DELIVERED", "DELIVERY_FAILED",
]


@router.post("", status_code=202, response_model=ReportAccepted, summary="API-04 보고서 생성 요청")
def create_report(body: ReportCreate, user: UserDep, db: DbDep, tasks: BackgroundTasks):
    """업로드와 비교 기준을 골라 생성을 시작한다. 바로 202를 돌려주고 생성은 백그라운드에서 한다.

    - 반려 뒤 다시 작성: resubmit_of(검증한 번호만 저장, 늘 팀장 검토).
    - 생성 실패 뒤 다시 생성: retry_of만 보낸다. 입력(업로드·비교 기준·추가 요청·팀장 검토 요청·재상신 원본)은
      서버가 실패 보고서에서 그대로 가져온다. 작성자 본인의 GENERATION_FAILED 보고서만, 한 번만 된다(두 번째는 409).
    """
    check_access(db, user, "report_create", roles=["uploader"])
    retry = _retry_source(db, user, body.retry_of) if body.retry_of is not None else None
    upload_id = retry.upload_id if retry else body.upload_id
    compare_id = retry.compare_upload_id if retry else body.compare_upload_id
    upload = db.get(Upload, upload_id)
    # 없는 업로드와 남의 업로드를 구분해 주지 않는다(T-01, T-32)
    check_access(
        db, user, "report_create", target=f"upload:{upload_id}",
        owned=upload is not None and upload.uploader_id == user.id,
    )
    compare_upload = None
    if compare_id is not None:
        if compare_id == upload_id:
            raise AppError(400, "VALIDATION_ERROR", "비교 기준은 대상 업로드와 달라야 합니다.")
        compare_upload = db.get(Upload, compare_id)
        check_access(  # 비교 기준도 소유 검사를 한다. 없는 것과 남의 것을 구분해 주지 않는다
            db, user, "report_create", target=f"upload:{compare_id}",
            owned=compare_upload is not None and compare_upload.uploader_id == user.id,
        )
    # 생성 남용 방지(T-20, T-35): 동시에 생성 중인 수와 시간당 요청 수를 묶는다. 다시 생성도 같다
    settings = get_settings()
    generating = db.scalar(
        select(func.count()).select_from(Report).where(Report.requested_by == user.id, Report.status == "GENERATING")
    )
    limit = settings.generation_max_concurrent_per_user
    if (limit > 0 and generating >= limit) or not rate_limit.allow(
        "report_create", str(user.id), settings.generation_max_per_hour, 3600
    ):
        security_log.record(db, "report_create", security_log.BLOCKED, user_id=user.id, reason="rate_limit")
        raise rate_limit.too_many("보고서 생성 요청이 너무 많습니다. 생성 중인 보고서가 끝난 뒤 다시 시도해 주십시오.")
    resubmit_id = retry.resubmit_of if retry else body.resubmit_of
    resubmit_note = _resubmit_note(db, user, resubmit_id, upload) if resubmit_id is not None else None
    request_review = retry.request_review if retry else body.request_review
    try:
        report = generation.create_report(
            db, requested_by=user.id, upload=upload, compare_upload=compare_upload,
            extra_request=retry.extra_request if retry else body.extra_request,
            request_review=request_review, resubmit_of=resubmit_id, retry_of=retry.id if retry else None,
        )
    except IntegrityError:  # 같은 실패 보고서로 동시에 두 번 눌렀다(retry_of UNIQUE)
        db.rollback()
        raise AppError(409, "ALREADY_RETRIED", "이미 다시 생성한 보고서입니다.") from None
    if retry:
        security_log.record(
            db, "report_retry", security_log.ALLOWED, user_id=user.id, target=f"report:{retry.id}",
            reason=f"new=report:{report.id}",
        )
    tasks.add_task(generation.run_generation, report.id, request_review, resubmit_note)
    return ReportAccepted(id=report.id, status=report.status)


def _retry_source(db, user, failed_id: int) -> Report:
    """다시 생성할 실패 보고서. 권한 순서: 403 역할(호출 전) → 403 소유 → 409 상태 → 409 이미 다시 생성함."""
    failed = db.get(Report, failed_id)
    target = f"report:{failed_id}"
    check_access(  # 없는 보고서와 남의 보고서는 같은 403(T-01, T-32)
        db, user, "report_retry", target=target, owned=failed is not None and failed.requested_by == user.id
    )
    check_access(
        db, user, "report_retry", target=target, state_ok=failed.status == "GENERATION_FAILED",
        state_message="생성에 실패한 보고서만 다시 생성할 수 있습니다.",
    )
    already = db.scalar(select(Report.id).where(Report.retry_of == failed.id))
    check_access(
        db, user, "report_retry", target=target, state_ok=already is None, state_code="ALREADY_RETRIED",
        state_message="이미 다시 생성한 보고서입니다. 게시판에서 다시 만든 보고서를 확인하십시오.",
    )
    return failed


def _resubmit_note(db, user, original_id: int, upload: Upload) -> str:
    """다시 작성의 원래 보고서를 확인한다. 본인이 요청한 반려 보고서만 된다.

    없는 보고서와 남의 보고서는 같은 403(T-01, T-32), 반려 상태가 아니면 409.
    돌려주는 문장은 새 보고서의 판정 사유(R4)에 남아 팀장이 이전 반려 사유를 같이 본다.
    """
    original = db.get(Report, original_id)
    target = f"report:{original_id}"
    check_access(
        db, user, "report_resubmit", target=target,
        owned=original is not None and original.requested_by == user.id,
    )
    check_access(
        db, user, "report_resubmit", target=target, state_ok=original.status == "REJECTED",
        state_message="반려된 보고서만 다시 작성할 수 있습니다.",
    )
    # 다시 작성은 같은 주의 보고서를 고쳐 내는 것이다. 다른 주를 고르면 어떤 반려를 고친 것인지 알 수 없다
    original_upload = db.get(Upload, original.upload_id)
    if original_upload.week_key != upload.week_key:
        raise AppError(
            400, "VALIDATION_ERROR",
            f"다시 작성은 반려된 보고서와 같은 주({original_upload.week_key[5:]})의 자료로만 할 수 있습니다.",
        )
    reason = (original.rejected_reason or "").strip()
    if len(reason) > 120:
        reason = reason[:120] + "…"
    # 사람이 읽는 표기: 같은 주 안에서 작성자 본인의 몇 번째 보고서였는지와 반려한 날. 보고서 번호(#)는 쓰지 않는다(2026-12-03).
    # 본인 보고서만 센다: 다른 작성자가 그 주에 보고서를 몇 건 만들었는지 드러나지 않게(T-32)
    # 원래 보고서 번호는 reports.resubmit_of 칸에 저장한다. 예전 문장('반려된 보고서 #N을 …')은 계속 읽는다
    order = db.scalar(
        select(func.count()).select_from(Report).join(Upload, Upload.id == Report.upload_id)
        .where(
            Upload.week_key == original_upload.week_key, Report.id <= original.id,
            Report.requested_by == original.requested_by,
        )
    )
    when = original.rejected_at.astimezone(ZoneInfo("Asia/Seoul")) if original.rejected_at else None
    rejected = f"({when.month}/{when.day} 반려)" if when else "(반려)"
    return f"같은 주 {order}차 보고서{rejected}를 다시 작성함. 이전 반려 사유: {reason or '없음'}"


@router.get("", response_model=ReportList, summary="API-05 보고서 목록")
def list_reports(
    user: UserDep,
    db: DbDep,
    status: ReportStatus | None = None,
    track: Literal["REVIEW", "AUTO"] | None = None,
    review_required: bool | None = None,
    sort: Annotated[Literal["created_desc", "risk_desc", "period_desc"], Query()] = "created_desc",
):
    """게시판 목록. 역할에 따라 결과가 다르다."""
    check_access(db, user, "report_list")
    return ReportList(
        items=report_service.list_reports(db, user, status=status, track=track, review_required=review_required, sort=sort),
        risk_max=RISK_MAX,
        risk_threshold=get_settings().risk_score_threshold,
        r2_min_count=get_settings().r2_min_count,
        r3_increase_rate=get_settings().r3_increase_rate,
        r3_min_count=get_settings().r3_min_count,
    )


@router.get("/{report_id}", response_model=ReportDetail, summary="API-06 보고서 상세")
def get_report(report_id: int, user: UserDep, db: DbDep):
    """보고서 상세. PC 상세 화면과 휴대폰 열람 화면(/view/{id})이 함께 쓴다.

    newer_report: 기간이 더 늦은 게시 보고서가 있으면 그 보고서(없으면 null). 안내일 뿐 이 보고서의 열람은 그대로다.
    """
    target = f"report:{report_id}"
    check_access(db, user, "report_read", target=target)
    report = db.get(Report, report_id)
    if report is None:
        # 전체를 볼 수 있는 검토자 말고는 없는 보고서와 볼 수 없는 보고서를 구분해 주지 않는다(T-01, T-32)
        check_access(db, user, "report_read", target=target, owned=user.role == "reviewer")
        raise AppError(404, "NOT_FOUND", "보고서를 찾을 수 없습니다.")
    check_access(db, user, "report_read", target=target, owned=report_service.can_view(user, report))
    upload = db.get(Upload, report.upload_id)
    compare_upload = db.get(Upload, report.compare_upload_id) if report.compare_upload_id else None
    html = None
    if report.metrics_json:
        html = report_builder.render_report(
            report.metrics_json, report.sections_json, report.risk_score, report.risk_reasons,
            status=report.status, track=report.track, edited=report.edited_by is not None,
        )
    return ReportDetail(
        id=report.id,
        status=report.status,
        track=report.track,
        review_required=report.track == "REVIEW",
        week_key=upload.week_key,
        period_start=upload.period_start,
        period_end=upload.period_end,
        compare_week_key=compare_upload.week_key if compare_upload else None,
        r3_types=r3_types((report.metrics_json or {}).get("compare")),
        compare_period_start=compare_upload.period_start if compare_upload else None,
        compare_period_end=compare_upload.period_end if compare_upload else None,
        metrics_json=report.metrics_json,
        sections_json=report.sections_json,
        report_html=html,
        review_reasons=report.review_reasons or [],
        risk_score=report.risk_score,
        risk_reasons=report.risk_reasons or [],
        rejected_reason=report.rejected_reason,
        published_at=report.published_at,
        redeliver_stale_minutes=get_settings().redeliver_stale_minutes,
        approved_at=report.approved_at,
        mock_text=report.llm_provider == "mock",
        risk_max=RISK_MAX,
        risk_threshold=get_settings().risk_score_threshold,
        # 지난 보고서를 열었을 때의 안내(열람은 막지 않는다). 보는 사람이 볼 수 있는 게시 보고서 가운데서만 고른다
        newer_report=report_service.newer_report(db, user, report),
        **(_inputs(db, user, report) if user.role == "reviewer" or report.requested_by == user.id else {}),
    )


def _inputs(db, user, report: Report) -> dict:
    """다시 작성할 때 채울 이전 입력. 다시 작성한 보고서면 원래 번호도 판정 사유에서 찾아 준다."""
    origin = report_service.resubmit_of(report)
    retried = db.scalar(select(Report.id).where(Report.retry_of == report.id))
    versions = report_service.week_versions(db, user)
    return {
        "upload_id": report.upload_id,
        "compare_upload_id": report.compare_upload_id,
        "extra_request": report.extra_request,
        "resubmit_of": origin,
        "retried_as": retried,
        # 화면이 #번호 대신 '같은 주 N차'로 적을 수 있게(게시판과 같은 기준: 보는 사람이 볼 수 있는 보고서만 센다)
        "version": versions.get(report.id, {}).get("version", 1),
        "week_versions": versions.get(report.id, {}).get("week_versions", 1),
        "resubmit_of_ref": versions.get(origin) if origin else None,
        "retried_as_ref": versions.get(retried) if retried else None,
    }


def _reviewable(db, user, report_id: int, action: str) -> Report:
    """검토자 전용 동작의 공통 검사: 역할(403) → 존재(404) → 상태(409)."""
    target = f"report:{report_id}"
    check_access(db, user, action, target=target, roles=["reviewer"])
    report = db.get(Report, report_id)
    if report is None:
        raise AppError(404, "NOT_FOUND", "보고서를 찾을 수 없습니다.")
    check_access(
        db, user, action, target=target, state_ok=report.status == "PENDING_APPROVAL",
        state_message="팀장 검토 대기 상태의 보고서만 처리할 수 있습니다.",
    )
    return report


@router.patch("/{report_id}", summary="API-07 문장 절 수정")
def edit_report(report_id: int, body: ReportEditBody, user: UserDep, db: DbDep) -> dict:
    """승인 대기 보고서의 문장 절만 고친다. 숫자 절은 받지 않는다. 승인된 보고서는 409(A4-3)."""
    report = _reviewable(db, user, report_id, "report_edit")
    return review.edit_sections(db, user, report, body.sections.model_dump(exclude_unset=True))


@router.post("/{report_id}/approve", response_model=ReportStatusResponse, summary="API-08 승인")
def approve_report(report_id: int, body: ApproveBody, user: UserDep, db: DbDep, tasks: BackgroundTasks):
    """승인하면 게시와 링크 메일 발송이 시작된다. 판정 사유를 확인했다는 표시가 있어야 한다."""
    report = _reviewable(db, user, report_id, "report_approve")
    if not body.reasons_confirmed:
        # 판정 사유 확인 없이 승인을 시도한 기록(보안 1차 검증 기록 보완). 화면은 확인 전 버튼을 막으므로 직접 호출일 수 있다
        security_log.record(
            db, "report_approve", security_log.BLOCKED, user_id=user.id, target=f"report:{report_id}",
            reason="reasons_not_confirmed",
        )
        raise AppError(400, "REASONS_NOT_CONFIRMED", "판정 사유를 확인했다고 표시해야 승인할 수 있습니다.")
    review.approve(db, user, report)
    tasks.add_task(delivery.run_publish, report_id)
    return ReportStatusResponse(id=report_id, status="APPROVED")


@router.post("/{report_id}/reject", response_model=ReportStatusResponse, summary="API-09 반려")
def reject_report(report_id: int, body: RejectBody, user: UserDep, db: DbDep):
    report = _reviewable(db, user, report_id, "report_reject")
    reason = body.reason.strip()
    if not reason:
        raise AppError(400, "REASON_REQUIRED", "반려 사유를 입력하십시오.")
    if len(reason) > 500:
        raise AppError(400, "VALIDATION_ERROR", "반려 사유는 500자까지 쓸 수 있습니다.")
    review.reject(db, user, report, reason)
    delivery.notify_requester(db, report_id, "rejected")  # 작성자가 다시 만들 수 있게 알린다
    return ReportStatusResponse(id=report_id, status="REJECTED", rejected_reason=reason)
