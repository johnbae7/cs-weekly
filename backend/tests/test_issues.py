"""9단계: 이슈·추이 (docs/prd.md 8.5, 12.1 이슈 / T6-1-1 ~ T6-4-1)."""

from pathlib import Path

import pytest
from sqlalchemy import text

from tests.helpers import auth, events, make_user
from tests.test_uploads import ROW, csv_bytes, upload

DATA = Path(__file__).resolve().parents[2] / "data"


def _defect_rows(product, count, prefix, when="2026-11-23 10:00:00"):
    return [
        {**ROW, "상담ID": f"{prefix}-{i}", "상품명": product, "문의유형": "상품 문의", "문의내용": f"{product} 불량입니다", "접수일시": when}
        for i in range(count)
    ]


def _generate(client, user, rows, name="a.csv", compare=None):
    upload_id = upload(client, user, name, csv_bytes(rows)).json()["id"]
    body = {"upload_id": upload_id} | ({"compare_upload_id": compare} if compare else {})
    report_id = client.post("/api/reports", json=body, headers=auth(user)).json()["id"]
    return upload_id, report_id


def _approve(client, world, report_id):
    """이슈는 보고서가 게시될 때 생긴다(2026-12-02). 1트랙 보고서를 팀장이 승인해 게시한다."""
    res = client.post(f"/api/reports/{report_id}/approve", json={"reasons_confirmed": True}, headers=auth(world["reviewer"]))
    assert res.status_code == 200


@pytest.fixture
def issue(client, db, world):
    """T5 불량 5건으로 판정된 R2 이슈 1건(담당 ops, OPEN). 승인·게시 뒤에 생긴다."""
    _, report_id = _generate(client, world["uploader"], _defect_rows("T5", 5, "D"))
    assert db.execute(text("SELECT count(*) FROM issues")).scalar_one() == 0  # 승인 전에는 이슈가 없다
    _approve(client, world, report_id)
    return db.execute(text("SELECT id, department, status FROM issues")).one()


def _patch(client, user, issue_id, **body):
    return client.patch(f"/api/issues/{issue_id}", json=body, headers=auth(user))


# ---------------------------------------------------------------- 목록 (API-25)


def test_list_is_scoped_by_role_and_group(client, db, world, issue):
    db.execute(
        text("INSERT INTO issues (report_id, rule, title, product_or_type, department) VALUES (1, 'R3', '결제 문의 급증', '결제', 'cs')")
    )
    db.commit()
    everything = client.get("/api/issues", headers=auth(world["reviewer"])).json()["items"]
    assert sorted(i["department"] for i in everything) == ["cs", "ops"]
    assert set(everything[0]) >= {
        "id", "report_id", "rule", "title", "product_or_type", "department", "status", "action_note", "action_result",
        "recurrence_of", "note", "updated_by", "updated_at", "resolved_at",
    }
    assert [i["title"] for i in client.get("/api/issues", headers=auth(world["ops1"])).json()["items"]] == ["T5 불량 문의 5건"]
    assert [i["department"] for i in client.get("/api/issues", headers=auth(world["cs1"])).json()["items"]] == ["cs"]
    # 경영진은 모든 부서의 이슈를 읽는다(2026-12-07, 자세한 시험은 test_exec_overview.py)
    assert sorted(i["department"] for i in client.get("/api/issues", headers=auth(world["exec1"])).json()["items"]) == ["cs", "ops"]
    # 수신자가 다른 부서로 필터를 걸어도 자기 그룹 밖은 나오지 않는다
    assert client.get("/api/issues?department=ops", headers=auth(world["cs1"])).json()["items"] == []
    assert client.get("/api/issues", headers=auth(world["uploader"])).status_code == 403  # 작성자
    assert len(client.get("/api/issues?department=cs", headers=auth(world["reviewer"])).json()["items"]) == 1
    assert len(client.get("/api/issues?status=OPEN", headers=auth(world["reviewer"])).json()["items"]) == 2
    assert client.get("/api/issues?status=RESOLVED", headers=auth(world["reviewer"])).json()["items"] == []
    assert client.get("/api/issues?status=DONE", headers=auth(world["reviewer"])).status_code == 400


