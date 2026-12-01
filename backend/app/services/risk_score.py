"""위험도 계산 (docs/prd.md 7.3.1, 2026-12-01: AI 점수 → 코드 수식).

위험도는 R2·R3 기준값에 얼마나 가까운지를 나타낸다. 최솟값 0, 최댓값을 기준값으로 고정하므로 과거 이력이 필요 없다.

  s_R2   = min(불량 최다 상품의 불량 건수 / R2_MIN_COUNT, 1)
  s_R3_t = min(증가율 / R3_INCREASE_RATE, 증가 건수 / R3_MIN_COUNT, 1)
           증가율 또는 증가 건수가 0 이하이면 0. 직전 0건이라 증가율이 없으면 증가율 항을 1로 본다(R3 판정과 같음)
  s_R3   = max_t s_R3_t. 비교 기준이 없으면(또는 참고용 비교라 R3를 보지 않으면) 0
  위험도 = 100 × max(s_R2, s_R3), 소수 첫째 자리(0.5는 0에서 먼 쪽으로)

입력은 R2·R3 판정에 넘기는 값과 같다: aggregator.defects_by_product의 결과와 compare(compare_metrics의 결과).
증가율은 compare가 반올림한 rate_pct, 증가 건수는 review_rules.type_increase를 그대로 쓴다.
기준값은 설정(R2_MIN_COUNT, R3_INCREASE_RATE, R3_MIN_COUNT)에서 읽는다. 이 파일에 숫자 기준을 쓰지 않는다.
분수(Fraction)로 계산한 뒤 저장·응답 전에 float로 바꾼다.
"""

from dataclasses import dataclass, field
from fractions import Fraction

from app.core.config import get_settings
from app.services.compare import _round
from app.services.review_rules import RISK_MAX, type_increase


@dataclass
class RiskResult:
    score: float  # 0~100, 소수 첫째 자리
    reason: str  # 예: "R2, 무선 이어폰 T5, 4건 / 기준 5건"
    s_r2: float
    s_r3: float
    rule: str | None  # 점수를 만든 요인: "R2" / "R3" / None(둘 다 0)
    numbers: set[float] = field(default_factory=set)  # 근거에 나오는 숫자(AI 문장 숫자 대조에 쓴다)

    def as_reasons(self) -> list[dict]:
        """reports.risk_reasons에 저장하는 형식."""
        return [{"rule": self.rule, "reason": self.reason, "s_r2": self.s_r2, "s_r3": self.s_r3}]


def _num(value: Fraction | float) -> str:
    """근거 문자열의 숫자: 정수면 정수, 아니면 소수 둘째 자리까지(끝의 0은 뺀다)."""
    f = float(value)
    return f"{f:.0f}" if f.is_integer() else f"{f:.2f}".rstrip("0").rstrip(".")


def compute(defects_by_product: dict[str, int] | None, compare: dict | None) -> RiskResult:
    settings = get_settings()
    r2_min, rate_min, count_min = settings.r2_min_count, Fraction(str(settings.r3_increase_rate)), settings.r3_min_count

    defects = defects_by_product or {}
    top_count = max(defects.values(), default=0)
    top_product = min((p for p, c in defects.items() if c == top_count), default=None) if top_count else None
    s_r2 = min(Fraction(top_count, r2_min), Fraction(1)) if top_count > 0 else Fraction(0)

    s_r3, best = Fraction(0), None
    for line in (compare or {}).get("by_type", []) if compare else []:
        increase = type_increase(compare, line)
        rate = line["rate_pct"]
        if increase <= 0 or (rate is not None and rate <= 0):
            s_t = Fraction(0)
        else:
            rate_term = Fraction(1) if rate is None else Fraction(str(rate)) / rate_min
            s_t = min(rate_term, increase / count_min, Fraction(1))
        if best is None or s_t > s_r3:
            s_r3, best = s_t, (line, increase)

    top = max(s_r2, s_r3)
    score = _round(top * RISK_MAX, 1)
    numbers = {float(score)}
    if s_r2 >= s_r3 and top_count > 0:
        rule = "R2"
        reason = f"R2, {top_product}, {_num(top_count)}건 / 기준 {r2_min}건"
        numbers |= {float(top_count), float(r2_min)}
    elif s_r3 > 0:
        rule = "R3"
        line, increase = best
        rate_text = "직전 0건" if line["rate_pct"] is None else f"{_num(line['rate_pct'])}%"
        reason = (
            f"R3, {line['name']}, 증가율 {rate_text} / 기준 {_num(rate_min)}%, "
            f"증가 {_num(increase)}건 / 기준 {count_min}건"
        )
        numbers |= {float(rate_min), float(count_min), round(float(increase), 2)}
        if line["rate_pct"] is not None:
            numbers.add(float(line["rate_pct"]))
    else:
        rule = None
        reason = "해당 요인 없음(불량 문의 0건, 늘어난 문의 유형 없음)"
    return RiskResult(
        score=float(score), reason=reason, s_r2=round(float(s_r2), 4), s_r3=round(float(s_r3), 4), rule=rule,
        numbers=numbers,
    )
