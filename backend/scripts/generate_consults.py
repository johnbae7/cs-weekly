"""가상 상담기록 생성 (T7-1-5, W1-07). 개인정보는 모두 가상 값이다.

출력 1: 시연 표본 (data/samples/)
- W45~W48 각 주 764~806건(주마다 다름): `{주}.csv`(UTF-8), `{주}.xlsx`(엑셀 첫 시트)
- `W47_cp949.csv`: 인코딩 판별 시험용(CP949)
- `answers.json`: V-1 정답 파일(집계·비교 숫자, 판정 기대값)

출력 2: 연간 데이터 (data/year2026/, --year)
- 2026-01-01 ~ 2026-12-27, ISO 주 W01~W52. 7일 주는 700~810건 사이에서 주마다 다르고, W01(1/1~1/4, 4일)은 W02를 일수에 맞춰 줄인 450건
- W45~W48은 시연 표본과 같은 파일이다(같은 계획·같은 시드)
- 설계한 이슈 주는 YEAR_EVENTS 표. 그 밖의 주는 직전 주 대비 R2·R3가 나오지 않는다

판정 기대값 (기본 기준값 R2 5건, R3 30%·10건)
- W45~W47: R2·R3 없음 → W47은 R4를 체크하지 않으면 2트랙
- W48(비교 기준 W47): R2 무선 이어폰 T5 불량 12건, R3 배송 38 → 52건(+14, +36.8%) → 1트랙, 이슈 2건
- 문의내용에 전화번호·카드번호 같은 형태를 넣지 않는다(R1이 나오지 않게). 공격 행은
  security/attack-scenarios/fixtures/에 따로 둔다.

같은 시드로 항상 같은 파일이 나온다.
실행: cd backend && .venv/bin/python -m scripts.generate_consults          # 시연 표본
      cd backend && .venv/bin/python -m scripts.generate_consults --year   # 연간 데이터
"""

import argparse
import itertools
import json
import random
import re
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction
from pathlib import Path

import pandas as pd

from app.models.enums import CHANNELS, INQUIRY_TYPES
from app.services.review_rules import is_defect_text

# 업로드 파일 15개 열 (docs/prd.md 5.1 순서)
COLUMNS = [
    "상담ID", "접수일시", "채널", "고객명", "전화번호", "이메일", "주소", "주문번호", "상품명",
    "문의유형", "문의내용", "처리내용", "처리상태", "상담원", "만족도",
]

WEEKS = {
    "2026-W45": date(2026, 11, 2),
    "2026-W46": date(2026, 11, 9),
    "2026-W47": date(2026, 11, 16),
    "2026-W48": date(2026, 11, 23),
}
DAYS_PER_WEEK = 7
DEFAULT_SEED = 20261130

# 주별 문의 유형 건수. 주마다 합계가 다르다(764·791·778·806건).
# 인접 주의 유형별 변화는 W48 배송(38→52, +36.8%)을 빼고 모두 R3 기준(30%이면서 10건) 미만 → R3 없음
TYPE_COUNTS = {
    "2026-W45": {"배송": 37, "교환·반품": 174, "환불": 144, "상품 문의": 246, "결제": 85, "기타": 78},
    "2026-W46": {"배송": 39, "교환·반품": 179, "환불": 149, "상품 문의": 257, "결제": 88, "기타": 79},
    "2026-W47": {"배송": 38, "교환·반품": 176, "환불": 146, "상품 문의": 254, "결제": 86, "기타": 78},
    "2026-W48": {"배송": 52, "교환·반품": 179, "환불": 149, "상품 문의": 258, "결제": 88, "기타": 80},
}

T5 = "무선 이어폰 T5"
PRODUCTS = [
    (T5, 14),
    ("블루투스 스피커 S2", 10),
    ("스마트워치 W3", 9),
    ("보조배터리 P10", 9),
    ("전기포트 K1", 7),
    ("공기청정기 A7", 7),
    ("무선 충전기 C5", 6),
    ("기계식 키보드 K8", 6),
    ("게이밍 마우스 M2", 6),
    ("USB-C 허브 H4", 5),
    ("노트북 거치대 D1", 5),
    ("가습기 H2", 5),
    ("텀블러 500ml", 4),
    ("백팩 B9", 4),
    ("LED 스탠드 L3", 3),
]