# ---------------------------------------------------------------- 조치 입력·상태 변경 (API-26)


def test_department_moves_issue_to_resolved(client, db, world, issue):
    """D-5: 담당 부서가 조치 내용을 넣어 '조치 중', 조치 결과를 넣어 '해결'."""
    ops = world["ops1"]
    assert _patch(client, ops, issue.id, status="IN_PROGRESS").status_code == 400  # 조치 내용 없이
    assert _patch(client, ops, issue.id, status="RESOLVED", action_result="교환").status_code == 409  # 단계를 건너뜀
    res = _patch(client, ops, issue.id, status="IN_PROGRESS", action_note="  제조사에 불량 원인 확인 요청  ")
    assert res.status_code == 200
    body = res.json()
    assert (body["status"], body["action_note"], body["updated_by"], body["resolved_at"]) == ("IN_PROGRESS", "제조사에 불량 원인 확인 요청", ops.id, None)
    assert body["updated_by_name"] == "시험계정"

    missing = _patch(client, ops, issue.id, status="RESOLVED")
    assert missing.status_code == 400 and missing.json()["code"] == "ACTION_RESULT_REQUIRED"
    done = _patch(client, ops, issue.id, status="RESOLVED", action_result="해당 생산분 전량 교환")
    assert done.status_code == 200 and done.json()["status"] == "RESOLVED" and done.json()["resolved_at"] is not None
    assert [e["reason"] for e in events(db, "issue_update") if e["result"] == "allowed"] == ["OPEN->IN_PROGRESS", "IN_PROGRESS->RESOLVED"]


def test_note_and_result_can_be_edited_without_status_change(client, db, world, issue):
    ops = world["ops1"]
    _patch(client, ops, issue.id, status="IN_PROGRESS", action_note="1차 조치")
    res = _patch(client, ops, issue.id, action_note="2차 조치까지 완료")
    assert res.status_code == 200 and (res.json()["status"], res.json()["action_note"]) == ("IN_PROGRESS", "2차 조치까지 완료")
    assert _patch(client, ops, issue.id, action_note="  ").status_code == 400  # 조치 중인데 조치 내용을 비울 수 없다


def test_other_department_and_uploader_cannot_change(client, db, world, issue):
    """A4-6: 다른 부서 이슈 변경은 403과 보안 이벤트."""
    for who in ("cs1", "exec1"):
        assert _patch(client, world[who], issue.id, status="IN_PROGRESS", action_note="x").status_code == 403
    assert _patch(client, world["uploader"], issue.id, status="IN_PROGRESS", action_note="x").status_code == 403
    assert _patch(client, world["cs1"], 999, action_note="x").status_code == 403  # 없는 이슈도 구분해 주지 않는다
    assert _patch(client, world["reviewer"], 999, action_note="x").status_code == 404
    assert db.execute(text("SELECT status FROM issues")).scalar_one() == "OPEN"
    blocked = [e["reason"] for e in events(db, "issue_update") if e["result"] == "blocked"]
    assert blocked == ["ownership", "ownership", "role", "ownership"]


def test_only_reviewer_can_reopen_and_write_note(client, db, world, issue):
    ops, lead = world["ops1"], world["reviewer"]
    _patch(client, ops, issue.id, status="IN_PROGRESS", action_note="조치")
    _patch(client, ops, issue.id, status="RESOLVED", action_result="교환 완료", note="수신자가 쓴 메모")
    assert db.execute(text("SELECT note FROM issues")).scalar_one() is None  # 메모는 검토자만

    blocked = _patch(client, ops, issue.id, status="IN_PROGRESS")
    assert blocked.status_code == 409 and blocked.json()["code"] == "STATE_CONFLICT"  # 수신자는 해결을 되돌릴 수 없다
    assert _patch(client, ops, issue.id, status="OPEN").status_code == 409

    res = _patch(client, lead, issue.id, status="IN_PROGRESS", note="교환 수량 확인이 빠졌습니다")
    assert res.status_code == 200
    body = res.json()
    assert (body["status"], body["note"], body["resolved_at"]) == ("IN_PROGRESS", "교환 수량 확인이 빠졌습니다", None)
    assert body["action_result"] == "교환 완료"  # 이전 조치 결과는 남는다
    mine = client.get("/api/issues", headers=auth(ops)).json()["items"][0]
    assert (mine["status"], mine["note"]) == ("IN_PROGRESS", "교환 수량 확인이 빠졌습니다")  # 담당 부서에 '조치 중'으로 보인다
    assert _patch(client, lead, issue.id, status="OPEN").status_code == 409  # 조치 필요로는 되돌리지 않는다


