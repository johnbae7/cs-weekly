"""참고용 비교: 임의의 두 주, 두 달 (조회 전용). 보고서가 아니다.

- 숫자와 그래프만 돌려준다. AI 요약, 판정(R1~R4), 이슈 등록, 승인, 메일은 하지 않는다. DB에 아무것도 쓰지 않는다.
- 숫자는 보고서와 같은 집계 코드(aggregator, compare.compare_metrics)로 센다.
- 같은 주에 업로드가 여러 개면 가장 나중에 올린 것 하나만 쓴다(겹쳐 세지 않게. trends와 같은 규칙).
- 달은 접수일(한국 시간) 기준으로 센다. 주 파일이 달 경계에 걸쳐 있어도 그 달의 날짜만 센다.
- 달의 '자료가 있는 날짜 수'가 서로 다르면 일평균으로 비교한다(compare_metrics의 기간 길이 규칙과 같다).
  자료가 빠진 날짜는 missing으로 알려 준다.
- 개인정보는 쓰지 않는다(건수만). 그래서 열람 승인된 모든 역할이 볼 수 있다.

이 기능을 없애려면: 이 파일, routers/period_compare.py, schemas/period_compare.py, tests/test_period_compare.py,
main.py의 라우터 등록 한 곳, 프론트의 pages/Compare.jsx와 메뉴·경로 두 곳을 지운다(DB 변경 없음).
"""

import calendar
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.models import Consult, Upload
from app.services import aggregator
from app.services.compare import compare_metrics

KST = ZoneInfo("Asia/Seoul")


def _latest_uploads(db: Session) -> list[Upload]:
    """주(week_key)마다 가장 나중에 올린 업로드 하나. 오래된 주부터."""
    latest = select(func.max(Upload.id).label("id")).group_by(Upload.week_key).subquery()
    return list(db.scalars(select(Upload).join(latest, latest.c.id == Upload.id).order_by(Upload.period_start)))


def _month_bounds(month: str) -> tuple[date, date]:
    year, number = int(month[:4]), int(month[5:])
    return date(year, number, 1), date(year, number, calendar.monthrange(year, number)[1])


def _ranges(days: list[date]) -> list[dict]:
    """날짜 목록을 이어진 구간으로 묶는다."""
    ranges: list[dict] = []
    for day in days:
        if ranges and date.fromisoformat(ranges[-1]["end"]) + timedelta(days=1) == day:
            ranges[-1]["end"] = day.isoformat()
        else:
            ranges.append({"start": day.isoformat(), "end": day.isoformat()})
    return ranges


def _month_info(uploads: list[Upload], month: str) -> dict:
    first, last = _month_bounds(month)
    covered = set()
    for upload in uploads:
        day = max(upload.period_start, first)
        while day <= min(upload.period_end, last):
            covered.add(day)
            day += timedelta(days=1)
    all_days = [first + timedelta(days=i) for i in range((last - first).days + 1)]
    return {
        "month": month,
        "label": f"{first.year}년 {first.month}월",
        "period_start": first.isoformat(),
        "period_end": last.isoformat(),
        "days_total": len(all_days),
        "days": len(covered),  # 자료가 있는 날짜 수
        "missing": _ranges([d for d in all_days if d not in covered]),
    }


def options(db: Session) -> dict:
    """고를 수 있는 주와 달."""
    uploads = _latest_uploads(db)
    months = sorted({f"{d.year}-{d.month:02d}" for u in uploads for d in (u.period_start, u.period_end)})
    return {
        "weeks": [
            {"week_key": u.week_key, "period_start": u.period_start, "period_end": u.period_end, "row_count": u.row_count}
            for u in uploads
        ],
        "months": [_month_info(uploads, m) for m in months],
    }


def _result(current: dict, previous: dict) -> dict:
    return {
        "compare": compare_metrics(current, previous),
        "kpi": {"current": current["kpi"], "previous": previous["kpi"]},
        "top_products": {"current": current["top_products"], "previous": previous["top_products"]},
    }


def compare_weeks(db: Session, current: str, previous: str) -> dict:
    by_week = {u.week_key: u for u in _latest_uploads(db)}
    missing = [w for w in (current, previous) if w not in by_week]
    if missing:
        raise AppError(404, "NOT_FOUND", f"올린 자료가 없는 주입니다: {', '.join(missing)}")
    return _result(aggregator.aggregate(db, by_week[current]), aggregator.aggregate(db, by_week[previous]))


def _aggregate_month(db: Session, uploads: list[Upload], month: str) -> dict:
    info = _month_info(uploads, month)
    if info["days"] == 0:
        raise AppError(404, "NOT_FOUND", f"올린 자료가 없는 달입니다: {month}")
    first, last = _month_bounds(month)
    ids = [u.id for u in uploads if u.period_start <= last and u.period_end >= first]
    start = datetime.combine(first, datetime.min.time(), tzinfo=KST)
    end = datetime.combine(last + timedelta(days=1), datetime.min.time(), tzinfo=KST)
    scope = and_(Consult.upload_id.in_(ids), Consult.received_at >= start, Consult.received_at < end)
    return {
        "period": info,
        "kpi": aggregator.kpi(db, scope),
        "by_type": aggregator.by_type(db, scope),
        "by_channel": aggregator.by_channel(db, scope),
        "top_products": aggregator.top_products(db, scope),
    }


def compare_months(db: Session, current: str, previous: str) -> dict:
    uploads = _latest_uploads(db)
    return _result(_aggregate_month(db, uploads, current), _aggregate_month(db, uploads, previous))
