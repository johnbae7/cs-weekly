"""추이: API-27 최근 N주 문의 유형·상품 순위 (S6-4)."""

from typing import Annotated

from fastapi import APIRouter, Query

from app.core.permissions import DbDep, UserDep, check_access
from app.schemas.issues import Trends
from app.services import trends as trend_service

router = APIRouter(prefix="/trends", tags=["trends"])


@router.get("", response_model=Trends, summary="API-27 순위 추이")
def get_trends(user: UserDep, db: DbDep, weeks: Annotated[int, Query(ge=1, le=12)] = 4):
    """열람 승인된 계정(ACTIVE)이면 부를 수 있다. 보이는 주는 그 사용자의 보고서 열람 범위와 같다."""
    check_access(db, user, "trends")
    return Trends(weeks=trend_service.recent_trends(db, weeks, user))
