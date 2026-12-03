"""4단계: 집계·기간 비교. 가상 데이터 정답 파일과 100% 일치해야 한다 (V-1, T3-2-1, T3-2-2).

정답 파일은 scripts/generate_consults.py가 pandas로 따로 계산한 값이고, 앱은 SQL로 센다.
"""

import json
from pathlib import Path

import pytest
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.models import Upload
from app.services import aggregator, compare
from app.services.upload_parser import parse_upload
from app.services.uploads import save_upload
from tests.conftest import ALL_TABLES
from tests.helpers import make_user
from tests.test_uploads import ROW, csv_bytes

DATA = Path(__file__).resolve().parents[2] / "data"
ANSWERS = json.loads((DATA / "year2026" / "answers.json").read_text(encoding="utf-8"))["weeks"]
WEEKS = list(ANSWERS)


@pytest.fixture(scope="module")
def _year_session(migrated_engine):
    """2026년 52주(39,336행)를 업로드와 같은 검증·저장 코드로 한 번만 넣는다. 읽기 전용으로 쓴다."""
    with migrated_engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {ALL_TABLES} RESTART IDENTITY CASCADE"))
    with Session(migrated_engine, expire_on_commit=False) as session:
        user = make_user(session, "up@example.com", "uploader")
        for week in WEEKS:
            path = DATA / "year2026" / f"{week[-3:]}.csv"
            save_upload(session, user, parse_upload(path.name, path.read_bytes()))
        session.commit()
        yield session


@pytest.fixture
def year_db(_year_session):
    yield _year_session
    _year_session.rollback()  # 읽기 트랜잭션을 닫는다. 열어 두면 다른 시험의 TRUNCATE가 잠금을 기다린다


def _upload(session, week) -> Upload:
    return session.scalar(select(Upload).where(Upload.week_key == week))


@pytest.mark.parametrize("week", WEEKS)
def test_weekly_numbers_match_answers(year_db, week):
    """V-1: 2·3·5절 숫자."""
    answer = ANSWERS[week]
    upload = _upload(year_db, week)
    result = aggregator.aggregate(year_db, upload)

    assert result["period"] == {
        "upload_id": upload.id, "week_key": week, "period_start": answer["period_start"],
        "period_end": answer["period_end"], "days": answer["days"],
    }
    kpi = dict(result["kpi"])
    assert kpi.pop("pending") == answer["kpi"]["in_progress"] + answer["kpi"]["on_hold"]
    assert kpi == answer["kpi"]
    assert {i["name"]: i["count"] for i in result["by_type"]} == answer["by_type"]
    assert {i["name"]: i["count"] for i in result["by_channel"]} == answer["by_channel"]
    assert result["top_products"] == answer["top_products"]
    assert aggregator.defects_by_product(year_db, upload.id) == answer["defects_by_product"]
    assert sum(i["count"] for i in result["by_type"]) == answer["row_count"]


@pytest.mark.parametrize("week", WEEKS[1:])
def test_comparison_matches_answers(year_db, week):
    """V-1: 7절 비교 숫자(직전 주 기준)."""
    answer = ANSWERS[week]["compare_with_previous"]
    metrics = compare.build_metrics(year_db, _upload(year_db, week), _upload(year_db, answer["compare_week"]))
    result = metrics["compare"]
    assert result["previous"]["week_key"] == answer["compare_week"]
    keys = ("prev", "curr", "delta", "prev_daily", "curr_daily", "rate_pct")
    got = {line["name"]: {k: line[k] for k in keys} for line in result["by_type"]}
    want = {name: {k: v[k] for k in keys} for name, v in answer["by_type"].items()}
    assert got == want


def test_w48_demo_numbers(year_db):
    metrics = compare.build_metrics(year_db, _upload(year_db, "2026-W48"), _upload(year_db, "2026-W47"))
    delivery = next(line for line in metrics["compare"]["by_type"] if line["name"] == "배송")
    assert (delivery["prev"], delivery["curr"], delivery["delta"], delivery["rate_pct"]) == (38, 52, 14, 36.8)
    assert metrics["compare"]["basis"] == "count" and metrics["compare"]["same_length"] is True
    assert metrics["compare"]["total"]["rate_pct"] == 3.6  # 778 → 806건
    assert metrics["top_products"][0] == {"product": "무선 이어폰 T5", "count": 111}
    assert aggregator.defects_by_product(year_db, _upload(year_db, "2026-W48").id)["무선 이어폰 T5"] == 12