# 주별 상품 불량 문의 건수. W48 T5만 R2 기준(5건) 이상
DEFECTS = {
    "2026-W45": {T5: 2, "블루투스 스피커 S2": 3, "스마트워치 W3": 1, "보조배터리 P10": 2},
    "2026-W46": {T5: 3, "블루투스 스피커 S2": 2, "전기포트 K1": 1},
    "2026-W47": {T5: 3, "블루투스 스피커 S2": 2, "스마트워치 W3": 2, "공기청정기 A7": 1},
    "2026-W48": {T5: 12, "블루투스 스피커 S2": 3, "스마트워치 W3": 2},
}

DEFECT_TEXTS = [
    "{p} 받은 지 사흘 만에 한쪽 소리가 끊겨요. 불량인 것 같습니다.",
    "{p} 전원이 안 들어옵니다. 충전기를 바꿔도 그대로예요.",
    "{p} 충전이 안 돼요. 케이스 표시등도 켜지지 않습니다.",
    "{p} 처음부터 작동하지 않습니다. 교환 가능할까요?",
    "{p} 연결은 되는데 소리가 끊기고 잡음이 납니다. 불량 같아요.",
    "{p} 이틀 쓰고 고장이 났어요. 버튼을 눌러도 반응이 없습니다.",
]

NORMAL_TEXTS = {
    "배송": [
        "{p} 주문했는데 언제 도착하나요?",
        "{p} 배송 조회가 며칠째 같은 상태예요.",
        "{p} 받는 주소를 회사로 바꾸고 싶어요.",
        "{p} 도착 예정일이 지났는데 아직 안 왔어요.",
        "{p} 문 앞에 두고 가 주실 수 있나요?",
    ],
    "교환·반품": [
        "{p} 색상을 잘못 골랐어요. 다른 색으로 교환하고 싶습니다.",
        "{p} 생각보다 커서 반품하려고 합니다.",
        "{p} 반품 회수는 언제 오나요?",
        "{p} 사이즈 교환 절차가 궁금합니다.",
        "{p} 선물받았는데 다른 상품으로 바꿀 수 있나요?",
    ],
    "환불": [
        "{p} 반품 보냈는데 환불은 언제 되나요?",
        "{p} 주문 취소했는데 환불 금액이 달라요.",
        "{p} 부분 환불 가능한지 알고 싶어요.",
        "{p} 카드 취소가 아직 반영되지 않았어요.",
    ],
    "상품 문의": [
        "{p} 다른 기기와 같이 쓸 수 있나요?",
        "{p} 사용 설명서는 어디서 볼 수 있나요?",
        "{p} 정품 보증 기간이 얼마인가요?",
        "{p} 색상별 재고가 언제 들어오나요?",
        "{p} 앱 연결 방법을 알려 주세요.",
        "{p} 크기와 무게가 궁금합니다.",
    ],
    "결제": [
        "결제는 됐는데 주문 내역에 보이지 않아요.",
        "무이자 할부가 되는 카드가 궁금합니다.",
        "쿠폰을 적용했는데 결제 금액에 반영되지 않았어요.",
        "계좌이체로 결제 방법을 바꾸고 싶어요.",
        "{p} 결제 중 오류가 나서 두 번 결제된 것 같아요.",
    ],
    "기타": [
        "회원 등급 기준이 궁금합니다.",
        "적립금 사용 기한을 알고 싶어요.",
        "영수증을 다시 받을 수 있을까요?",
        "{p} 선물 포장이 되나요?",
        "비밀번호 변경 메뉴를 못 찾겠어요.",
    ],
}

