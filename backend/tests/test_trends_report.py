"""보고서 상세의 4주 추이 (API-27 until_week·report_id, 2026-12-02 팀장 지시).

보고서에 저장하지 않고 열 때 계산한다. 보는 사람의 조회 범위(T-36) 안에서 그 보고서 주까지 최근 4개 주를 보여 주고,
끝 주는 그 보고서가 쓴 업로드로 계산해 본문 숫자와 맞춘다.
"""

import pytest

from tests.helpers import auth, make_user
from tests.test_uploads import ROW, csv_bytes, upload

# 2026년 ISO 주의 화요일
DAYS = {"W18": "2026-04-28", "W19": "2026-05-05", "W20": "2026-05-12", "W21": "2026-05-19", "W22": "2026-05-26"}


def _week(client, user, week, rows, name=None):
    data = csv_bytes([{**ROW, "상담ID": f"{week}-{i}", "접수일시": f"{DAYS[week]} 10:00"} for i in range(rows)])
    res = upload(client, user, name or f"{week}.csv", data)
    assert res.status_code == 201
    return res.json()["id"]


def _total(week):
    return sum(r["count"] for r in week["type_ranks"])


@pytest.fixture
def w21(client, world):
    """작성자가 W18~W22를 올리고 W21 보고서(자동 게시)를 만든 뒤, 같은 주(W21)를 한 번 더 올린다."""
    up = world["uploader"]
    for week, rows in (("W18", 1), ("W19", 2), ("W20", 4), ("W22", 6)):
        _week(client, up, week, rows)
    first = _week(client, up, "W21", 3)
    res = client.post("/api/reports", json={"upload_id": first, "request_review": False}, headers=auth(up))
    report_id = res.json()["id"]
    _week(client, up, "W21", 5, name="W21_again.csv")  # 같은 주를 나중에 다시 올림(행 5개)
    return report_id


def _trend(client, user, **params):
    query = "&".join(f"{k}={v}" for k, v in params.items())
    return client.get(f"/api/trends?{query}", headers=auth(user))


def test_report_trend_ends_at_report_week_for_uploader_and_reviewer(client, world, w21):
    for user in (world["uploader"], world["reviewer"]):
        weeks = _trend(client, user, report_id=w21).json()["weeks"]
        assert [w["week_key"] for w in weeks] == ["2026-W18", "2026-W19", "2026-W20", "2026-W21"]
        assert [_total(w) for w in weeks] == [1, 2, 4, 3]  # 끝 주는 보고서가 쓴 업로드(3건), 나중 업로드(5건)가 아니다


def test_plain_trend_is_unchanged(client, world, w21):
    weeks = _trend(client, world["reviewer"]).json()["weeks"]
    assert [w["week_key"] for w in weeks] == ["2026-W19", "2026-W20", "2026-W21", "2026-W22"]
    assert _total(weeks[2]) == 5  # 인자가 없으면 지금처럼 같은 주의 가장 나중 업로드


def test_until_week_limits_end_and_validates_format(client, world, w21):
    weeks = _trend(client, world["reviewer"], until_week="2026-W20").json()["weeks"]
    assert [w["week_key"] for w in weeks] == ["2026-W18", "2026-W19", "2026-W20"]
    for bad in ("2026-20", "2026-W54", "2026-W00", "26-W21", "2026-w21"):
        res = _trend(client, world["reviewer"], until_week=bad)
        assert res.status_code == 400 and res.json()["code"] == "VALIDATION_ERROR"
    assert _trend(client, world["reviewer"], until_week="2026-W21", report_id=w21).status_code == 400


def test_recipient_sees_only_weeks_published_to_group(client, world, w21):
    """수신자는 자기 그룹에 게시된 주만 본다. W18~W20은 보고서가 없어 보이지 않는다(T-36)."""
    weeks = _trend(client, world["cs1"], report_id=w21).json()["weeks"]
    assert [w["week_key"] for w in weeks] == ["2026-W21"] and _total(weeks[0]) == 3


def test_report_trend_needs_permission_to_see_report(client, db, world, w21):
    other = make_user(db, "up2@example.com", "uploader", name="다른작성자")
    assert _trend(client, other, report_id=w21).status_code == 403  # 남의 보고서
    assert _trend(client, other, report_id=999).status_code == 403  # 없는 보고서도 같은 403
    assert _trend(client, world["reviewer"], report_id=999).status_code == 404
    assert _trend(client, world["exec1"], report_id=w21).status_code == 403  # 자동 게시는 경영진 대상이 아니다


def test_report_id_errors_match_report_detail(client, db, world, w21):
    """/trends?report_id의 권한 실패는 보고서 상세(API-06)와 같다: 작성자·수신자는 없는 것·남의 것 모두 403, 검토자는 404."""
    other = make_user(db, "up2@example.com", "uploader", name="다른작성자")
    pending = client.post(  # 게시 전 보고서(수신자는 볼 수 없다)
        "/api/reports", json={"upload_id": _week(client, world["uploader"], "W20", 1, name="W20b.csv"), "request_review": True},
        headers=auth(world["uploader"]),
    ).json()["id"]
    for user in (other, world["cs1"], world["exec1"], world["uploader"], world["reviewer"]):
        for report_id in (w21, pending, 999):
            detail = client.get(f"/api/reports/{report_id}", headers=auth(user)).status_code
            trend = _trend(client, user, report_id=report_id).status_code
            assert trend == detail, (user.email, report_id, trend, detail)
    assert _trend(client, world["cs1"], report_id=999).status_code == 403
    assert _trend(client, world["reviewer"], report_id=999).status_code == 404
