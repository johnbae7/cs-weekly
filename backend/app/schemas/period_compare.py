"""참고용 비교(주·달) 응답 형식."""

from datetime import date

from pydantic import BaseModel


class WeekOption(BaseModel):
    week_key: str
    period_start: date
    period_end: date
    row_count: int


class DayRange(BaseModel):
    start: date
    end: date


class MonthOption(BaseModel):
    month: str  # 2026-11
    label: str
    period_start: date
    period_end: date
    days_total: int
    days: int  # 자료가 있는 날짜 수
    missing: list[DayRange]


class CompareOptions(BaseModel):
    weeks: list[WeekOption]
    months: list[MonthOption]


class PeriodCompare(BaseModel):
    compare: dict  # compare.compare_metrics 결과(보고서 metrics_json.compare와 같은 형식)
    kpi: dict
    top_products: dict