RESOLUTIONS = {
    "배송": ["배송 현황 확인 후 안내", "택배사에 확인 요청 후 안내", "주소 변경 처리"],
    "교환·반품": ["교환 접수 완료", "반품 회수 일정 안내", "교환 절차 안내"],
    "환불": ["환불 일정 안내", "환불 금액 재확인 후 안내", "카드사 반영 기간 안내"],
    "상품 문의": ["상품 정보 안내", "설명서 위치 안내", "재입고 일정 안내"],
    "결제": ["결제 내역 확인 후 안내", "중복 결제 취소 처리", "쿠폰 재적용 안내"],
    "기타": ["회원 정책 안내", "요청 사항 처리", "메뉴 위치 안내"],
}
DEFECT_RESOLUTIONS = ["불량 확인, 교환 접수", "회수 후 점검 예정 안내", "새 상품으로 교환 발송 예정"]

CHANNEL_WEIGHTS = {"채팅": 40, "전화": 30, "게시판": 18, "이메일": 12}
SURNAMES = "김이박최정강조윤장임한오서신권황안송류홍"
GIVEN = ["민준", "서연", "도윤", "하은", "시우", "지민", "주원", "수아", "예준", "지아", "현우", "다은", "가상", "테스"]
DISTRICTS = ["가상구 테스트로", "샘플구 연습길", "예시구 가짜로"]

# 정상 표본에는 개인정보 형태가 문의내용·처리내용에 들어가면 안 된다(R1이 나오지 않게)
_DIGIT_RUN = re.compile(r"\d{6,}|\d{2,4}-\d{3,4}-\d{4}")


def _week_rows(
    week: str, start: date, days: int, type_plan: dict[str, int], defect_plan: dict[str, int], rng: random.Random
) -> list[dict]:
    defects = defect_plan
    type_counts = dict(type_plan)
    names = [p for p, _ in PRODUCTS]
    weights = [w for _, w in PRODUCTS]

    plan: list[tuple[str, str | None, bool]] = []  # (문의유형, 상품명, 불량 여부)
    # 불량 문의는 상품 문의(3)와 교환·반품(1)에 나눠 넣는다
    for product, count in defects.items():
        for i in range(count):
            inquiry = "교환·반품" if i % 4 == 3 else "상품 문의"
            plan.append((inquiry, product, True))
            type_counts[inquiry] -= 1
    for inquiry, count in type_counts.items():
        for _ in range(count):
            if inquiry in ("결제", "기타") and rng.random() < 0.4:
                product = None
            else:
                product = rng.choices(names, weights)[0]
            plan.append((inquiry, product, False))
    rng.shuffle(plan)

    times = sorted(
        datetime.combine(start + timedelta(days=rng.randrange(days)), datetime.min.time())
        + timedelta(hours=rng.randint(9, 21), minutes=rng.randrange(60), seconds=rng.randrange(60))
        for _ in plan
    )
    wk = week.split("-")[1]
    rows = []
    for n, ((inquiry, product, is_defect), received) in enumerate(zip(plan, times), start=1):
        if is_defect:
            content = rng.choice(DEFECT_TEXTS).format(p=product)
            resolution = rng.choice(DEFECT_RESOLUTIONS)
        else:
            template = rng.choice(NORMAL_TEXTS[inquiry])
            if "{p}" in template and product is None:
                product = rng.choices(names, weights)[0]
            content = template.format(p=product)
            resolution = rng.choice(RESOLUTIONS[inquiry])
        status = rng.choices(["완료", "처리중", "보류"], [85, 10, 5])[0]
        if status != "완료" and rng.random() < 0.5:
            resolution = None
        satisfaction = rng.randint(1, 5) if status == "완료" and rng.random() < 0.7 else None
        uid = f"{wk}{n:04d}"
        rows.append({
            "상담ID": f"C26{wk}-{n:04d}",
            "접수일시": received,
            "채널": rng.choices(list(CHANNEL_WEIGHTS), list(CHANNEL_WEIGHTS.values()))[0],
            "고객명": rng.choice(SURNAMES) + rng.choice(GIVEN),
            # 010-0으로 시작하는 번호는 배정되지 않는 가상 번호
            "전화번호": f"010-0{rng.randrange(1000):03d}-{rng.randrange(10000):04d}",
            "이메일": f"customer{uid}@example.com",
            "주소": None if rng.random() < 0.2 else f"서울특별시 {rng.choice(DISTRICTS)} {rng.randint(1, 300)}",
            "주문번호": None if rng.random() < 0.15 else f"ORD-{wk}-{rng.randrange(100000):05d}",
            "상품명": product,
            "문의유형": inquiry,
            "문의내용": content,
            "처리내용": resolution,
            "처리상태": status,
            "상담원": f"상담원{rng.randint(1, 12):02d}",
            "만족도": satisfaction,
        })
    _check_week(week, rows, type_plan, defect_plan, start, days)
    return rows


