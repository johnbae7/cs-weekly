"""두 업로드 기간 비교 (docs/prd.md 7.1의 3번, 7.2의 7절 / T3-2-2). 숫자는 코드가 계산한다.

- 건수는 aggregator가 SQL로 센 값을 쓴다. 여기서는 일평균·증감·증가율만 계산한다.
- 기간 길이가 다르면 건수 대신 일평균으로 비교한다(basis="daily_avg"). 증가율은 항상 일평균 기준이라
  길이가 같을 때는 건수 기준과 같은 값이 된다.
- 분수로 정확히 계산한 뒤 한 번만 반올림한다(0.5는 0에서 먼 쪽으로). 일평균 소수 2자리, 비율 소수 1자리.
- R3 판정(기준값 적용)은 review_rules가 이 결과로 한다. 이 파일에는 기준값이 없다.
"""

from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction

from sqlalchemy.orm import Session

from app.models import Upload
from app.services import aggregator


def _round(value: Fraction, digits: int) -> float:
    exact = Decimal(value.numerator) / Decimal(value.denominator)
    return float(exact.quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP))


def _line(name: str | None, prev: int, curr: int, prev_days: int, curr_days: int) -> dict:
    prev_daily, curr_daily = Fraction(prev, prev_days), Fraction(curr, curr_days)
    rate = _round((curr_daily - prev_daily) / prev_daily * 100, 1) if prev_daily else None
    line = {
        "prev": prev,
        "curr": curr,
        "delta": curr - prev,
        "prev_daily": _round(prev_daily, 2),
        "curr_daily": _round(curr_daily, 2),
        "delta_daily": _round(curr_daily - prev_daily, 2),
        "rate_pct": rate,  # 비교 기준이 0건이면 비율을 계산할 수 없다(None)
    }
    return {"name": name, **line} if name is not None else line


def _diff(prev: float | None, curr: float | None, digits: int) -> dict:
    diff = None
    if prev is not None and curr is not None:
        diff = _round(Fraction(str(curr)) - Fraction(str(prev)), digits)
    return {"prev": prev, "curr": curr, "diff": diff}


def compare_metrics(current: dict, previous: dict) -> dict:
    """aggregate() 결과 두 개를 비교한다. metrics_json의 compare가 된다."""
    curr_days, prev_days = current["period"]["days"], previous["period"]["days"]

    def lines(key: str) -> list[dict]:
        prev_counts = {item["name"]: item["count"] for item in previous[key]}
        return [
            _line(item["name"], prev_counts.get(item["name"], 0), item["count"], prev_days, curr_days)
            for item in current[key]
        ]

    return {
        "current": current["period"],
        "previous": previous["period"],
        "same_length": curr_days == prev_days,
        "basis": "count" if curr_days == prev_days else "daily_avg",
        "total": _line(None, previous["kpi"]["total"], current["kpi"]["total"], prev_days, curr_days),
        "by_type": lines("by_type"),
        "by_channel": lines("by_channel"),
        "completion_rate": _diff(previous["kpi"]["completion_rate"], current["kpi"]["completion_rate"], 1),
        "avg_satisfaction": _diff(previous["kpi"]["avg_satisfaction"], current["kpi"]["avg_satisfaction"], 2),
    }


def build_metrics(db: Session, upload: Upload, compare_upload: Upload | None = None) -> dict:
    """보고서의 숫자 절 전체. 비교 기준이 없으면 compare는 None."""
    metrics = aggregator.aggregate(db, upload)
    metrics["compare"] = (
        compare_metrics(metrics, aggregator.aggregate(db, compare_upload)) if compare_upload is not None else None
    )
    return metrics
