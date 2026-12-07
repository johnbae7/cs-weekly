"""경영진(수신자·exec)의 이슈·추이 현황 열람 — 읽기 전용 (2026-12-07 팀장 결정, docs/prd.md 4.5·8.5).

규칙은 services/reports.can_view_overview 한 곳에 있다.
- 이슈 목록(API-25): 모든 부서를 본다. 바꿀 수 있는 것은 경영진 담당 이슈뿐이다(API-26, A4-6 그대로).
- 추이(API-27): 게시된 모든 주(1·2트랙)의 집계 숫자를 본다. 보고서 본문 열람 범위(API-06)는 그대로다.
"""

import pytest
from sqlalchemy import text

from app.models import User
from app.services import issues as issue_service
from app.services.reports import can_view_overview
from tests.helpers import auth, events
from tests.test_uploads import ROW, csv_bytes, upload

# 2026년 ISO 주의 화요일
DAYS = {"W18": "2026-04-28", "W19": "2026-05-05", "W20": "2026-05-12", "W21": "2026-05-19"}


def _week(client, user, week, rows):
    data = csv_bytes([{**ROW, "상담ID": f"{week}-{i}", "접수일시": f"{DAYS[week]} 10:00"} for i in range(rows)])
    res = upload(client, user, f"{week}.csv", data)
    assert res.status_code == 201
    return res.json()["id"]


def _report(db, world, upload_id, track, published=True):
    """보고서 한 건을 바로 넣는다(생성 과정은 다른 시험이 본다)."""
    report_id = db.execute(
        text(
            "INSERT INTO reports (upload_id, requested_by, status, track, published_at) "
            "VALUES (:up, :u, :s, :t, CASE WHEN :p THEN now() END) RETURNING id"
        ),
        {"up": upload_id, "u": world["uploader"].id, "s": "DELIVERED" if published else "PENDING_APPROVAL", "t": track, "p": published},
    ).scalar_one()
    db.commit()
    return report_id


def _issue(db, report_id, department, title):
    issue_id = db.execute(
        text(
            "INSERT INTO issues (report_id, rule, title, product_or_type, department) "
            "VALUES (:r, 'R2', :t, :t, :d) RETURNING id"
        ),
        {"r": report_id, "t": title, "d": department},
    ).scalar_one()
    db.commit()
    return issue_id


@pytest.fixture
def board(client, db, world):
    """W18 게시 전, W19 2트랙(자동 게시), W20 1트랙(승인 후 게시), W21 2트랙. 이슈는 부서마다 1건."""
    up = world["uploader"]
    uploads = {week: _week(client, up, week, rows) for week, rows in (("W18", 1), ("W19", 2), ("W20", 3), ("W21", 4))}
    reports = {
        "pending": _report(db, world, uploads["W18"], "REVIEW", published=False),
        "auto": _report(db, world, uploads["W19"], "AUTO"),
        "review": _report(db, world, uploads["W20"], "REVIEW"),
        "auto2": _report(db, world, uploads["W21"], "AUTO"),
    }
    issues = {
        "cs": _issue(db, reports["review"], "cs", "결제 문의 급증"),
        "ops": _issue(db, reports["auto"], "ops", "T5 불량 문의 5건"),
        "exec": _issue(db, reports["review"], "exec", "환불 문의 급증"),
    }
    return {"reports": reports, "issues": issues}


def _issues(client, user, query=""):
    res = client.get(f"/api/issues{query}", headers=auth(user))
    assert res.status_code == 200
    return res.json()["items"]


def _weeks(client, user, query=""):
    res = client.get(f"/api/trends?weeks=12{query}", headers=auth(user))
    assert res.status_code == 200, res.text
    return [w["week_key"][-3:] for w in res.json()["weeks"]]


# ---------------------------------------------------------------- 규칙 함수


def test_overview_rule_is_reviewer_and_exec_only():
    def user(role, group=None):
        return User(email="x@example.com", role=role, recipient_group=group, status="ACTIVE")

    assert can_view_overview(user("reviewer"))
    assert can_view_overview(user("recipient", "exec"))
    for other in (user("recipient", "cs"), user("recipient", "ops"), user("uploader"), user(None)):
        assert not can_view_overview(other)
    # 수정 권한은 넓어지지 않는다: 경영진은 경영진 담당 이슈만
    boss = user("recipient", "exec")
    assert issue_service.can_edit(boss, "exec") and not issue_service.can_edit(boss, "cs") and not issue_service.can_edit(boss, "ops")


# ---------------------------------------------------------------- 이슈 목록 (API-25)


def test_exec_lists_issues_of_every_department_read_only(client, world, board):
    items = _issues(client, world["exec1"])
    assert sorted(i["department"] for i in items) == ["cs", "exec", "ops"]
    assert {i["department"]: i["editable"] for i in items} == {"cs": False, "ops": False, "exec": True}
    # 부서 필터도 모든 부서를 대상으로 한다
    for department in ("cs", "ops", "exec"):
        assert [i["department"] for i in _issues(client, world["exec1"], f"?department={department}")] == [department]
    assert [i["department"] for i in _issues(client, world["exec1"], "?status=OPEN&department=ops")] == ["ops"]


def test_exec_gets_no_link_to_reports_it_cannot_open(client, world, board):
    """2트랙 보고서에서 판정된 이슈는 보이지만, 그 보고서는 열 수 없다고 표시한다(화면이 링크를 내지 않게)."""
    by_dept = {i["department"]: i for i in _issues(client, world["exec1"])}
    assert by_dept["ops"]["report_id"] == board["reports"]["auto"] and by_dept["ops"]["report_viewable"] is False
    assert by_dept["cs"]["report_viewable"] is True and by_dept["exec"]["report_viewable"] is True
    assert all(i["report_viewable"] for i in _issues(client, world["reviewer"]))
    assert all(i["report_viewable"] and i["editable"] for i in _issues(client, world["ops1"]))


