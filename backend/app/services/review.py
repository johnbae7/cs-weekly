"""검토: 문장 절 수정, 승인, 반려 (API-07, 08, 09 / T4-4-2, T4-4-3).

- 문장 절(summary, complaints, next_actions, comparison_text)만 고친다. 숫자 절(metrics_json)은 건드리지 않는다.
- 고친 문장도 출력 가드레일을 다시 거친다(잠정, 협의 9): 개인정보 형태는 가리고, 집계값에 없는 숫자는 거부한다.
- 상태 전환은 조건부 UPDATE로 하고 영향 행이 0이면 409(중복 승인·이미 처리된 보고서).
"""

from sqlalchemy import func, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError
from app.models import Report, User
from app.services import guardrails, security_log

MAX_LINE = 500
MAX_ACTIONS = 5


def _conflict() -> AppError:
    return AppError(409, "STATE_CONFLICT", "팀장 검토 대기 상태의 보고서만 처리할 수 있습니다.")


def edit_sections(db: Session, reviewer: User, report: Report, changes: dict) -> dict:
    current = dict(report.sections_json or {})
    kinds: set[str] = set()

    def clean(text: str) -> str:
        masked, found = guardrails.mask_pii(text.strip())
        kinds.update(k for k in found if k in guardrails.R1_KINDS)
        return masked

    if changes.get("summary") is not None:
        lines = [clean(line) for line in changes["summary"].split("\n") if line.strip()]
        current["summary"] = "\n".join(lines[:3])
    if changes.get("complaints") is not None:
        existing = current.get("complaints") or []
        if len(changes["complaints"]) != len(existing):
            raise AppError(400, "VALIDATION_ERROR", "주요 불만 항목은 개수를 바꿀 수 없습니다. 문장만 고칠 수 있습니다.")
        current["complaints"] = [
            {"title": clean(new["title"]), "detail": clean(new["detail"]), "evidence_ids": old.get("evidence_ids", [])}
            for new, old in zip(changes["complaints"], existing, strict=True)  # 근거 상담ID는 그대로 둔다
        ]
    if changes.get("next_actions") is not None:
        current["next_actions"] = [clean(a) for a in changes["next_actions"] if a.strip()][:MAX_ACTIONS]
    if "comparison_text" in changes and changes["comparison_text"] is not None:
        current["comparison_text"] = clean(changes["comparison_text"]) or None

    texts = [
        current.get("summary") or "", current.get("comparison_text") or "", *(current.get("next_actions") or []),
        *[c["title"] + " " + c["detail"] for c in current.get("complaints") or []],
    ]
    # 허용값: 집계값 + 코드 위험도(점수, 근거 문자열의 숫자, 기준값). '위험도 N점'은 코드 점수와 같아야 한다
    extra = {float(get_settings().risk_score_threshold)}
    if report.risk_score is not None:
        extra.add(float(report.risk_score))
    for item in report.risk_reasons or []:
        if isinstance(item, dict):
            extra |= guardrails.numbers_in(str(item.get("reason") or ""))
    wrong = guardrails.check_numbers(guardrails.without_risk_mentions(texts), report.metrics_json or {}, extra)
    wrong += guardrails.check_risk_mentions(texts, report.risk_score)
    if wrong:
        raise AppError(
            400, "NUMBER_MISMATCH",
            "집계값과 다른 숫자가 있어 저장하지 않았습니다: " + ", ".join(dict.fromkeys(wrong)),
        )

    weeks = guardrails.week_mentions(texts)  # 생성 때와 같은 규칙: 주차는 제목에 표시되므로 문장에 쓰지 않는다
    if weeks:
        raise AppError(
            400, "VALIDATION_ERROR",
            "문장에 주차 표현이 있어 저장하지 않았습니다(주차는 제목에 표시됩니다): " + ", ".join(dict.fromkeys(weeks)),
        )

    values = {"sections_json": current, "edited_by": reviewer.id, "edited_at": func.now()}  # '팀장이 일부 수정함'(0008)
    if kinds:  # 고친 문장에 개인정보 형태가 있었다: 가린 채 저장하고 R1 사유를 남긴다
        reasons = list(report.review_reasons or [])
        if not any(r.get("rule") == "R1" for r in reasons if isinstance(r, dict)):
            reasons.insert(0, {"rule": "R1", "detail": "수정한 문장에서 민감정보 형태 발견(가림)"})
            values["review_reasons"] = reasons
    result = db.execute(
        update(Report).where(Report.id == report.id, Report.status == "PENDING_APPROVAL").values(**values)
    )
    if result.rowcount == 0:
        db.rollback()
        raise _conflict()
    if kinds:
        security_log.record(
            db, "guardrail_mask", security_log.BLOCKED, user_id=reviewer.id, target=f"report:{report.id}",
            reason="edit:" + ",".join(sorted(kinds)), commit=False,
        )
    security_log.record(db, "report_edit", security_log.ALLOWED, user_id=reviewer.id, target=f"report:{report.id}", commit=False)
    db.commit()
    return current


def approve(db: Session, reviewer: User, report: Report) -> None:
    result = db.execute(
        update(Report)
        .where(Report.id == report.id, Report.status == "PENDING_APPROVAL")
        .values(status="APPROVED", approved_by=reviewer.id, approved_at=func.now())
    )
    if result.rowcount == 0:
        db.rollback()
        raise _conflict()
    security_log.record(db, "report_approve", security_log.ALLOWED, user_id=reviewer.id, target=f"report:{report.id}", commit=False)
    db.commit()


def reject(db: Session, reviewer: User, report: Report, reason: str) -> None:
    result = db.execute(
        update(Report)
        .where(Report.id == report.id, Report.status == "PENDING_APPROVAL")
        .values(status="REJECTED", rejected_reason=reason, rejected_by=reviewer.id, rejected_at=func.now())
    )
    if result.rowcount == 0:
        db.rollback()
        raise _conflict()
    security_log.record(db, "report_reject", security_log.ALLOWED, user_id=reviewer.id, target=f"report:{report.id}", commit=False)
    db.commit()
