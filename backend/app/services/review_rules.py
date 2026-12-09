"""검토 필요 판정 R1~R4, 위험도, 트랙 분기 (docs/prd.md 7.3 / T4-1-1, T4-2-1, T4-3-1). 판정은 코드가 한다.

기준값(R2_MIN_COUNT, R3_INCREASE_RATE, R3_MIN_COUNT, RISK_SCORE_THRESHOLD, AUTO_PUBLISH_ENABLED)은
core/config.py에서 읽는다(Q-6, Q-15, Q-16). 이 파일에 숫자를 쓰지 않는다.

  R1 문의내용 또는 AI 출력에서 민감정보 형태 발견            → 검토 필요
  R2 같은 상품의 불량 키워드 문의가 R2_MIN_COUNT건 이상       → 검토 필요, 이슈 등록
  R3 문의 유형이 비교 기준보다 R3_INCREASE_RATE% 이상이면서
     R3_MIN_COUNT건 이상 증가(기간이 다르면 일평균 환산)      → 검토 필요, 이슈 등록. 비교 기준이 없으면 생략
  R4 작성자가 팀장 검토 요청                                  → 검토 필요
  위험도가 RISK_SCORE_THRESHOLD 이상                          → 1트랙

위험도: 0~100점. 코드가 수식으로 계산한다(services/risk_score.py, docs/prd.md 7.3.1). AI는 점수를 매기지 않는다.
  R2·R3 기준값에 얼마나 가까운지를 나타내며, R2·R3에 해당하면 100점이다. 기준값(Q-15 잠정)은 80.
  계산 중 예외가 나면 점수 없이(None) 넘어오고 1트랙(CHECK)이 된다.

트랙: 사유가 하나도 없고 AUTO_PUBLISH_ENABLED가 켜져 있으면 2트랙(AUTO, AUTO_APPROVED),
그 외는 1트랙(REVIEW, PENDING_APPROVAL). AI가 위험도를 낮게 매겨도 R1~R4에 해당하면 1트랙이다.

R 규칙 밖의 1트랙 사유(잠정): 위험도 계산 오류, 근거 상담ID·숫자(위험도 숫자 포함) 불일치(협의 30),
지시문 형태 발견(제안: 조작 시도가 있던 보고서를 승인 없이 게시하지 않는다).
"""

from dataclasses import dataclass, field
from fractions import Fraction

from app.core.config import get_settings

RISK_MAX = 100  # 위험도 만점

R1_LABELS = {"phone": "전화번호", "rrn": "주민번호", "card": "카드번호", "account": "계좌번호", "api_key": "API 키",
             "customer": "고객 정보(이름·주소·주문번호)"}


@dataclass
class IssueDraft:
    rule: str  # R2 / R3
    title: str
    product_or_type: str


@dataclass
class Decision:
    track: str
    status: str
    reasons: list[dict] = field(default_factory=list)  # [{"rule": "R1", "detail": "..."}]
    issues: list[IssueDraft] = field(default_factory=list)


def _r2(defects_by_product: dict[str, int], min_count: int) -> list[tuple[str, int]]:
    return [(product, count) for product, count in sorted(defects_by_product.items()) if count >= min_count]


def type_increase(compare: dict, line: dict) -> Fraction:
    """문의 유형의 증가 건수 = 일평균 증가 × 이번 기간 일수 (분수로 정확히 계산).

    R3 판정과 위험도 계산(risk_score.py)이 같은 값을 쓰도록 한 곳에 둔다.
    """
    curr_days, prev_days = compare["current"]["days"], compare["previous"]["days"]
    return Fraction(line["curr"]) - Fraction(line["prev"] * curr_days, prev_days)


def _r3(compare: dict | None, rate_min: float, count_min: int) -> list[dict]:
    """비교 기준 대비 급증한 문의 유형. 일평균으로 환산해 본다(기간 길이가 같으면 건수와 같다)."""
    if not compare:
        return []
    hits = []
    for line in compare["by_type"]:
        increase = type_increase(compare, line)
        if increase < count_min:
            continue
        # 비교 기준이 0건이면 비율은 없지만(None) 건수 기준을 넘은 새 급증으로 본다
        if line["rate_pct"] is None or line["rate_pct"] >= rate_min:
            hits.append(line)
    return hits


def r3_types(compare: dict | None) -> list[str]:
    """비교표에서 강조할 문의 유형. R3 판정과 같은 조건(설정값, 바로 앞 기간 비교)일 때만 이름을 준다.

    참고용 비교(바로 앞 기간이 아님)는 R3를 판정하지 않으므로 강조하지 않는다.
    """
    if not compare or compare.get("reference_only"):
        return []
    settings = get_settings()
    return [line["name"] for line in _r3(compare, settings.r3_increase_rate, settings.r3_min_count)]


