"""보고서 조회 범위 (API-05, 06 / S5-1, S5-3).

- 작성자: 본인이 요청한 보고서
- 검토자: 전체
- 수신자: 게시된(published_at 있음) 보고서 중 자기 그룹이 받는 것. 1트랙은 cs·ops·exec, 2트랙은 cs·ops

이슈·추이 '현황'의 범위는 따로 정한다(can_view_overview). 보고서 본문 열람 범위(can_view)와 섞지 않는다.
"""

from collections import Counter

from sqlalchemy import and_, case, func, literal, or_, select
from sqlalchemy.orm import Session, aliased

from app.models import Report, ReportRead, Upload, User

GROUPS_BY_TRACK = {"REVIEW": ("cs", "ops", "exec"), "AUTO": ("cs", "ops")}  # docs/prd.md 7.4


def _visible(user: User):
    if user.role == "reviewer":
        return literal(True)
    if user.role == "uploader":
        return Report.requested_by == user.id
    tracks = [track for track, groups in GROUPS_BY_TRACK.items() if user.recipient_group in groups]
    return and_(Report.published_at.is_not(None), Report.track.in_(tracks))


def can_view(user: User, report: Report) -> bool:
    if user.role == "reviewer":
        return True
    if user.role == "uploader":
        return report.requested_by == user.id
    return report.published_at is not None and user.recipient_group in GROUPS_BY_TRACK.get(report.track or "", ())


def can_view_overview(user: User) -> bool:
    """이슈·추이 '현황'을 부서·트랙 제한 없이 읽을 수 있는가 (2026-12-07 팀장 결정, 읽기 전용).

    검토자와 경영진(수신자·exec)만 그렇다. 이슈 목록(API-25)과 추이(API-27)가 이 함수 하나를 같이 쓴다.
    - 이슈 목록: 모든 부서의 이슈를 본다. 수정 권한은 그대로다(다른 부서 이슈 변경은 403, routers/issues.py).
    - 추이: 게시된 모든 주(1·2트랙)의 집계 숫자를 본다(T-36 범위 변경).
    - 보고서 본문 열람 범위(can_view)는 바뀌지 않는다. 경영진은 2트랙 보고서를 여전히 열 수 없다.
    """
    return user.role == "reviewer" or (user.role == "recipient" and user.recipient_group == "exec")


def newer_report(db: Session, user: User, report: Report) -> dict | None:
    """이 보고서보다 더 최신인 보고서 하나(없으면 None). 보고서 상세(API-06)의 안내에 쓴다(2026-12-07 팀장 결정).

    - 더 최신: 보고서 번호가 아니라 그 보고서 업로드의 기간 끝(period_end)이 더 늦은 것.
      같은 기간의 다른 보고서(재상신·반려·생성 실패·승인 대기)는 대상이 아니다.
    - 게시된(published_at 있음) 보고서 가운데 보는 사람이 볼 수 있는 것만(_visible, can_view와 같은 범위).
      그래서 경영진에게 2트랙 보고서는, 작성자에게 다른 작성자의 보고서는 안내하지 않는다.
    - 여러 개면 기간이 가장 최근인 것 하나. 같은 기간에 게시된 것이 여럿이면 가장 나중에 게시된 것.
    안내일 뿐 열람을 막지 않는다. 지금 보고서는 그대로 보인다.
    """
    current_end = db.scalar(select(Upload.period_end).where(Upload.id == report.upload_id))
    if current_end is None:
        return None
    row = db.execute(
        select(Report.id, Upload.week_key, Upload.period_start, Upload.period_end)
        .join(Upload, Upload.id == Report.upload_id)
        .where(Report.published_at.is_not(None), _visible(user), Upload.period_end > current_end)
        .order_by(Upload.period_end.desc(), Report.published_at.desc(), Report.id.desc())
        .limit(1)
    ).first()
    if row is None:
        return None
    return {"id": row.id, "week_key": row.week_key, "period_start": row.period_start, "period_end": row.period_end}


RESUBMIT_PREFIX = "반려된 보고서 #"


def resubmit_of(report: Report) -> int | None:
    """반려 뒤 다시 작성한 보고서면 원래 보고서 번호.

    0008 이후 보고서는 reports.resubmit_of 칸(서버가 검증해 저장)을 읽는다. 칸이 비어 있는 예전 보고서는
    판정 사유 R4 문장에 적어 둔 번호를 읽는다(소급하지 않음).
    """
    if report.resubmit_of is not None:
        return report.resubmit_of
    for reason in report.review_reasons or []:
        if isinstance(reason, dict) and reason.get("rule") == "R4":
            detail = reason.get("detail", "")
            if detail.startswith(RESUBMIT_PREFIX):
                number = detail[len(RESUBMIT_PREFIX):].split("을", 1)[0]
                return int(number) if number.isdigit() else None
    return None