def test_reviewer_can_change_any_issue(client, db, world, issue):
    lead = world["reviewer"]
    assert _patch(client, lead, issue.id, status="IN_PROGRESS", action_note="팀장이 대신 입력").status_code == 200
    assert _patch(client, lead, issue.id, status="RESOLVED", action_result="처리").status_code == 200


def test_stale_update_is_409(client, db, world, issue):
    from app.core.errors import AppError
    from app.models import Issue
    from app.services import issues as issue_service

    stale = db.get(Issue, issue.id)  # OPEN으로 읽어 둔 상태
    db.execute(text("UPDATE issues SET status = 'IN_PROGRESS', action_note = '다른 사람' WHERE id = :i"), {"i": issue.id})
    db.commit()
    with pytest.raises(AppError) as exc:
        issue_service.update_issue(db, world["ops1"], stale, {"status": "IN_PROGRESS", "action_note": "나"})
    assert exc.value.status_code == 409
    assert db.execute(text("SELECT action_note FROM issues")).scalar_one() == "다른 사람"


# ---------------------------------------------------------------- 재발·8절 (T6-3-1, T6-3-2)


def test_recurrence_links_to_resolved_issue_and_shows_in_section_8(client, db, world, issue):
    ops, up = world["ops1"], world["uploader"]
    _patch(client, ops, issue.id, status="IN_PROGRESS", action_note="원인 확인")

    # 다음 보고서 8절에 미해결 이슈가 나온다
    _, second = _generate(client, up, [{**ROW, "상담ID": "N-1", "접수일시": "2026-11-30 10:00:00"}], "b.csv")
    detail = client.get(f"/api/reports/{second}", headers=auth(up)).json()
    assert detail["metrics_json"]["followups"] == [{
        "issue_id": issue.id, "rule": "R2", "product_or_type": "T5", "open": True,
        "title": "T5 불량 문의 5건", "department": "상품·물류", "status": "조치 중",
        "action_note": "원인 확인", "action_result": None, "recurrence": False, "result_reverted": False,
    }]
    assert "T5 불량 문의 5건" in detail["report_html"] and "조치 중" in detail["report_html"]
    assert db.execute(text("SELECT count(*) FROM issues")).scalar_one() == 1

    # 해결한 뒤 같은 상품이 다시 판정되면 재발로 연결된다
    _patch(client, ops, issue.id, status="RESOLVED", action_result="전량 교환")
    _, third = _generate(client, up, _defect_rows("T5", 6, "R", "2026-12-07 10:00:00"), "c.csv")
    _approve(client, world, third)
    new = db.execute(text("SELECT id, recurrence_of, status, report_id FROM issues ORDER BY id DESC LIMIT 1")).one()
    assert (new.recurrence_of, new.status, new.report_id) == (issue.id, "OPEN", third)

    only = client.get("/api/issues?recurrence_only=true", headers=auth(ops)).json()["items"]
    assert [(i["id"], i["previous_title"], i["previous_action_result"]) for i in only] == [(new.id, "T5 불량 문의 5건", "전량 교환")]
    # 세 번째 보고서의 8절에는 방금 해결된 이슈가 조치 결과와 함께 나온다(새 이슈는 등록 전이라 없다)
    followups = client.get(f"/api/reports/{third}", headers=auth(up)).json()["metrics_json"]["followups"]
    assert [(f["issue_id"], f["status"], f["action_result"]) for f in followups] == [(issue.id, "해결", "전량 교환")]

    # 네 번째 보고서에는 재발 이슈가 '재발'로 표시된다
    _, fourth = _generate(client, up, [{**ROW, "상담ID": "N-2", "접수일시": "2026-12-14 10:00:00"}], "d.csv")
    detail = client.get(f"/api/reports/{fourth}", headers=auth(up)).json()
    assert [(f["issue_id"], f["recurrence"]) for f in detail["metrics_json"]["followups"]] == [(issue.id, False), (new.id, True)]
    assert "(재발)" in detail["report_html"]


