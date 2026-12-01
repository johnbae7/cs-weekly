"""참고용 비교(조회 전용): 임의의 두 주, 두 달. 보고서·판정·이슈·메일과 무관하다(제안, 시트 미반영)."""

from typing import Annotated

from fastapi import APIRouter, Query

from app.core.errors import AppError
from app.core.permissions import DbDep, UserDep, check_access
from app.schemas.period_compare import CompareOptions, PeriodCompare
from app.services import period_compare as service

router = APIRouter(prefix="/compare", tags=["compare"])

Week = Annotated[str, Query(pattern=r"^\d{4}-W\d{2}$")]
Month = Annotated[str, Query(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")]


def _different(current: str, previous: str) -> None:
    if current == previous:
        raise AppError(400, "VALIDATION_ERROR", "서로 다른 기간을 골라야 합니다.")


@router.get("/options", response_model=CompareOptions, summary="비교할 수 있는 주·달 목록")
def get_options(user: UserDep, db: DbDep):
    """열람 승인된 계정(ACTIVE)이면 역할과 상관없이 볼 수 있다(건수만, 개인정보 없음)."""
    check_access(db, user, "period_compare")
    return service.options(db, user)


@router.get("/weeks", response_model=PeriodCompare, summary="두 주 비교(참고용)")
def get_weeks(user: UserDep, db: DbDep, current: Week, previous: Week):
    check_access(db, user, "period_compare")
    _different(current, previous)
    return service.compare_weeks(db, user, current, previous)


@router.get("/months", response_model=PeriodCompare, summary="두 달 비교(참고용)")
def get_months(user: UserDep, db: DbDep, current: Month, previous: Month):
    check_access(db, user, "period_compare")
    _different(current, previous)
    return service.compare_months(db, user, current, previous)
