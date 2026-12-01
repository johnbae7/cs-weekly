"""참고용 비교(조회 전용): 임의의 두 주, 두 달."""

import json
from pathlib import Path

import pytest
from sqlalchemy import text

from tests.helpers import auth, make_user

DATA = Path(__file__).resolve().parents[2] / "data" / "year2026"
ANSWERS = json.loads((DATA / "answers.json").read_text(encoding="utf-8"))["weeks"]
WEEKS = ("W40", "W41", "W42", "W43", "W44", "W45", "W46", "W47", "W48")


def _load(client, user, weeks=WEEKS):
    for week in weeks:
        path = DATA / f"{week}.csv"
        res = client.post("/api/uploads", files={"file": (path.name, path.read_bytes())}, headers=auth(user))
        assert res.status_code == 201, res.text


def _counts(db):
    return [db.execute(text(f"SELECT count(*) FROM {t}")).scalar_one() for t in ("reports", "issues", "deliveries")]


def test_any_two_weeks_can_be_compared(client, db, world):
    """떨어져 있는 두 주(W48과 W40)도 비교된다. 숫자는 정답 파일과 같고, 보고서·이슈는 만들어지지 않는다."""
    _load(client, world["uploader"])
    res = client.get("/api/compare/weeks?current=2026-W48&previous=2026-W40", headers=auth(world["cs1"]))
    assert res.status_code == 200, res.text
    body = res.json()
    compare = body["compare"]
    assert (compare["current"]["week_key"], compare["previous"]["week_key"]) == ("2026-W48", "2026-W40")
    assert compare["basis"] == "count"
    assert (compare["total"]["prev"], compare["total"]["curr"]) == (ANSWERS["2026-W40"]["row_count"], 806)
    by_type = {line["name"]: line for line in compare["by_type"]}
    for name, count in ANSWERS["2026-W48"]["by_type"].items():
        assert by_type[name]["curr"] == count and by_type[name]["prev"] == ANSWERS["2026-W40"]["by_type"][name]
    assert body["kpi"]["current"]["total"] == 806
    assert body["top_products"]["current"][0] == {"product": "무선 이어폰 T5", "count": 111}
    assert _counts(db) == [0, 0, 0]  # 조회만 한다


def test_month_comparison_counts_by_received_date(client, db, world):
    """10월과 11월. 달 경계에 걸친 주(W40 9/28~10/4, W44 10/26~11/1)는 그 달 날짜만 센다."""
    _load(client, world["uploader"])
    res = client.get("/api/compare/months?current=2026-11&previous=2026-10", headers=auth(world["reviewer"]))
    assert res.status_code == 200, res.text
    compare = res.json()["compare"]
    october = db.execute(text(
        "SELECT count(*) FROM consults WHERE received_at >= '2026-10-01+09' AND received_at < '2026-11-01+09'"
    )).scalar_one()
    november = db.execute(text("SELECT count(*) FROM consults WHERE received_at >= '2026-11-01+09'")).scalar_one()
    assert (compare["total"]["prev"], compare["total"]["curr"]) == (october, november)
    assert october + november < sum(ANSWERS[f"2026-{w}"]["row_count"] for w in WEEKS)  # 9월 말 날짜는 빠진다
    assert sum(line["curr"] for line in compare["by_type"]) == november
    # 10월은 31일 모두, 11월은 30일 중 29일(11/30은 아직 올리지 않은 W49) → 일평균으로 비교
    assert (compare["previous"]["days"], compare["current"]["days"]) == (31, 29)
    assert compare["basis"] == "daily_avg"
    assert compare["current"]["missing"] == [{"start": "2026-11-30", "end": "2026-11-30"}]
    assert compare["previous"]["missing"] == [] and compare["current"]["label"] == "2026년 11월"


def test_options_list_weeks_and_months_with_missing_days(client, db, world):
    _load(client, world["uploader"], ("W44", "W46"))
    body = client.get("/api/compare/options", headers=auth(world["uploader"])).json()
    assert [w["week_key"] for w in body["weeks"]] == ["2026-W44", "2026-W46"]
    months = {m["month"]: m for m in body["months"]}
    assert set(months) == {"2026-10", "2026-11"}
    assert (months["2026-10"]["days"], months["2026-10"]["days_total"]) == (6, 31)
    assert months["2026-11"]["days"] == 8  # 11/1, 11/9~11/15
    assert months["2026-11"]["missing"] == [
        {"start": "2026-11-02", "end": "2026-11-08"}, {"start": "2026-11-16", "end": "2026-11-30"},
    ]


def test_latest_upload_per_week_is_used(client, db, world):
    """같은 주를 두 번 올려도 겹쳐 세지 않는다."""
    _load(client, world["uploader"], ("W47", "W47", "W48"))
    compare = client.get(
        "/api/compare/months?current=2026-11&previous=2026-11", headers=auth(world["uploader"])
    )
    assert compare.status_code == 400  # 같은 달
    weeks = client.get("/api/compare/weeks?current=2026-W48&previous=2026-W47", headers=auth(world["uploader"])).json()
    assert weeks["compare"]["total"]["prev"] == 778


def test_bad_requests(client, db, world):
    _load(client, world["uploader"], ("W48",))
    get = lambda path: client.get(path, headers=auth(world["uploader"]))
    assert get("/api/compare/weeks?current=2026-W48&previous=2026-W48").status_code == 400
    assert get("/api/compare/weeks?current=2026-W48&previous=2026-W01").status_code == 404
    assert get("/api/compare/weeks?current=W48&previous=2026-W47").status_code == 400
    assert get("/api/compare/months?current=2026-13&previous=2026-11").status_code == 400
    assert get("/api/compare/months?current=2026-11&previous=2026-03").status_code == 404
    assert client.get("/api/compare/options").status_code == 401


@pytest.mark.parametrize("status", ["PENDING", "REJECTED"])
def test_unapproved_accounts_are_refused(client, db, status):
    user = make_user(db, "x@example.com", None, status=status)
    for path in ("/api/compare/options", "/api/compare/weeks?current=2026-W48&previous=2026-W47"):
        res = client.get(path, headers=auth(user))
        assert res.status_code == 403 and res.json()["code"] == "NOT_APPROVED"