def test_recurrence_matches_same_type_across_rules(client, db, world):
    """재발 기준은 같은 상품 또는 같은 문의 유형이다(규칙이 달라도)."""
    db.execute(text("INSERT INTO uploads (uploader_id, period_start, period_end, week_key, file_name, file_type, file_size, row_count) VALUES (:u, '2026-11-02', '2026-11-08', '2026-W45', 'x.csv', 'csv', 1, 1)"), {"u": world["uploader"].id})
    db.execute(text("INSERT INTO reports (upload_id, requested_by, status) VALUES (1, :u, 'DELIVERED')"), {"u": world["uploader"].id})
    db.execute(text("INSERT INTO issues (report_id, rule, title, product_or_type, department, status, action_note, action_result, resolved_at) VALUES (1, 'R3', '예전 이슈', 'T5', 'ops', 'RESOLVED', 'n', '예전 결과', now())"))
    db.commit()
    _, report_id = _generate(client, world["uploader"], _defect_rows("T5", 5, "D"))
    _approve(client, world, report_id)
    row = db.execute(text("SELECT rule, recurrence_of FROM issues ORDER BY id DESC LIMIT 1")).one()
    assert tuple(row) == ("R2", 1)


def test_recurrence_links_only_issues_from_earlier_periods(client, db, world):
    """뒤 기간(W50)에서 해결된 같은 상품 이슈는 앞 기간(W48) 보고서의 재발로 보지 않는다(2026-12-02)."""
    db.execute(text("INSERT INTO uploads (uploader_id, period_start, period_end, week_key, file_name, file_type, file_size, row_count) VALUES (:u, '2026-12-07', '2026-12-13', '2026-W50', 'x.csv', 'csv', 1, 1)"), {"u": world["uploader"].id})
    db.execute(text("INSERT INTO reports (upload_id, requested_by, status) VALUES (1, :u, 'DELIVERED')"), {"u": world["uploader"].id})
    db.execute(text("INSERT INTO issues (report_id, rule, title, product_or_type, department, status, action_note, action_result, resolved_at) VALUES (1, 'R2', '뒤 기간 이슈', 'T5', 'ops', 'RESOLVED', 'n', '결과', now())"))
    db.commit()
    _, report_id = _generate(client, world["uploader"], _defect_rows("T5", 5, "D"))  # 2026-11-23 = W48
    _approve(client, world, report_id)
    row = db.execute(text("SELECT report_id, recurrence_of FROM issues ORDER BY id DESC LIMIT 1")).one()
    assert tuple(row) == (report_id, None)


def test_old_reports_without_issue_fields_still_make_issues():
    """제목·대상을 따로 저장하기 전 보고서는 판정 문구에서 읽는다(review_rules.judge 문구와 짝)."""
    from app.services import issues as issue_service

    reasons = [
        {"rule": "R2", "detail": "무선 이어폰 T5 불량 문의 12건 (기준 5건 이상)"},
        {"rule": "R3", "detail": "배송 문의 급증 (38→52건, +36.8%), 일평균 5.43→7.43건 (기준 30%·10건 이상)"},
        {"rule": "R4", "detail": "작성자가 팀장 검토를 요청"},
        "예전 형식",
    ]
    drafts = issue_service.drafts_from_reasons(reasons)
    assert [(d.rule, d.title, d.product_or_type) for d in drafts] == [
        ("R2", "무선 이어폰 T5 불량 문의 12건", "무선 이어폰 T5"),
        ("R3", "배송 문의 급증 (38→52건, +36.8%)", "배송"),
    ]


