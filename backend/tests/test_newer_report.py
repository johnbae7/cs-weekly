"""더 최신 보고서 안내 — API-06 응답의 newer_report (2026-12-07 팀장 결정, docs/prd.md 8.3).

지난 보고서를 열면 "더 최신 보고서가 있습니다"를 안내한다. 열람은 막지 않는다.
- 더 최신의 기준은 보고서 번호가 아니라 그 보고서 업로드의 기간 끝(period_end)이다.
- 게시된(published_at 있음) 보고서 가운데 보는 사람이 can_view로 볼 수 있는 것만, 가장 최근 기간 하나.
판정은 services/reports.newer_report 한 곳에 있다.
"""

import pytest
from sqlalchemy import text

from app.models import Report
from app.services.reports import can_view
from tests.helpers import auth, make_user
from tests.test_uploads import ROW, csv_bytes, upload

# 2026년 ISO 주의 화요일
DAYS = {"W18": "2026-04-28", "W19": "2026-05-05", "W20": "2026-05-12", "W21": "2026-05-19", "W22": "2026-05-26"}


def _week(client, user, week):
    data = csv_bytes([{**ROW, "상담ID": f"{week}-{user.id}", "접수일시": f"{DAYS[week]} 10:00"}])
    res = upload(client, user, f"{week}.csv", data)
    assert res.status_code == 201, res.text
    return res.json()["id"]


def _report(db, owner, upload_id, track="AUTO", status="DELIVERED"):
    """보고서 한 건을 바로 넣는다. 게시 여부는 상태로 정한다(DELIVERED만 게시)."""
    report_id = db.execute(
        text(
            "INSERT INTO reports (upload_id, requested_by, status, track, published_at) "
            "VALUES (:up, :u, :s, :t, CASE WHEN :p THEN now() END) RETURNING id"
        ),
        {"up": upload_id, "u": owner.id, "s": status, "t": track, "p": status == "DELIVERED"},
    ).scalar_one()
    db.commit()
    return report_id


def _newer(client, user, report_id):
    res = client.get(f"/api/reports/{report_id}", headers=auth(user))
    assert res.status_code == 200, res.text
    return res.json()["newer_report"]


@pytest.fixture
def weeks(client, db, world):
    """W19·W20·W21에 게시된 2트랙 보고서. 번호는 기간과 반대 순서로 만든다(W21이 가장 작은 번호)."""
    up = world["uploader"]
    uploads = {week: _week(client, up, week) for week in ("W19", "W20", "W21")}
    reports = {week: _report(db, up, uploads[week]) for week in ("W21", "W20", "W19")}
    assert reports["W21"] < reports["W20"] < reports["W19"]
    return {"uploads": uploads, "reports": reports}


def test_older_report_points_to_the_most_recent_period(client, world, weeks):
    reports = weeks["reports"]
    for user in (world["reviewer"], world["uploader"], world["cs1"], world["ops1"]):
        newer = _newer(client, user, reports["W19"])
        # 번호가 더 큰 보고서가 아니라 기간이 가장 늦은 보고서 하나(W20이 아니라 W21)
        # 기간은 업로드한 자료의 처음·마지막 접수일이다(이 시험은 주마다 하루치 1건)
        assert newer == {"id": reports["W21"], "week_key": "2026-W21", "period_start": DAYS["W21"], "period_end": DAYS["W21"]}
        assert _newer(client, user, reports["W20"])["id"] == reports["W21"]


def test_latest_report_has_no_newer_report(client, world, weeks):
    for user in (world["reviewer"], world["uploader"], world["cs1"]):
        assert _newer(client, user, weeks["reports"]["W21"]) is None


def test_single_report_has_no_newer_report(client, db, world):
    report_id = _report(db, world["uploader"], _week(client, world["uploader"], "W19"))
    assert _newer(client, world["cs1"], report_id) is None


@pytest.mark.parametrize("status", ["PENDING_APPROVAL", "REJECTED", "GENERATION_FAILED", "GENERATING", "APPROVED"])
def test_unpublished_reports_are_never_suggested(client, db, world, weeks, status):
    """기간이 더 늦어도 게시되지 않은 보고서(승인 대기·반려·생성 실패·생성 중·게시 처리 전)는 안내하지 않는다."""
    up = world["uploader"]
    later = _report(db, up, _week(client, up, "W22"), track="REVIEW", status=status)
    for user in (world["reviewer"], up, world["cs1"]):
        assert _newer(client, user, weeks["reports"]["W21"]) is None
        assert _newer(client, user, weeks["reports"]["W19"])["id"] == weeks["reports"]["W21"]
    # 게시되지 않은 보고서를 열 수 있는 사람(팀장·요청한 작성자)에게도 그 보고서는 '지난 보고서'가 아니다
    assert _newer(client, world["reviewer"], later) is None