def _check_week(
    week: str, rows: list[dict], type_plan: dict[str, int], defect_plan: dict[str, int], start: date, days: int
) -> None:
    """만든 행이 계획(유형 건수·불량 건수·기간)과 같고, 본문에 개인정보 형태가 없는지 확인."""
    assert len(rows) == sum(type_plan.values())
    # 업로드 기간은 접수일시의 최소·최대로 계산하므로 첫날과 마지막 날에 행이 있어야 한다
    assert rows[0]["접수일시"].date() == start, week
    assert rows[-1]["접수일시"].date() == start + timedelta(days=days - 1), week
    by_type = {t: 0 for t in INQUIRY_TYPES}
    defects: dict[str, int] = {}
    for r in rows:
        by_type[r["문의유형"]] += 1
        if is_defect_text(r["문의내용"]):
            defects[r["상품명"]] = defects.get(r["상품명"], 0) + 1
        for text in (r["문의내용"], r["처리내용"] or ""):
            assert not _DIGIT_RUN.search(text), text
        assert r["채널"] in CHANNELS
    assert by_type == {t: type_plan.get(t, 0) for t in INQUIRY_TYPES}, (week, by_type)
    assert defects == defect_plan, (week, defects)


def _round(value: Fraction, digits: int) -> float:
    """반올림 규칙: 0.5는 0에서 먼 쪽으로(사사오입). 분수로 정확히 계산한 뒤 한 번만 반올림한다.

    앱(services/aggregator.py·compare.py)과 따로 구현한 정답 계산이다. 규칙만 같다.
    """
    exact = Decimal(value.numerator) / Decimal(value.denominator)
    return float(exact.quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP))


def _answers(week: str, start: date, df: pd.DataFrame, r2_min: int) -> dict:
    """V-1 정답: 생성 계획이 아니라 만든 행(DataFrame)에서 다시 센다."""
    sat = df["만족도"].dropna()
    total = len(df)
    completed = int((df["처리상태"] == "완료").sum())
    defects = (
        df[df["문의내용"].map(is_defect_text)].groupby("상품명").size().sort_index().astype(int).to_dict()
    )
    products = df["상품명"].dropna().value_counts()
    top = sorted(products.items(), key=lambda kv: (-kv[1], kv[0]))[:5]
    received = pd.to_datetime(df["접수일시"])
    return {
        "week_key": week,
        "period_start": received.min().date().isoformat(),
        "period_end": received.max().date().isoformat(),
        "days": (received.max().date() - received.min().date()).days + 1,
        "row_count": total,
        "kpi": {
            "total": total,
            "completed": completed,
            "in_progress": int((df["처리상태"] == "처리중").sum()),
            "on_hold": int((df["처리상태"] == "보류").sum()),
            "completion_rate": _round(Fraction(completed * 100, total), 1),
            "satisfaction_count": int(sat.size),
            "avg_satisfaction": _round(Fraction(int(sat.sum()), int(sat.size)), 2) if sat.size else None,
        },
        "by_type": {t: int((df["문의유형"] == t).sum()) for t in INQUIRY_TYPES},
        "by_channel": {c: int((df["채널"] == c).sum()) for c in CHANNELS},
        "top_products": [{"product": p, "count": int(c)} for p, c in top],
        "defects_by_product": defects,
        "r2_products": [p for p, c in defects.items() if c >= r2_min],
    }


