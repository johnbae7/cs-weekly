"""보고서 생성 흐름 (docs/prd.md 7.1 / T3-1-1, T3-1-2, T3-1-4).

요청(202, GENERATING) → 백그라운드: 집계 → 입력 가드레일 → LLM(실패 전환) → 출력 가드레일 → 판정 → 저장

- 백엔드는 여러 개가 동시에 떠 있다고 본다. 상태는 DB에만 두고, 전환은 조건부 UPDATE로 한다.
- 완료 기록은 status가 GENERATING일 때만 한다(이미 실패 처리된 보고서를 덮어쓰지 않는다).
- 끊긴 보고서: created_at에서 GENERATION_MAX_SECONDS를 넘긴 GENERATING만 주기적으로 실패 처리한다.
  서버 시작 때 전부 실패 처리하지 않는다(다른 서버가 생성 중일 수 있다).
- 다시 생성은 새 보고서(새 행)다.
- LLM에는 상담ID·문의유형·상품명·문의내용·처리내용만 보낸다. 개인정보 열은 DB에서 읽지도 않는다.
"""

import logging
from datetime import timedelta

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core import database
from app.core.config import get_settings
from app.models import Consult, Report, Upload
from app.services import (
    aggregator,
    delivery,
    guardrails,
    llm_client,
    prompting,
    review_rules,
    risk_score,
    security_log,
)
from app.services import issues as issue_service
from app.services.compare import build_metrics

logger = logging.getLogger(__name__)


def create_report(
    db: Session, *, requested_by: int, upload: Upload, compare_upload: Upload | None, extra_request: str | None,
    request_review: bool = False, resubmit_of: int | None = None, retry_of: int | None = None,
) -> Report:
    """생성 입력을 함께 저장한다(0008). resubmit_of·retry_of는 호출한 쪽(라우터)이 검증한 값만 넘긴다."""
    report = Report(
        upload_id=upload.id,
        compare_upload_id=compare_upload.id if compare_upload else None,
        requested_by=requested_by,
        status="GENERATING",
        extra_request=extra_request or None,
        request_review=bool(request_review),
        resubmit_of=resubmit_of,
        retry_of=retry_of,
    )
    db.add(report)
    db.commit()
    return report


def _llm_rows(db: Session, upload_id: int) -> list[dict]:
    """LLM에 보낼 열만 읽는다. 상한을 넘으면 접수 순서대로 고르게 뽑는다."""
    rows = db.execute(
        select(
            Consult.consult_id, Consult.inquiry_type, Consult.product_name, Consult.content, Consult.resolution,
            # 아래 3개 열은 LLM에 보내지 않는다. 본문에 같은 값이 적혀 있으면 가리는 데만 쓴다(T-16)
            Consult.customer_name, Consult.address, Consult.order_no,
        )
        .where(Consult.upload_id == upload_id)
        .order_by(Consult.received_at, Consult.id)
    ).all()
    limit = max(1, get_settings().llm_max_rows)
    if len(rows) > limit:
        step = len(rows) / limit
        rows = [rows[int(i * step)] for i in range(limit)]
    return [
        {
            "consult_id": r.consult_id, "inquiry_type": r.inquiry_type, "product_name": r.product_name,
            "content": r.content, "resolution": r.resolution,
            "private": [r.customer_name, r.address, r.order_no],
        }
        for r in rows
    ]


def _finish(db: Session, report_id: int, values: dict) -> bool:
    """GENERATING일 때만 결과를 기록한다. 이미 다른 상태면 아무것도 바꾸지 않는다."""
    result = db.execute(
        update(Report).where(Report.id == report_id, Report.status == "GENERATING").values(**values)
    )
    db.commit()
    return result.rowcount == 1


def _fail(db: Session, report_id: int) -> None:
    db.rollback()
    _finish(db, report_id, {"status": "GENERATION_FAILED"})


def run_generation(report_id: int, request_review: bool = False, resubmit_note: str | None = None) -> None:
    """백그라운드 작업. 요청과 다른 DB 세션을 쓴다. 예외를 밖으로 내보내지 않는다."""
    database.get_engine()
    with database.SessionLocal() as db:
        try:
            _generate(db, report_id, request_review, resubmit_note=resubmit_note)
        except llm_client.LLMUnavailable:
            logger.warning("보고서 생성 실패: report=%s LLM 업체 모두 실패", report_id)
            _fail(db, report_id)
            _notify_failure(db, report_id)
        except Exception:
            logger.exception("보고서 생성 실패: report=%s", report_id)
            _fail(db, report_id)
            _notify_failure(db, report_id)


def _notify_failure(db: Session, report_id: int) -> None:
    try:
        delivery.notify_requester(db, report_id, "failed")
    except Exception:
        logger.exception("생성 실패 알림을 보내지 못함: report=%s", report_id)
        db.rollback()