def test_other_reports_of_the_same_period_are_not_newer(client, db, world, weeks):
    """같은 기간의 재상신·반려·승인 대기 보고서는 대상이 아니다. 같은 기간에 게시된 보고서도 '더 최신'이 아니다."""
    up, upload_id = world["uploader"], weeks["uploads"]["W21"]
    rejected = _report(db, up, upload_id, track="REVIEW", status="REJECTED")
    pending = _report(db, up, upload_id, track="REVIEW", status="PENDING_APPROVAL")
    republished = _report(db, up, upload_id, track="REVIEW")
    for report_id in (weeks["reports"]["W21"], rejected, pending, republished):
        assert _newer(client, world["reviewer"], report_id) is None
    # 지난 주에서는 가장 최근 기간의 게시 보고서 가운데 나중에 게시된 것 하나
    assert _newer(client, world["reviewer"], weeks["reports"]["W19"])["id"] == republished


def test_exec_is_not_pointed_to_auto_track_reports(client, db, world):
    """경영진은 1트랙만 열람한다. 더 최신인 2트랙 보고서는 안내하지 않는다(can_view 그대로)."""
    up = world["uploader"]
    review_old = _report(db, up, _week(client, up, "W19"), track="REVIEW")
    review_new = _report(db, up, _week(client, up, "W20"), track="REVIEW")
    auto_latest = _report(db, up, _week(client, up, "W21"), track="AUTO")
    assert _newer(client, world["exec1"], review_old)["id"] == review_new
    assert _newer(client, world["exec1"], review_new) is None
    # 같은 보고서에서 CS팀·팀장에게는 2트랙 최신 보고서를 안내한다
    assert _newer(client, world["cs1"], review_new)["id"] == auto_latest
    assert _newer(client, world["reviewer"], review_new)["id"] == auto_latest
    # 안내한 보고서는 실제로 열 수 있고, 안내하지 않은 보고서는 여전히 403이다
    assert client.get(f"/api/reports/{review_new}", headers=auth(world["exec1"])).status_code == 200
    assert client.get(f"/api/reports/{auto_latest}", headers=auth(world["exec1"])).status_code == 403


def test_uploader_is_pointed_only_within_own_reports(client, db, world):
    """작성자는 자기 보고서 범위에서만: 다른 작성자가 만든 더 최신 보고서는 안내하지 않는다."""
    mine, other = world["uploader"], make_user(db, "up2@example.com", "uploader", name="다른작성자")
    my_old = _report(db, mine, _week(client, mine, "W19"))
    my_new = _report(db, mine, _week(client, mine, "W20"))
    others_latest = _report(db, other, _week(client, other, "W21"))
    assert _newer(client, mine, my_old)["id"] == my_new
    assert _newer(client, mine, my_new) is None
    assert _newer(client, other, others_latest) is None
    # 수신자·팀장에게는 작성자와 상관없이 가장 최근 기간을 안내한다
    assert _newer(client, world["cs1"], my_new)["id"] == others_latest
    assert _newer(client, world["reviewer"], my_new)["id"] == others_latest


def test_suggested_report_is_always_viewable(client, db, world):
    """안내하는 보고서는 보는 사람이 can_view로 볼 수 있는 것이어야 한다(안내가 403 화면으로 이어지지 않게)."""
    up = world["uploader"]
    oldest = _report(db, up, _week(client, up, "W18"), track="REVIEW")
    _report(db, up, _week(client, up, "W19"), track="REVIEW")
    _report(db, up, _week(client, up, "W20"), track="AUTO")
    _report(db, up, _week(client, up, "W21"), track="REVIEW", status="PENDING_APPROVAL")
    for user in (world["reviewer"], up, world["cs1"], world["cs2"], world["ops1"], world["exec1"]):
        newer = _newer(client, user, oldest)
        assert newer is not None
        target = db.get(Report, newer["id"])
        assert target.published_at is not None and can_view(user, target)
        assert client.get(f"/api/reports/{newer['id']}", headers=auth(user)).status_code == 200


def test_newer_report_does_not_block_the_old_report(client, world, weeks):
    """안내만 한다: 지난 보고서의 상세는 그대로 200이고 내용도 그대로 준다."""
    res = client.get(f"/api/reports/{weeks['reports']['W19']}", headers=auth(world["cs1"]))
    assert res.status_code == 200
    body = res.json()
    assert body["week_key"] == "2026-W19" and body["newer_report"]["week_key"] == "2026-W21"