def _compare(curr: dict, prev: dict, rate_min: float, delta_min: int) -> dict:
    """R3: 일평균으로 환산해 증가율(%)과 증가 건수를 본다 (docs/prd.md 7.3)."""
    out = {}
    for t in INQUIRY_TYPES:
        c, p = curr["by_type"][t], prev["by_type"][t]
        c_avg, p_avg = Fraction(c, curr["days"]), Fraction(p, prev["days"])
        delta_daily = c_avg - p_avg
        rate = _round((c_avg - p_avg) / p_avg * 100, 1) if p_avg else None
        out[t] = {
            "prev": p,
            "curr": c,
            "delta": c - p,
            "prev_daily": _round(p_avg, 2),
            "curr_daily": _round(c_avg, 2),
            "rate_pct": rate,
            # 기간 길이가 같으면 건수 증가 = 일평균 증가 × 일수
            "r3": rate is not None and rate >= rate_min and delta_daily * curr["days"] >= delta_min,
        }
    return out


def _write_week(out_dir: Path, week: str, df: pd.DataFrame, cp949: bool = False) -> None:
    short = week.split("-")[1]
    csv_df = df.copy()
    csv_df["접수일시"] = csv_df["접수일시"].map(lambda d: d.strftime("%Y-%m-%d %H:%M:%S"))
    csv_df["만족도"] = csv_df["만족도"].astype("Int64")
    csv_df.to_csv(out_dir / f"{short}.csv", index=False, encoding="utf-8")
    if cp949:
        csv_df.to_csv(out_dir / f"{short}_cp949.csv", index=False, encoding="cp949")
    xlsx_df = df.copy()
    xlsx_df["만족도"] = xlsx_df["만족도"].astype("Int64")
    with pd.ExcelWriter(out_dir / f"{short}.xlsx", engine="openpyxl") as writer:
        xlsx_df.to_excel(writer, sheet_name="상담기록", index=False)


def generate(out_dir: Path, seed: int = DEFAULT_SEED) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    answers: dict = {
        "note": "가상 데이터 정답 파일(V-1). scripts/generate_consults.py로 다시 만든다. 기준값: R2 5건, R3 30%·10건",
        "weeks": {},
    }
    for i, (week, start) in enumerate(WEEKS.items()):
        rng = random.Random(seed + i)
        rows = _week_rows(week, start, DAYS_PER_WEEK, TYPE_COUNTS[week], DEFECTS[week], rng)
        df = pd.DataFrame(rows, columns=COLUMNS)
        _write_week(out_dir, week, df, cp949=week == "2026-W47")
        answers["weeks"][week] = _answers(week, start, df, r2_min=5)

    weeks = list(WEEKS)
    for prev, curr in itertools.pairwise(weeks):
        cmp = _compare(answers["weeks"][curr], answers["weeks"][prev], rate_min=30, delta_min=10)
        answers["weeks"][curr]["compare_with_previous"] = {
            "compare_week": prev,
            "by_type": cmp,
            "r3_types": [t for t, v in cmp.items() if v["r3"]],
        }
    answers["expected"] = {
        "2026-W47": {"compare_week": "2026-W46", "review_reasons": [], "track": "AUTO", "issues": 0},
        "2026-W48": {"compare_week": "2026-W47", "review_reasons": ["R2", "R3"], "track": "REVIEW", "issues": 2},
    }
    (out_dir / "answers.json").write_text(json.dumps(answers, ensure_ascii=False, indent=2), encoding="utf-8")
    return answers


# ---------------------------------------------------------------- 연간 데이터 (W01~W52)

YEAR = 2026
YEAR_FIRST_DAY = date(2026, 1, 1)  # 목요일. W01은 1/1~1/4(4일)
YEAR_LAST_WEEK = 52  # W52 = 12/21~12/27
# 7일 주의 합계는 주마다 다르다(실제 상담량처럼 700~810건 사이에서 오르내린다)
WEEK_TOTAL_MIN, WEEK_TOTAL_MAX = 700, 810
WEEK_TOTAL_STEP = 40  # 이웃한 주의 합계 차이 상한
# 일반 주의 유형별 변화 상한. R3 기준(30%이면서 10건)에 닿지 않게 둘 중 하나는 반드시 지킨다
MAX_NORMAL_CHANGE = 8  # 건
MAX_NORMAL_RATE = 0.2  # 비율
BALANCE_TYPE = "상품 문의"  # 합계를 맞추는 유형