def test_old_resolved_issues_drop_out_of_section_8(client, db, world, issue):
    ops = world["ops1"]
    _patch(client, ops, issue.id, status="IN_PROGRESS", action_note="조치")
    _patch(client, ops, issue.id, status="RESOLVED", action_result="완료")
    db.execute(text("UPDATE issues SET resolved_at = now() - interval '15 days'"))
    db.commit()
    _, report_id = _generate(client, world["uploader"], [{**ROW, "상담ID": "N-1", "접수일시": "2026-11-30 10:00:00"}], "b.csv")
    assert client.get(f"/api/reports/{report_id}", headers=auth(world["uploader"])).json()["metrics_json"]["followups"] == []


# ---------------------------------------------------------------- 추이 (API-27)


def test_trends_last_four_weeks(client, db, world):
    """W45~W48 데이터로 4주 순위가 나온다."""
    up = world["uploader"]
    for week in ("W44", "W45", "W46", "W47", "W48"):
        path = DATA / "year2026" / f"{week}.csv"
        assert upload(client, up, path.name, path.read_bytes()).status_code == 201
    res = client.get("/api/trends", headers=auth(world["reviewer"]))
    assert res.status_code == 200
    weeks = res.json()["weeks"]
    assert [w["week_key"] for w in weeks] == ["2026-W45", "2026-W46", "2026-W47", "2026-W48"]
    # 수신자는 자기 그룹에 게시된 보고서가 있는 주만 본다. 아직 게시된 보고서가 없으므로 비어 있다(T-36)
    assert client.get("/api/trends", headers=auth(world["cs1"])).json()["weeks"] == []
    w48 = weeks[-1]
    assert w48["type_ranks"][0] == {"rank": 1, "name": "상품 문의", "count": 258}
    assert [r["rank"] for r in w48["type_ranks"]] == [1, 2, 3, 4, 5, 6]
    delivery_rank = {w["week_key"]: next(r for r in w["type_ranks"] if r["name"] == "배송") for w in weeks}
    assert (delivery_rank["2026-W47"]["count"], delivery_rank["2026-W48"]["count"]) == (38, 52)
    assert w48["product_ranks"][0] == {"rank": 1, "name": "무선 이어폰 T5", "count": 111} and len(w48["product_ranks"]) == 5
    assert (w48["period_start"], w48["period_end"]) == ("2026-11-23", "2026-11-29")

    assert len(client.get("/api/trends?weeks=2", headers=auth(up)).json()["weeks"]) == 2
    assert len(client.get("/api/trends?weeks=12", headers=auth(world["reviewer"])).json()["weeks"]) == 5
    assert client.get("/api/trends?weeks=0", headers=auth(up)).status_code == 400
    assert client.get("/api/trends?weeks=13", headers=auth(up)).status_code == 400


def test_trends_use_latest_upload_per_week(client, db, world):
    """같은 주를 두 번 올려도 겹쳐 세지 않는다."""
    up = world["uploader"]
    upload(client, up, "a.csv", csv_bytes([{**ROW, "상담ID": "A"}]))
    upload(client, up, "b.csv", csv_bytes([{**ROW, "상담ID": "B1"}, {**ROW, "상담ID": "B2", "문의유형": "환불"}]))
    weeks = client.get("/api/trends", headers=auth(up)).json()["weeks"]
    assert len(weeks) == 1 and sum(r["count"] for r in weeks[0]["type_ranks"]) == 2


@pytest.mark.parametrize("status", ["PENDING", "REJECTED", "DISABLED"])
def test_unapproved_accounts_cannot_see_issues_or_trends(client, db, status):
    """승인 전 계정의 토큰으로 /issues, /trends를 호출해도 403."""
    user = make_user(db, "x@example.com", "recipient" if status == "DISABLED" else None, status=status, group="ops" if status == "DISABLED" else None)
    for path in ("/api/issues", "/api/trends"):
        res = client.get(path, headers=auth(user))
        assert res.status_code == 403 and res.json()["code"] == "NOT_APPROVED"
    assert client.patch("/api/issues/1", json={"action_note": "x"}, headers=auth(user)).status_code == 403
    assert client.get("/api/trends").status_code == 401