def judge(
    *,
    input_pii: list[str],
    output_pii: list[str],
    request_review: bool,
    invalid_evidence: int,
    number_mismatches: int,
    risk_score: float | None,
    defects_by_product: dict[str, int] | None = None,
    compare: dict | None = None,
    injection_found: bool = False,
    resubmit_note: str | None = None,
    week_mentions: list[str] | None = None,
    followup_pii: list[str] | None = None,
) -> Decision:
    settings = get_settings()
    reasons: list[dict] = []
    issues: list[IssueDraft] = []

    if input_pii or output_pii or followup_pii:
        where = []
        if input_pii:
            where.append("문의내용에서 " + "·".join(R1_LABELS.get(k, k) for k in input_pii) + " 형태 발견")
        if output_pii:
            where.append("AI 문장에서 " + "·".join(R1_LABELS.get(k, k) for k in output_pii) + " 형태 발견(가림)")
        if followup_pii:
            where.append("지난 이슈 조치 내용에서 " + "·".join(R1_LABELS.get(k, k) for k in followup_pii) + " 형태 발견(가림)")
        reasons.append({"rule": "R1", "detail": ", ".join(where)})

    for product, count in _r2(defects_by_product or {}, settings.r2_min_count):
        title = f"{product} 불량 문의 {count}건"
        # title·subject: 게시될 때 이 사유로 이슈를 만든다(issues.register_for_report)
        reasons.append({"rule": "R2", "detail": f"{title} (기준 {settings.r2_min_count}건 이상)", "title": title, "subject": product})
        issues.append(IssueDraft("R2", title, product))

    for line in _r3(compare, settings.r3_increase_rate, settings.r3_min_count):
        rate = f"+{line['rate_pct']}%" if line["rate_pct"] is not None else "비교 기준 0건"
        basis = "" if compare["same_length"] else f", 일평균 {line['prev_daily']}→{line['curr_daily']}건"
        title = f"{line['name']} 문의 급증 ({line['prev']}→{line['curr']}건, {rate})"
        reasons.append({
            "rule": "R3",
            "detail": f"{title}{basis} (기준 {settings.r3_increase_rate:g}%·{settings.r3_min_count}건 이상)",
            "title": title,
            "subject": line["name"],
        })
        issues.append(IssueDraft("R3", title, line["name"]))

    # 반려 뒤 다시 작성한 보고서는 팀장이 다시 확인한다(자동 게시하지 않음). 이전 반려 사유를 함께 남긴다
    if resubmit_note:
        reasons.append({"rule": "R4", "detail": resubmit_note})
    elif request_review:
        reasons.append({"rule": "R4", "detail": "작성자가 팀장 검토를 요청"})

    if risk_score is None:  # 위험도 계산 중 예외(안전한 쪽으로 1트랙)
        reasons.append({"rule": "CHECK", "detail": "위험도를 계산하지 못함"})
    elif risk_score >= settings.risk_score_threshold and not any(r["rule"] in ("R2", "R3") for r in reasons):
        # R2·R3에 해당하면 위험도는 늘 100점이라 같은 원인을 두 번 적지 않는다(트랙은 R2·R3로 이미 1트랙)
        reasons.append({
            "rule": "RISK",
            "detail": f"위험도 {format_score(risk_score)}/{RISK_MAX}점 (기준 {settings.risk_score_threshold}점 이상)",
        })
    if invalid_evidence:
        reasons.append({"rule": "CHECK", "detail": f"AI가 낸 근거 상담ID {invalid_evidence}개가 업로드에 없어 제외"})
    if number_mismatches:
        reasons.append({"rule": "CHECK", "detail": f"AI 문장 속 숫자 {number_mismatches}개가 집계값·위험도와 다름"})
    if week_mentions:
        shown = ", ".join(list(dict.fromkeys(week_mentions))[:3])
        reasons.append({"rule": "CHECK", "detail": f"AI 문장에 주차 표현이 있음({shown}). 대상 기간과 맞는지 확인하고 지워야 함"})
    if injection_found:
        reasons.append({"rule": "CHECK", "detail": "추가 요청 또는 문의내용에서 지시문 형태 발견(AI에 보내지 않음)"})

    if not reasons and settings.auto_publish_enabled:
        return Decision(track="AUTO", status="AUTO_APPROVED")
    if not reasons:  # 자동 게시가 꺼져 있으면 모든 보고서가 1트랙
        reasons.append({"rule": "POLICY", "detail": "자동 게시를 쓰지 않아 팀장 승인이 필요"})
    return Decision(track="REVIEW", status="PENDING_APPROVAL", reasons=reasons, issues=issues)


def format_score(score: float) -> str:
    """위험도 표시: 정수면 정수(80), 소수가 있으면 한 자리(44.7)."""
    return f"{score:.0f}" if float(score).is_integer() else f"{score:.1f}"


def department_for(product_or_type: str) -> str:
    """이슈 담당 부서. 기본 부서와 예외 목록은 설정에서 읽는다(시트에 대응표가 없어 잠정)."""
    settings = get_settings()
    for pair in settings.issue_department_overrides.split(","):
        name, _, department = pair.partition(":")
        if name.strip() == product_or_type and department.strip():
            return department.strip()
    return settings.issue_department_default


# R2 불량 키워드 (규칙 목록 한 곳). 문의내용에 하나라도 있으면 '불량 문의'로 센다.
# 초기값은 가상 데이터(scripts/generate_consults.py)를 보고 정했다(docs/prd.md 7.3 잠정 처리).
# 바꾸면 가상 데이터를 다시 만들고 정답 파일(data/samples/answers.json)을 갱신한다.
DEFECT_KEYWORDS: tuple[str, ...] = (
    "불량",
    "고장",
    "파손",
    "작동하지 않",
    "작동이 안",
    "전원이 안",
    "안 켜",
    "충전이 안",
    "깨져",
    "찢어",
    "소리가 끊",
)


def is_defect_text(text: str | None) -> bool:
    if not text:
        return False
    return any(keyword in text for keyword in DEFECT_KEYWORDS)