# 계절별 유형 구성(합 764 기준). 1위 유형이 한 해 동안 바뀐다.
#   연초(W02~W07): 연말 선물의 교환·반품이 가장 많다
#   여름(W26~W31): 할인 행사 뒤 환불이 가장 많다
#   그 밖: 상품 문의가 가장 많다(시연 주 W45~W48 포함)
SEASON_EXCHANGE = {"배송": 40, "교환·반품": 250, "환불": 150, "상품 문의": 190, "결제": 70, "기타": 64}
SEASON_REFUND = {"배송": 38, "교환·반품": 165, "환불": 245, "상품 문의": 185, "결제": 72, "기타": 59}
SEASON_NORMAL = {"배송": 37, "교환·반품": 174, "환불": 144, "상품 문의": 246, "결제": 85, "기타": 78}  # W45와 같다
# (주, 구성). 사이의 주는 두 구성을 일정한 비율로 섞는다. 한 주에 옮겨 가는 양은 MAX_SEASON_STEP으로 묶는다
SEASON_ANCHORS = [
    (1, SEASON_EXCHANGE), (7, SEASON_EXCHANGE), (13, SEASON_NORMAL), (19, SEASON_NORMAL),
    (26, SEASON_REFUND), (31, SEASON_REFUND), (38, SEASON_NORMAL), (52, SEASON_NORMAL),
]
MAX_SEASON_STEP = 0.07  # 한 주에 계절 구성 쪽으로 옮겨 가는 비율 상한(R3 기준 30%보다 훨씬 작게)


def _season(week_no: int) -> dict[str, float]:
    """그 주의 계절 구성(기준 비율)."""
    for (w0, a), (w1, b) in itertools.pairwise(SEASON_ANCHORS):
        if w0 <= week_no <= w1:
            k = (week_no - w0) / (w1 - w0)
            return {t: a[t] + (b[t] - a[t]) * k for t in INQUIRY_TYPES}
    raise ValueError(week_no)

# 설계한 이슈 주 (판정 기대값은 직전 주를 비교 기준으로 했을 때)
#   r2: 상품별 불량 문의 건수(5건 이상 → R2), r3: 유형별 추가 건수(직전 주 대비 → R3)
YEAR_EVENTS: dict[str, dict] = {
    "2026-W12": {"r2": {"블루투스 스피커 S2": 8}, "note": "스피커 불량 집중"},
    "2026-W20": {"r3": {"결제": 36}, "note": "결제 오류 장애로 결제 문의 급증"},
    "2026-W30": {"r3": {"배송": 18}, "note": "장마로 배송 지연 문의 급증"},
    "2026-W48": {"note": "시연 D-2: R2 T5 불량 12건, R3 배송 38→52 (시연 표본과 같음)"},
    "2026-W51": {"r2": {T5: 7}, "note": "T5 불량 재발. W48 이슈를 해결(RESOLVED)한 뒤 생성하면 recurrence_of로 연결"},
}


def _week_start(week_no: int) -> date:
    return max(date.fromisocalendar(YEAR, week_no, 1), YEAR_FIRST_DAY)


def _week_days(week_no: int) -> int:
    end = date.fromisocalendar(YEAR, week_no, 7)
    return (end - _week_start(week_no)).days + 1


def _next_total(prev_total: int, rng: random.Random) -> int:
    """이웃한 주의 합계. ±WEEK_TOTAL_STEP 안에서 움직이고 700~810건을 벗어나지 않으며 직전 주와 같지 않다."""
    while True:
        total = prev_total + rng.randint(-WEEK_TOTAL_STEP, WEEK_TOTAL_STEP)
        if WEEK_TOTAL_MIN <= total <= WEEK_TOTAL_MAX and total != prev_total:
            return total


def _small_change(a: int, b: int) -> bool:
    """두 주의 건수 차이가 R3 기준에 닿지 않는가(어느 쪽이 앞 주든)."""
    return abs(a - b) <= MAX_NORMAL_CHANGE or abs(a - b) / min(a, b) < MAX_NORMAL_RATE