def test_reviewer_sees_department_accounts_and_proxy_entry(client, db, world, issue):
    """팀장 화면: 그룹별로 직접 입력할 수 있는 담당자 수, 그리고 마지막 변경이 팀장(대신 입력)인지 담당 부서인지."""
    data = client.get("/api/issues", headers=auth(world["reviewer"])).json()
    assert data["department_accounts"] == {"cs": 2, "ops": 1, "exec": 1}
    # 수신자에게는 계정 수를 주지 않는다
    assert client.get("/api/issues", headers=auth(world["ops1"])).json()["department_accounts"] is None
    # 담당 부서가 입력하면 recipient, 팀장이 대신 입력하면 reviewer
    res = client.patch(f"/api/issues/{issue.id}", json={"status": "IN_PROGRESS", "action_note": "입고 검수 강화"}, headers=auth(world["ops1"]))
    assert res.json()["updated_by_role"] == "recipient"
    res = client.patch(f"/api/issues/{issue.id}", json={"action_note": "팀장이 대신 보완"}, headers=auth(world["reviewer"]))
    assert res.json()["updated_by_role"] == "reviewer"


def test_reverted_result_and_this_period_are_marked(client, db, world, issue):
    """팀장이 되돌린 이슈의 결과 칸은 '이전 결과(팀장이 되돌림)'로, 열린 이슈가 이번에도 판정되면 이번 숫자를 8절에 함께 보인다."""
    ops, lead, up = world["ops1"], world["reviewer"], world["uploader"]
    _patch(client, ops, issue.id, status="IN_PROGRESS", action_note="원인 확인")
    _patch(client, ops, issue.id, status="RESOLVED", action_result="교환 5건 완료")
    item = _patch(client, lead, issue.id, status="IN_PROGRESS", note="2건 남음").json()
    assert item["result_reverted"] is True
    assert client.get("/api/issues", headers=auth(ops)).json()["items"][0]["result_reverted"] is True

    # 같은 상품이 다음 기간에도 판정된다: 열린 이슈가 있어 새 이슈는 생기지 않고 8절에 이번 숫자가 붙는다
    _, second = _generate(client, up, _defect_rows("T5", 6, "R", "2026-11-30 10:00:00"), "b.csv")
    detail = client.get(f"/api/reports/{second}", headers=auth(up)).json()
    row = detail["metrics_json"]["followups"][0]
    assert (row["result_reverted"], row["this_period"]) == (True, "T5 불량 문의 6건")
    html = detail["report_html"]
    assert "이번 기간에도 해당: T5 불량 문의 6건" in html and "이전 결과(팀장이 되돌림):</span> 교환 5건 완료" in html
    _approve(client, world, second)
    assert db.execute(text("SELECT count(*) FROM issues")).scalar_one() == 1

    # 되돌린 뒤 담당 부서가 결과를 고치면 새 결과로 본다(표시 없음)
    assert _patch(client, ops, issue.id, action_result="남은 2건 교환 중").json()["result_reverted"] is False


def test_this_period_is_not_marked_for_resolved_or_other_subjects():
    from app.services.issues import mark_this_period
    from app.services.review_rules import IssueDraft

    rows = [
        {"rule": "R2", "product_or_type": "T5", "open": False},  # 해결된 이슈: 재발로 새 이슈가 생기므로 표시하지 않는다
        {"rule": "R2", "product_or_type": "S2", "open": True},
        {"rule": "R3", "product_or_type": "T5", "open": True},  # 규칙이 다르면 다른 이슈
    ]
    mark_this_period(rows, [IssueDraft("R2", "T5 불량 문의 6건", "T5")])
    assert all("this_period" not in r for r in rows)


# ---------------------------------------------------------------- 조치 이력 (issue_history, 0007)