def week_versions(db: Session, user: User) -> dict[int, dict]:
    """같은 주(week_key) 안에서 몇 번째 보고서인지(차수, 만든 순서). 게시판이 #번호 대신 '2차'처럼 보여 준다.

    보는 사람이 볼 수 있는 보고서만 센다(작성자에게 다른 작성자의 보고서 수를 드러내지 않게).
    """
    rows = db.execute(
        select(Report.id, Upload.week_key, Upload.period_start, Upload.period_end)
        .join(Upload, Upload.id == Report.upload_id)
        .where(_visible(user))
        .order_by(Report.id)
    ).all()
    totals = Counter(row.week_key for row in rows)
    seen: Counter = Counter()
    versions: dict[int, dict] = {}
    for row in rows:
        seen[row.week_key] += 1
        versions[row.id] = {
            "id": row.id, "version": seen[row.week_key], "week_versions": totals[row.week_key],
            "week_key": row.week_key, "period_start": row.period_start, "period_end": row.period_end,
        }
    return versions


def list_reports(
    db: Session, user: User, *, status: str | None, track: str | None, review_required: bool | None, sort: str
) -> list[dict]:
    read = aliased(ReportRead)
    query = (
        select(Report, Upload.period_start, Upload.period_end, Upload.week_key, read.id.is_not(None).label("is_read"))
        .join(Upload, Upload.id == Report.upload_id)
        .outerjoin(read, and_(read.report_id == Report.id, read.user_id == user.id))
        .where(_visible(user))
    )
    if status:
        query = query.where(Report.status == status)
    if track:
        query = query.where(Report.track == track)
    if review_required is not None:
        is_review = Report.track == "REVIEW"
        query = query.where(is_review if review_required else or_(Report.track.is_(None), Report.track != "REVIEW"))
    if sort == "risk_desc":
        query = query.order_by(case((Report.risk_score.is_(None), 1), else_=0), Report.risk_score.desc(), Report.id.desc())
    elif sort == "period_desc":  # 보고서가 다루는 기간이 최근인 것부터(지난 달 보고서를 찾아볼 때)
        query = query.order_by(Upload.period_start.desc(), Report.id.desc())
    else:
        query = query.order_by(Report.created_at.desc(), Report.id.desc())
    rows = db.execute(query).all()
    # 다시 생성 연결(0008 retry_of): 실패 보고서 → 다시 만든 보고서 번호
    retried = dict(
        db.execute(
            select(Report.retry_of, Report.id).where(Report.retry_of.in_([r.id for r, *_ in rows if r.status == "GENERATION_FAILED"]))
        ).all()
    )
    # 다시 작성 연결: 새 보고서에는 원래 번호, 반려된 원래 보고서에는 다시 작성한 보고서 번호(가장 최근 것)
    origin = {r.id: resubmit_of(r) for r, *_ in rows}
    resubmitted_as: dict[int, int] = {}
    for new_id, old_id in sorted(origin.items()):
        if old_id:
            resubmitted_as[old_id] = new_id
    versions = week_versions(db, user)

    def ref(report_id: int | None) -> dict | None:  # 연결된 보고서의 차수·기간(볼 수 없는 보고서면 없음)
        return versions.get(report_id) if report_id else None

    return [
        {
            "id": r.id, "week_key": week_key, "period_start": start, "period_end": end,
            "upload_id": r.upload_id if user.role == "reviewer" or r.requested_by == user.id else None,
            "status": r.status, "track": r.track,
            "review_required": r.track == "REVIEW", "risk_score": r.risk_score, "published_at": r.published_at,
            "is_read": bool(is_read), "rejected_reason": r.rejected_reason,
            "review_rules": list(dict.fromkeys(x["rule"] for x in (r.review_reasons or []) if isinstance(x, dict))),
            "resubmit_of": origin[r.id],
            "resubmitted_as": resubmitted_as.get(r.id),
            "retried_as": retried.get(r.id) if user.role == "reviewer" or r.requested_by == user.id else None,
            "created_at": r.created_at,
            "mock_text": r.llm_provider == "mock",
            "version": versions.get(r.id, {}).get("version", 1),
            "week_versions": versions.get(r.id, {}).get("week_versions", 1),
            "resubmit_of_ref": ref(origin[r.id]),
            "resubmitted_as_ref": ref(resubmitted_as.get(r.id)),
            "retried_as_ref": ref(retried.get(r.id)) if user.role == "reviewer" or r.requested_by == user.id else None,
        }
        for r, start, end, week_key, is_read in rows
    ]


def count_generating(db: Session) -> int:
    return db.scalar(select(func.count()).select_from(Report).where(Report.status == "GENERATING"))