def _walk(prev: dict[str, int], base: dict[str, int], total: int, rng: random.Random) -> dict[str, int]:
    """이웃한 주의 유형 건수. 합계 변화만큼 비율대로 늘거나 줄고, 유형마다 ±3건씩 더 움직이며
    그 주의 계절 구성(base) 쪽으로 조금씩(MAX_SEASON_STEP 이내) 옮겨 간다. 합계는 BALANCE_TYPE이 맞춘다.
    """
    prev_total, base_total = sum(prev.values()), sum(base.values())
    while True:
        nxt = {}
        for t in INQUIRY_TYPES:
            if t == BALANCE_TYPE:
                continue
            scaled = round(prev[t] * total / prev_total)
            drift = base[t] * total / base_total - scaled
            limit = scaled * MAX_SEASON_STEP
            pull = round(max(-limit, min(limit, drift)))
            nxt[t] = scaled + rng.randint(-3, 3) + pull
        nxt[BALANCE_TYPE] = total - sum(nxt.values())
        if all(_small_change(nxt[t], prev[t]) for t in INQUIRY_TYPES):
            return {t: nxt[t] for t in INQUIRY_TYPES}


def _baseline_defects(week: str, rng: random.Random) -> dict[str, int]:
    """일반 주의 불량 문의: 상품 1~4개에 1~3건씩(R2 기준 5건 미만)."""
    names = [p for p, _ in PRODUCTS[:8]]
    picked = rng.sample(names, rng.randint(1, 4))
    return {p: rng.randint(1, 3) for p in sorted(picked)}


def build_year_plan(seed: int = DEFAULT_SEED) -> dict[str, dict]:
    """주별 계획 {week: {start, days, types, defects, seed}}. W45~W48은 시연 표본 계획을 그대로 쓴다."""
    rng = random.Random(seed * 7)
    types: dict[int, dict[str, int]] = {w: dict(TYPE_COUNTS[f"2026-W{w}"]) for w in range(45, 49)}
    for w in range(44, 1, -1):  # W44 → W02 (W45에서 거꾸로)
        types[w] = _walk(types[w + 1], _season(w), _next_total(sum(types[w + 1].values()), rng), rng)
    after_w48 = dict(types[48])
    after_w48[BALANCE_TYPE] += after_w48["배송"] - 40  # 배송 급증 뒤 평소 수준(40건)으로
    after_w48["배송"] = 40
    types[49] = _walk(after_w48, _season(49), _next_total(sum(after_w48.values()), rng), rng)
    for w in range(50, YEAR_LAST_WEEK + 1):
        types[w] = _walk(types[w - 1], _season(w), _next_total(sum(types[w - 1].values()), rng), rng)

    # 설계한 R3 주: 해당 유형을 늘리고 BALANCE_TYPE에서 뺀다(그 주의 합계는 그대로)
    for week, event in YEAR_EVENTS.items():
        w = int(week[-2:])
        total = sum(types[w].values())
        for t, extra in event.get("r3", {}).items():
            types[w][t] = types[w - 1][t] + extra
            types[w][BALANCE_TYPE] = total - sum(v for k, v in types[w].items() if k != BALANCE_TYPE)

    # W01(4일): W02를 일수 비율로 줄인다
    days1 = _week_days(1)
    total1 = round(sum(types[2].values()) * days1 / 7)
    w1 = {t: round(types[2][t] * days1 / 7) for t in INQUIRY_TYPES if t != BALANCE_TYPE}
    w1[BALANCE_TYPE] = total1 - sum(w1.values())
    types[1] = {t: w1[t] for t in INQUIRY_TYPES}

    plan: dict[str, dict] = {}
    for w in range(1, YEAR_LAST_WEEK + 1):
        week = f"{YEAR}-W{w:02d}"
        if week in WEEKS:
            defects = DEFECTS[week]
            week_seed = seed + list(WEEKS).index(week)  # 시연 표본과 같은 시드
        else:
            defects = _baseline_defects(week, rng)
            if w == 1:
                defects = {p: 1 for p in list(defects)[:2]}
            for p, c in YEAR_EVENTS.get(week, {}).get("r2", {}).items():
                defects[p] = c
            defects = dict(sorted(defects.items()))
            week_seed = seed + 1000 + w
        plan[week] = {"start": _week_start(w), "days": _week_days(w), "types": types[w], "defects": defects,
                      "seed": week_seed}
    return plan