def test_other_recipients_and_uploader_keep_their_scope(client, world, board):
    """회귀: CS팀·상품물류 수신자는 자기 부서만, 작성자는 403, 검토자는 전체."""
    assert [i["department"] for i in _issues(client, world["cs1"])] == ["cs"]
    assert [i["department"] for i in _issues(client, world["ops1"])] == ["ops"]
    assert _issues(client, world["cs1"], "?department=ops") == []
    assert _issues(client, world["ops1"], "?department=exec") == []
    assert client.get("/api/issues", headers=auth(world["uploader"])).status_code == 403
    assert sorted(i["department"] for i in _issues(client, world["reviewer"])) == ["cs", "exec", "ops"]
    assert all(i["editable"] for i in _issues(client, world["reviewer"]))


# ---------------------------------------------------------------- 이슈 수정 (API-26)


@pytest.mark.parametrize("department", ["cs", "ops"])
def test_exec_cannot_change_other_departments_issue(client, db, world, board, department):
    """A4-6 그대로: 볼 수는 있어도 바꾸면 403과 보안 이벤트 1건."""
    issue_id = board["issues"][department]
    res = client.patch(
        f"/api/issues/{issue_id}", json={"status": "IN_PROGRESS", "action_note": "경영진이 대신 입력"}, headers=auth(world["exec1"])
    )
    assert res.status_code == 403 and res.json()["code"] == "FORBIDDEN"
    assert db.execute(text("SELECT status, action_note FROM issues WHERE id = :i"), {"i": issue_id}).one() == ("OPEN", None)
    blocked = [e for e in events(db, "issue_update") if e["result"] == "blocked"]
    assert [(e["user_id"], e["target"], e["reason"]) for e in blocked] == [(world["exec1"].id, f"issue:{issue_id}", "ownership")]
    assert db.execute(text("SELECT count(*) FROM issue_history")).scalar_one() == 0


def test_exec_can_still_work_on_its_own_issue(client, db, world, board):
    issue_id = board["issues"]["exec"]
    res = client.patch(
        f"/api/issues/{issue_id}", json={"status": "IN_PROGRESS", "action_note": "환불 정책 검토"}, headers=auth(world["exec1"])
    )
    assert res.status_code == 200
    body = res.json()
    assert (body["status"], body["action_note"], body["editable"], body["report_viewable"]) == ("IN_PROGRESS", "환불 정책 검토", True, True)
    assert [e["reason"] for e in events(db, "issue_update") if e["result"] == "allowed"] == ["OPEN->IN_PROGRESS"]


# ---------------------------------------------------------------- 추이 (API-27)


def test_exec_trend_covers_every_published_week(client, world, board):
    """경영진은 2트랙 주(W19·W21)도 본다. 게시 전인 W18은 보이지 않는다. 숫자는 집계값뿐이다."""
    assert _weeks(client, world["exec1"]) == ["W19", "W20", "W21"]
    res = client.get("/api/trends?weeks=12", headers=auth(world["exec1"])).json()["weeks"]
    assert [sum(r["count"] for r in w["type_ranks"]) for w in res] == [2, 3, 4]
    assert set(res[0]) == {"week_key", "period_start", "period_end", "type_ranks", "product_ranks"}
    assert _weeks(client, world["exec1"], "&until_week=2026-W20") == ["W19", "W20"]


def test_exec_report_trend_includes_auto_weeks_but_needs_a_viewable_report(client, world, board):
    """보고서 상세의 추이(report_id)도 같은 규칙. 다만 그 보고서를 볼 수 있어야 한다(2트랙 보고서는 403 그대로)."""
    review, auto = board["reports"]["review"], board["reports"]["auto"]
    assert _weeks(client, world["exec1"], f"&report_id={review}") == ["W19", "W20"]  # W20까지, 2트랙 W19 포함
    assert client.get(f"/api/trends?report_id={auto}", headers=auth(world["exec1"])).status_code == 403
    assert client.get(f"/api/trends?report_id={board['reports']['pending']}", headers=auth(world["exec1"])).status_code == 403


def test_trend_scope_of_other_roles_is_unchanged(client, world, board):
    assert _weeks(client, world["cs1"]) == ["W19", "W20", "W21"]  # CS팀은 원래 1·2트랙 게시 주를 본다
    assert _weeks(client, world["ops1"]) == ["W19", "W20", "W21"]
    assert _weeks(client, world["uploader"]) == ["W18", "W19", "W20", "W21"]  # 본인이 올린 것
    assert _weeks(client, world["reviewer"]) == ["W18", "W19", "W20", "W21"]


# ---------------------------------------------------------------- 보고서 열람 범위는 그대로 (API-05·06)


def test_exec_still_cannot_open_auto_track_reports(client, db, world, board):
    auto, review = board["reports"]["auto"], board["reports"]["review"]
    assert client.get(f"/api/reports/{auto}", headers=auth(world["exec1"])).status_code == 403
    assert client.get(f"/api/reports/{review}", headers=auth(world["exec1"])).status_code == 200
    assert [r["id"] for r in client.get("/api/reports", headers=auth(world["exec1"])).json()["items"]] == [review]
    blocked = [e for e in events(db, "report_read") if e["result"] == "blocked"]
    assert [(e["user_id"], e["target"]) for e in blocked] == [(world["exec1"].id, f"report:{auto}")]
    # 주간·월간 비교의 범위도 그대로다(1트랙 주만)
    options = client.get("/api/compare/options", headers=auth(world["exec1"])).json()
    assert [w["week_key"][-3:] for w in options["weeks"]] == ["W20"]