def test_history_keeps_resolve_reopen_rework_resolve_in_order(client, db, world, issue):
    ops, lead = world["ops1"], world["reviewer"]
    assert _patch(client, ops, issue.id, status="IN_PROGRESS", action_note="입고 검수 강화").status_code == 200
    assert _patch(client, ops, issue.id, status="RESOLVED", action_result="불량 로트 회수").status_code == 200
    assert _patch(client, lead, issue.id, status="IN_PROGRESS", note="회수 수량 확인 필요").status_code == 200
    assert _patch(client, ops, issue.id, action_note="회수 수량 재집계(120개)").status_code == 200
    res = _patch(client, ops, issue.id, status="RESOLVED", action_result="120개 회수 완료, 판매 재개")
    history = res.json()["history"]
    assert [(h["action"], h["note"], h["actor_role"]) for h in history] == [
        ("START", "입고 검수 강화", "recipient"),
        ("RESOLVE", "불량 로트 회수", "recipient"),  # 해결
        ("REOPEN", "회수 수량 확인 필요", "reviewer"),  # 되돌림(팀장 메모)
        ("REWORK", "회수 수량 재집계(120개)", "recipient"),  # 재조치
        ("RESOLVE", "120개 회수 완료, 판매 재개", "recipient"),  # 해결
    ]
    # 기존 칸은 최신 값 그대로
    item = res.json()
    assert (item["action_note"], item["action_result"], item["note"]) == (
        "회수 수량 재집계(120개)", "120개 회수 완료, 판매 재개", "회수 수량 확인 필요",
    )
    # 목록 응답에도 같은 이력이 시간순으로 붙는다
    listed = client.get("/api/issues", headers=auth(lead)).json()["items"][0]["history"]
    assert [h["action"] for h in listed] == ["START", "RESOLVE", "REOPEN", "REWORK", "RESOLVE"]


def test_rejected_change_leaves_no_history(client, db, world, issue):
    # 조치 내용 없이 조치 중으로 바꾸면 400: 이력도 남지 않는다(같은 트랜잭션)
    assert _patch(client, world["ops1"], issue.id, status="IN_PROGRESS").status_code == 400
    assert db.execute(text("SELECT count(*) FROM issue_history")).scalar_one() == 0


def test_history_is_hidden_from_users_who_cannot_see_the_issue(client, db, world, issue):
    _patch(client, world["ops1"], issue.id, status="IN_PROGRESS", action_note="입고 검수 강화")
    assert client.get("/api/issues", headers=auth(world["uploader"])).status_code == 403
    assert client.get("/api/issues", headers=auth(world["cs1"])).json()["items"] == []  # 다른 부서
    assert _patch(client, world["cs1"], issue.id, note="x").status_code == 403  # 응답으로도 이력을 받지 못한다


def test_app_account_cannot_update_or_delete_history(client, db, world, issue, app_engine):
    import pytest
    from sqlalchemy.exc import ProgrammingError

    _patch(client, world["ops1"], issue.id, status="IN_PROGRESS", action_note="입고 검수 강화")
    for sql in ("UPDATE issue_history SET note = 'x'", "DELETE FROM issue_history", "TRUNCATE issue_history"):
        with app_engine.connect() as conn, pytest.raises(ProgrammingError, match="permission denied"):
            conn.execute(text(sql))
    assert db.execute(text("SELECT note FROM issue_history")).scalar_one() == "입고 검수 강화"


@pytest.mark.parametrize("how", ["deleted_by_lead", "withdrawn"])
def test_history_shows_deleted_actor_as_deleted_user(client, db, world, issue, how):
    """입력자가 삭제(팀장)·탈퇴(본인)되면 이력에는 '삭제된 사용자'로 보이고 역할(담당 부서)은 남는다. 이력 줄은 지우지 않는다."""
    from tests.conftest import TEST_PASSWORD

    ops = world["ops1"]
    _patch(client, ops, issue.id, status="IN_PROGRESS", action_note="입고 검수 강화")
    if how == "deleted_by_lead":
        res = client.patch(f"/api/admin/users/{ops.id}/status", json={"status": "DELETED"}, headers=auth(world["reviewer"]))
    else:
        res = client.request("DELETE", "/api/auth/me", json={"password": TEST_PASSWORD}, headers=auth(ops))
    assert res.status_code == 200
    history = client.get("/api/issues", headers=auth(world["reviewer"])).json()["items"][0]["history"]
    assert [(h["action"], h["note"], h["actor_name"], h["actor_role"]) for h in history] == [
        ("START", "입고 검수 강화", "삭제된 사용자", "recipient"),
    ]