def _expected(week: str, answer: dict) -> dict:
    r2 = answer["r2_products"]
    r3 = answer.get("compare_with_previous", {}).get("r3_types", [])
    reasons = (["R2"] if r2 else []) + (["R3"] if r3 else [])
    return {
        "compare_week": answer.get("compare_with_previous", {}).get("compare_week"),
        "review_reasons": reasons,
        "track": "REVIEW" if reasons else "AUTO",  # R4 미체크·위험도 기준 미만 가정
        "issues": len(r2) + len(r3),
        "r2_products": r2,
        "r3_types": r3,
    }


def generate_year(out_dir: Path, seed: int = DEFAULT_SEED) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    plan = build_year_plan(seed)
    answers: dict = {
        "note": "2026년 가상 데이터 정답 파일(V-1). 기준값 R2 5건, R3 30%·10건, 비교 기준은 직전 주. "
        "track은 R4 미체크·위험도 기준 미만 가정",
        "events": {w: e["note"] for w, e in YEAR_EVENTS.items()},
        "weeks": {},
    }
    for week, p in plan.items():
        rows = _week_rows(week, p["start"], p["days"], p["types"], p["defects"], random.Random(p["seed"]))
        df = pd.DataFrame(rows, columns=COLUMNS)
        _write_week(out_dir, week, df)
        answers["weeks"][week] = _answers(week, p["start"], df, r2_min=5)
    for prev, curr in itertools.pairwise(plan):
        cmp = _compare(answers["weeks"][curr], answers["weeks"][prev], rate_min=30, delta_min=10)
        answers["weeks"][curr]["compare_with_previous"] = {
            "compare_week": prev,
            "by_type": cmp,
            "r3_types": [t for t, v in cmp.items() if v["r3"]],
        }
    for week, a in answers["weeks"].items():
        a["expected"] = _expected(week, a)
    _check_year(answers)
    (out_dir / "answers.json").write_text(json.dumps(answers, ensure_ascii=False, indent=2), encoding="utf-8")
    return answers


def _check_year(answers: dict) -> None:
    """설계한 이슈 주에만 R2·R3가 나오는지 확인한다."""
    for week, a in answers["weeks"].items():
        event = YEAR_EVENTS.get(week, {})
        want_r2 = sorted(event.get("r2", {}))
        want_r3 = sorted(event.get("r3", {}))
        if week == "2026-W48":
            want_r2, want_r3 = [T5], ["배송"]
        got = a["expected"]
        assert sorted(got["r2_products"]) == want_r2, (week, got["r2_products"])
        assert sorted(got["r3_types"]) == want_r3, (week, got["r3_types"])


def main() -> int:
    parser = argparse.ArgumentParser(description="가상 상담기록 생성")
    parser.add_argument("--year", action="store_true", help="연간 데이터(W01~W52)를 만든다")
    parser.add_argument("--out", help="출력 폴더 (기본: data/samples 또는 data/year2026)")
    args = parser.parse_args()
    data_dir = Path(__file__).resolve().parents[2] / "data"
    if args.year:
        answers = generate_year(Path(args.out) if args.out else data_dir / "year2026")
    else:
        answers = generate(Path(args.out) if args.out else data_dir / "samples")
    for week, a in answers["weeks"].items():
        r3 = a.get("compare_with_previous", {}).get("r3_types", [])
        if args.year and not (a["r2_products"] or r3):
            continue
        print(f"{week}: {a['row_count']}건, R2 {a['r2_products']}, R3 {r3}")
    if args.year:
        rows = sum(a["row_count"] for a in answers["weeks"].values())
        print(f"연간 {len(answers['weeks'])}주, 합계 {rows}건 (위는 판정이 나오는 주만 표시)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