def is_previous_period(db: Session, upload: Upload, compare_upload: Upload) -> bool:
    """비교 기준이 대상 바로 앞 기간인가(같은 작성자의 업로드 가운데 둘 사이에 다른 기간이 없다)."""
    if compare_upload.period_end >= upload.period_start:
        return False
    between = db.scalar(
        select(func.count())
        .select_from(Upload)
        .where(
            Upload.uploader_id == upload.uploader_id,
            Upload.week_key.notin_([upload.week_key, compare_upload.week_key]),
            Upload.period_end > compare_upload.period_end,
            Upload.period_end < upload.period_start,
        )
    )
    return between == 0


def _generate(
    db: Session, report_id: int, request_review: bool, notify: bool = True, resubmit_note: str | None = None
) -> None:
    report = db.get(Report, report_id)
    if report is None or report.status != "GENERATING":
        return
    upload = db.get(Upload, report.upload_id)
    compare_upload = db.get(Upload, report.compare_upload_id) if report.compare_upload_id else None
    target = f"report:{report_id}"

    # 3) 집계 (숫자는 여기서만 나온다)
    metrics = build_metrics(db, upload, compare_upload)
    # 급증(R3)은 바로 앞 기간과 비교할 때만 판정한다. 멀리 떨어진 주를 고르면 자연히 늘어난 것까지 급증으로 잡히므로
    # 그때는 숫자와 그래프만 '참고용 비교'로 보여 주고 판정·이슈 등록에는 쓰지 않는다
    reference_only = compare_upload is not None and not is_previous_period(db, upload, compare_upload)
    if metrics["compare"] is not None:
        metrics["compare"]["reference_only"] = reference_only
    metrics["followups"] = issue_service.followups(db)  # 8절: 지난 이슈 후속 상태(코드가 채운다)
    # 담당 부서가 쓴 조치 내용·결과에 개인정보 형태가 있으면 가려서 싣고 R1로 1트랙에 보낸다(F-W3-09-03)
    followup_pii, followup_rows = issue_service.mask_followups(metrics["followups"])
    if followup_pii:
        security_log.record(
            db, "guardrail_mask", security_log.BLOCKED, user_id=report.requested_by, target=target,
            reason=f"followups:{','.join(followup_pii)} rows={followup_rows}", commit=False,
        )

    # 4) 입력 가드레일
    checked = guardrails.check_input(_llm_rows(db, upload.id), report.extra_request)
    # R1(입력): 업로드 때 모든 행을 검사해 둔 기록(consults.pii_kinds)이 있으면 그것으로 판정한다.
    # 기록이 없는 행이 있으면(0009 이전 업로드) 지금처럼 LLM에 보낼 행의 원문으로 판정한다
    stored = db.execute(select(Consult.pii_kinds).where(Consult.upload_id == upload.id)).scalars().all()
    if stored and all(kinds is not None for kinds in stored):
        checked.pii_kinds = sorted({kind for kinds in stored for kind in kinds})
        pii_rows = sum(1 for kinds in stored if kinds)
    else:
        pii_rows = len(checked.pii_consult_ids)
    if checked.extra_request_blocked:
        security_log.record(
            db, "guardrail_input", security_log.BLOCKED, user_id=report.requested_by, target=target,
            reason="extra_request:" + ",".join(checked.extra_request_blocked), commit=False,
        )
    if checked.injection_consult_ids:
        security_log.record(
            db, "guardrail_input", security_log.BLOCKED, user_id=report.requested_by, target=target,
            reason=f"content:{','.join(checked.injection_rules)} rows={len(checked.injection_consult_ids)}", commit=False,
        )
    if checked.pii_kinds:
        security_log.record(
            db, "guardrail_mask", security_log.BLOCKED, user_id=report.requested_by, target=target,
            reason=f"input:{','.join(checked.pii_kinds)} rows={pii_rows}", commit=False,
        )
    db.commit()

    # 위험도(코드 수식, docs/prd.md 7.3.1). R2·R3 판정과 같은 입력을 쓴다. LLM보다 먼저 계산해 6절 설명에 넘긴다.
    # 계산 중 예외가 나면 점수 없이 넘어가고 판정에서 1트랙(CHECK)이 된다
    defects = aggregator.defects_by_product(db, upload.id)
    judge_compare = None if reference_only else metrics["compare"]
    try:
        risk = risk_score.compute(defects, judge_compare)
    except Exception:
        logger.exception("위험도 계산 실패: report=%s", report_id)
        security_log.record(
            db, "risk_score", security_log.BLOCKED, user_id=report.requested_by, target=target,
            reason="compute_error", commit=True,
        )
        risk = None
    risk_for_ai = None
    if risk is not None:
        risk_for_ai = {
            "score": risk.score, "score_text": review_rules.format_score(risk.score), "reason": risk.reason,
            "threshold": get_settings().risk_score_threshold,
        }

    # 5) LLM 호출 (실패 전환). 위험도는 업체가 바뀌어도 코드 값 그대로다
    user_prompt = prompting.build_user_prompt(metrics, checked.rows, checked.extra_request, risk_for_ai)
    provider, raw = llm_client.generate(user_prompt, {"metrics": metrics, "rows": checked.rows, "risk": risk_for_ai})

    # 6) 출력 가드레일 (AI 문장의 숫자는 집계값과 코드 위험도로만 허용)
    valid_ids = set(db.scalars(select(Consult.consult_id).where(Consult.upload_id == upload.id)))
    output = guardrails.check_output(
        raw, valid_ids, metrics,
        risk_score=risk.score if risk else None,
        risk_numbers=(risk.numbers | {float(get_settings().risk_score_threshold)}) if risk else None,
    )
    if output.pii_kinds:
        security_log.record(
            db, "guardrail_mask", security_log.BLOCKED, user_id=report.requested_by, target=target,
            reason="output:" + ",".join(output.pii_kinds), commit=False,
        )
    if output.invalid_evidence_ids or output.number_mismatches or output.week_mentions:
        security_log.record(
            db, "guardrail_output", security_log.BLOCKED, user_id=report.requested_by, target=target,
            reason=f"evidence={len(output.invalid_evidence_ids)} numbers={len(output.number_mismatches)}"
            + (f" weeks={len(output.week_mentions)}" if output.week_mentions else ""),  # 기존 형식은 그대로, 있을 때만 덧붙인다
            commit=False,
        )

    # 7) 판정·트랙
    decision = review_rules.judge(
        input_pii=checked.pii_kinds,
        output_pii=output.pii_kinds,
        followup_pii=followup_pii,
        request_review=request_review,
        resubmit_note=resubmit_note,
        invalid_evidence=len(output.invalid_evidence_ids),
        number_mismatches=len(output.number_mismatches),
        week_mentions=output.week_mentions,
        risk_score=risk.score if risk else None,
        defects_by_product=defects,
        compare=judge_compare,
        injection_found=bool(checked.injection_consult_ids or checked.extra_request_blocked),
    )
    issue_service.mark_this_period(metrics["followups"], decision.issues)  # 8절: 열린 이슈가 이번에도 판정되면 이번 숫자 표시
    # 이슈는 여기서 만들지 않는다. 보고서가 게시될 때(팀장 승인 또는 자동 게시) delivery.publish가 판정 사유로 만든다
    # (검토 대기·반려·시험 보고서에서는 부서 이슈가 생기지 않게, 2026-12-02 팀장 결정)
    result = db.execute(
        update(Report)
        .where(Report.id == report_id, Report.status == "GENERATING")
        .values(
            status=decision.status,
            track=decision.track,
            review_reasons=decision.reasons,
            metrics_json=metrics,
            sections_json=output.sections,
            risk_score=risk.score if risk else None,
            risk_reasons=risk.as_reasons() if risk else [],
            llm_provider=provider,
            # 자동 게시(2트랙)는 승인한 사람이 없으므로 approved_by는 비우고 승인 시각만 남긴다(T7-4-6 보완).
            # 게시 작업이 시작도 못 하고 끊기면 이 시각부터 REDELIVER_STALE_MINUTES 뒤에 재전달로 다시 게시할 수 있다
            **({"approved_at": func.now()} if decision.status == "AUTO_APPROVED" else {}),
        )
    )
    saved = result.rowcount == 1
    if not saved:
        db.rollback()
    else:
        db.commit()
        # 8) 1트랙은 팀장에게 검토·승인 요청 메일, 2트랙은 승인 없이 게시. 메일 실패는 생성 결과를 되돌리지 않는다
        try:
            if decision.track == "AUTO":
                delivery.publish(db, report_id, send_mail=notify)
            elif notify:
                delivery.notify_review_request(db, report_id)
        except Exception:
            logger.exception("생성 뒤 메일·게시 실패: report=%s", report_id)
            db.rollback()
    if not saved:  # 그 사이 정리 작업이 실패 처리했다. 결과를 버린다
        logger.warning("보고서 생성 결과를 버림: report=%s (이미 GENERATING이 아님)", report_id)


def sweep_stale(db: Session) -> int:
    """기준 시간을 넘긴 GENERATING을 GENERATION_FAILED로 바꾼다. 바꾼 건수를 돌려준다."""
    limit = timedelta(seconds=get_settings().generation_max_seconds)
    result = db.execute(
        update(Report)
        .where(Report.status == "GENERATING", Report.created_at < func.now() - limit)
        .values(status="GENERATION_FAILED")
    )
    db.commit()
    return result.rowcount