def test_different_period_lengths_use_daily_average(year_db):
    """W02(7일)를 W01(4일)과 비교하면 일평균 기준이 된다."""
    result = compare.build_metrics(year_db, _upload(year_db, "2026-W02"), _upload(year_db, "2026-W01"))["compare"]
    assert result["basis"] == "daily_avg" and result["same_length"] is False
    assert (result["previous"]["days"], result["current"]["days"]) == (4, 7)
    total = result["total"]
    assert (total["prev"], total["curr"]) == (450, 788)
    assert (total["prev_daily"], total["curr_daily"]) == (112.5, 112.57)
    assert total["rate_pct"] == 0.1  # 건수는 75% 늘었지만 일평균은 거의 그대로
    delivery = next(line for line in result["by_type"] if line["name"] == "배송")
    assert delivery["delta"] == 16 and delivery["rate_pct"] == -1.3


# 아래 시험들은 db 픽스처가 테이블을 비운다. year_db를 쓰는 시험은 이 위에 둔다.


def test_xlsx_gives_same_numbers_as_csv(db):
    """같은 주를 엑셀로 올려도 숫자가 같다."""
    user = make_user(db, "up@example.com", "uploader")
    path = DATA / "samples" / "W48.xlsx"
    upload = save_upload(db, user, parse_upload(path.name, path.read_bytes()))
    result = aggregator.aggregate(db, upload)
    answer = ANSWERS["2026-W48"]
    kpi = {k: v for k, v in result["kpi"].items() if k != "pending"}
    assert kpi == answer["kpi"] and result["top_products"] == answer["top_products"]


def test_empty_values_and_zero_baseline(db):
    user = make_user(db, "up@example.com", "uploader")
    rows_prev = [{**ROW, "상담ID": "P1", "접수일시": "2026-11-16 10:00:00", "만족도": "", "문의유형": "환불", "상품명": ""}]
    rows_curr = [
        {**ROW, "상담ID": "C1", "만족도": "4"},
        {**ROW, "상담ID": "C2", "만족도": "5", "처리상태": "보류"},
        {**ROW, "상담ID": "C3", "만족도": "5", "처리상태": "처리중", "문의내용": "50% 할인_쿠폰 문의"},
    ]
    prev = save_upload(db, user, parse_upload("p.csv", csv_bytes(rows_prev)))
    curr = save_upload(db, user, parse_upload("c.csv", csv_bytes(rows_curr)))

    p = aggregator.aggregate(db, prev)
    assert p["kpi"]["avg_satisfaction"] is None and p["kpi"]["satisfaction_count"] == 0
    assert p["top_products"] == []
    c = aggregator.aggregate(db, curr)
    assert c["kpi"]["completion_rate"] == 33.3 and c["kpi"]["pending"] == 2
    assert c["kpi"]["avg_satisfaction"] == 4.67  # 14/3 = 4.666…
    assert [i["count"] for i in c["by_type"]] == [3, 0, 0, 0, 0, 0]  # 0건 유형도 나온다

    result = compare.compare_metrics(c, p)
    lines = {line["name"]: line for line in result["by_type"]}
    assert lines["배송"]["rate_pct"] is None and lines["배송"]["delta"] == 3  # 비교 기준 0건 → 비율 없음
    assert lines["환불"]["rate_pct"] == -100.0
    assert result["avg_satisfaction"] == {"prev": None, "curr": 4.67, "diff": None}
    assert result["completion_rate"]["diff"] == -66.7
    assert compare.build_metrics(db, curr)["compare"] is None  # 비교 기준 없음


def test_rounding_is_half_up():
    from fractions import Fraction

    assert compare._round(Fraction(8625, 100), 1) == 86.3  # 86.25 → 86.3 (은행가 반올림이면 86.2)
    assert compare._round(Fraction(-1625, 100), 1) == -16.3
    assert compare._round(Fraction(1, 3), 2) == 0.33
