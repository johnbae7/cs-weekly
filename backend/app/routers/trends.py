"""추이: API-27 최근 N주 문의 유형·상품 순위 (S6-4)."""

from typing import Annotated

from fastapi import APIRouter, Query

from app.core.errors import AppError
from app.core.permissions import DbDep, UserDep, check_access
from app.models import Report, Upload
from app.schemas.issues import Trends
from app.services import reports as report_service
from app.services import trends as trend_service

router = APIRouter(prefix="/trends", tags=["trends"])

WEEK_KEY = r"^\d{4}-W(0[1-9]|[1-4]\d|5[0-3])$"


@router.get("", response_model=Trends, summary="API-27 순위 추이")
def get_trends(
    user: UserDep,
    db: DbDep,
    weeks: Annotated[int, Query(ge=1, le=12)] = 4,
    until_week: Annotated[str | None, Query(pattern=WEEK_KEY)] = None,
    report_id: Annotated[int | None, Query(ge=1)] = None,
):
    """열람 승인된 계정(ACTIVE)이면 부를 수 있다. 보이는 주는 그 사용자의 보고서 열람 범위와 같다(T-36).
    예외: 경영진은 게시된 모든 주(1·2트랙)의 집계 숫자를 본다(2026-12-07, reports.can_view_overview).

    - until_week(YYYY-Www): 그 주까지의 최근 N주. 형식이 틀리면 400.
    - report_id: 보고서 상세의 추이. 그 보고서를 볼 수 있어야 하고(API-06과 같은 검사), 끝 주는 그 보고서 주,
      끝 주의 숫자는 그 보고서가 쓴 업로드로 계산한다. until_week와 같이 보내면 400.
    """
    check_access(db, user, "trends")
    if report_id is None:
        return Trends(weeks=trend_service.recent_trends(db, weeks, user, until_week=until_week))
    if until_week is not None:
        raise AppError(400, "VALIDATION_ERROR", "기준 주(until_week)와 보고서(report_id)는 하나만 지정할 수 있습니다.")
    target = f"report:{report_id}"
    report = db.get(Report, report_id)
    if report is None:
        # 검토자 말고는 없는 보고서와 볼 수 없는 보고서를 구분해 주지 않는다(T-01, T-32)
        check_access(db, user, "trends", target=target, owned=user.role == "reviewer")
        raise AppError(404, "NOT_FOUND", "보고서를 찾을 수 없습니다.")
    check_access(db, user, "trends", target=target, owned=report_service.can_view(user, report))
    end_upload = db.get(Upload, report.upload_id)
    return Trends(weeks=trend_service.recent_trends(db, weeks, user, end_upload=end_upload))
