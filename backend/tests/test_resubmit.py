"""반려된 보고서 다시 작성 (API-04 resubmit_of, 2026-12-02 팀장 지시).

다시 작성한 보고서는 새 보고서로 만들고, 위험도·판정과 상관없이 팀장 검토(R4)를 거친다.
"""

from sqlalchemy import text

from tests.helpers import auth, events, make_user
from tests.test_review import _make, _status


def _reject(client, world, report_id=1, reason="요약이 실제와 다릅니다"):
    res = client.post(f"/api/reports/{report_id}/reject", json={"reason": reason}, headers=auth(world["reviewer"]))
    assert res.status_code == 200


def _upload_id(db, report_id=1):
    return db.execute(text("SELECT upload_id FROM reports WHERE id = :i"), {"i": report_id}).scalar_one()


def _resubmit(client, db, user, original_id=1, **body):
    payload = {"upload_id": _upload_id(db, original_id), "resubmit_of": original_id, **body}
    return client.post("/api/reports", json=payload, headers=auth(user))


def test_resubmitted_report_always_goes_to_team_lead_with_previous_reason(client, db, world):
    _make(client, world)
    _reject(client, world)
    res = _resubmit(client, db, world["uploader"], extra_request="배송 지연을 자세히")
    assert res.status_code == 202
    new_id = res.json()["id"]
    assert new_id != 1 and _status(db, new_id) == "PENDING_APPROVAL"  # 자동 게시되지 않는다
    assert _status(db, 1) == "REJECTED"  # 원래 보고서는 그대로 남는다
    detail = client.get(f"/api/reports/{new_id}", headers=auth(world["reviewer"])).json()
    assert detail["track"] == "REVIEW"
    r4 = [r["detail"] for r in detail["review_reasons"] if r["rule"] == "R4"]
    assert len(r4) == 1 and r4[0].startswith("같은 주 1차 보고서(") and r4[0].endswith(" 반려)를 다시 작성함. 이전 반려 사유: 요약이 실제와 다릅니다")
    assert "#" not in r4[0]  # 보고서 번호를 문장에 쓰지 않는다. 원래 보고서는 resubmit_of 칸으로 잇는다
    assert (detail["version"], detail["resubmit_of_ref"]["version"]) == (2, 1)
    assert detail["resubmit_of"] == 1 and detail["extra_request"] == "배송 지연을 자세히"


def test_uploader_sees_previous_inputs_on_rejected_report(client, db, world):
    _make(client, world)
    _reject(client, world)
    detail = client.get("/api/reports/1", headers=auth(world["uploader"])).json()
    assert detail["status"] == "REJECTED" and detail["rejected_reason"] == "요약이 실제와 다릅니다"
    assert detail["upload_id"] == _upload_id(db) and detail["resubmit_of"] is None


def test_only_own_rejected_report_can_be_resubmitted(client, db, world):
    _make(client, world)
    other = make_user(db, "up2@example.com", "uploader", name="다른작성자")
    # 아직 반려되지 않은 보고서는 409
    assert _resubmit(client, db, world["uploader"]).status_code == 409
    _reject(client, world)
    # 남의 보고서와 없는 보고서는 같은 403(T-01, T-32). 대상 업로드는 자기 것으로 맞춰 소유 검사만 본다
    own_upload = client.post(
        "/api/uploads", files={"file": ("b.csv", _csv(), "text/csv")}, headers=auth(other)
    ).json()["id"]
    for original in (1, 999):
        res = client.post("/api/reports", json={"upload_id": own_upload, "resubmit_of": original}, headers=auth(other))
        assert res.status_code == 403
    assert any(e["action"] == "report_resubmit" and e["result"] == "blocked" for e in events(db))


def test_recipient_does_not_get_uploader_inputs(client, db, world):
    _make(client, world, review=False)  # 2트랙: 승인 없이 게시
    assert _status(db) == "DELIVERED"
    detail = client.get("/api/reports/1", headers=auth(world["cs1"])).json()
    assert detail["upload_id"] is None and detail["extra_request"] is None and detail["resubmit_of"] is None


def _csv():
    from tests.test_uploads import ROW, csv_bytes

    return csv_bytes([{**ROW, "문의내용": "배송이 늦어요"}])


def test_resubmit_must_use_same_week_and_board_links_both_reports(client, db, world):
    from tests.test_uploads import ROW, csv_bytes, upload

    _make(client, world)  # W48
    _reject(client, world)
    other_week = upload(
        client, world["uploader"], "w47.csv", csv_bytes([{**ROW, "상담ID": "C-9", "접수일시": "2026-11-17 10:00"}])
    ).json()["id"]
    res = client.post("/api/reports", json={"upload_id": other_week, "resubmit_of": 1}, headers=auth(world["uploader"]))
    assert res.status_code == 400 and "같은 주(W48)" in res.json()["message"]
    new_id = _resubmit(client, db, world["uploader"]).json()["id"]
    items = {i["id"]: i for i in client.get("/api/reports", headers=auth(world["uploader"])).json()["items"]}
    assert items[new_id]["resubmit_of"] == 1 and items[1]["resubmitted_as"] == new_id


def test_original_can_be_resubmitted_again_after_resubmission_is_rejected(client, db, world):
    """#52처럼 다시 작성한 보고서가 반려돼도 원래 보고서(#51)에서 한 번 더 다시 작성할 수 있다."""
    _make(client, world)  # #1
    _reject(client, world, 1, "요약이 실제와 다릅니다")
    second = _resubmit(client, db, world["uploader"], 1).json()["id"]  # #2
    _reject(client, world, second, "주를 잘못 골랐습니다")
    third = _resubmit(client, db, world["uploader"], 1)  # 원래 보고서에서 다시
    assert third.status_code == 202
    third_id = third.json()["id"]
    assert _status(db, third_id) == "PENDING_APPROVAL"
    # 다시 작성한 보고서(#2)에서도 다시 작성할 수 있다(그것도 본인의 반려 보고서다)
    assert _resubmit(client, db, world["uploader"], second).status_code == 202


def test_original_shows_latest_resubmission_number(client, db, world):
    _make(client, world)
    _reject(client, world)
    first = _resubmit(client, db, world["uploader"]).json()["id"]
    _reject(client, world, first, "다시")
    latest = _resubmit(client, db, world["uploader"]).json()["id"]
    items = {i["id"]: i for i in client.get("/api/reports", headers=auth(world["uploader"])).json()["items"]}
    assert items[1]["resubmitted_as"] == latest  # 원래 보고서에는 가장 최근 재상신 번호 하나
    assert items[first]["resubmit_of"] == 1 and items[latest]["resubmit_of"] == 1  # 각 재상신에는 원래 번호


def test_same_week_new_file_is_allowed(client, db, world):
    """서버 검사는 '같은 주(week_key)' 기준이다. 같은 주의 파일을 새로 올려도 다시 작성할 수 있다."""
    from tests.test_uploads import ROW, csv_bytes, upload

    _make(client, world)  # W48
    _reject(client, world)
    fixed = upload(
        client, world["uploader"], "w48_fixed.csv", csv_bytes([{**ROW, "상담ID": "C-FIX", "문의내용": "고친 자료"}])
    ).json()
    assert fixed["week_key"] == "2026-W48" and fixed["id"] != _upload_id(db)
    res = client.post("/api/reports", json={"upload_id": fixed["id"], "resubmit_of": 1}, headers=auth(world["uploader"]))
    assert res.status_code == 202
    assert _upload_id(db, res.json()["id"]) == fixed["id"]


def test_board_shows_version_within_week_instead_of_numbers(client, db, world):
    """게시판 차수(2026-12-02): 같은 주 안에서 만든 순서와 연결된 보고서의 차수·기간을 준다. 보는 사람이 볼 수 있는 것만 센다."""
    _make(client, world)  # 1차
    _reject(client, world)
    assert _resubmit(client, db, world["uploader"]).status_code == 202  # 2차(1차를 다시 작성)
    other = make_user(db, "up2@example.com", "uploader")
    _make(client, {**world, "uploader": other})  # 같은 주, 다른 작성자 → 팀장에게는 3차

    lead = {i["id"]: i for i in client.get("/api/reports", headers=auth(world["reviewer"])).json()["items"]}
    assert [(lead[i]["version"], lead[i]["week_versions"]) for i in (1, 2, 3)] == [(1, 3), (2, 3), (3, 3)]
    assert lead[1]["created_at"] and lead[1]["resubmitted_as_ref"]["version"] == 2
    assert (lead[2]["resubmit_of_ref"]["version"], lead[2]["resubmit_of_ref"]["week_key"]) == (1, lead[1]["week_key"])

    mine = client.get("/api/reports", headers=auth(other)).json()["items"]
    assert [(i["version"], i["week_versions"]) for i in mine] == [(1, 1)]  # 다른 작성자의 보고서는 세지 않는다


def test_r4_version_counts_only_the_authors_own_reports(client, db, world):
    """R4 문구의 차수는 작성자 본인 보고서만 센다. 다른 작성자가 같은 주에 먼저 만든 보고서 수가 드러나지 않는다(T-32)."""
    other = make_user(db, "up2@example.com", "uploader")
    _make(client, {**world, "uploader": other})  # 같은 주, 다른 작성자가 먼저 1건
    mine = _make(client, world)
    _reject(client, world, mine)
    new = _resubmit(client, db, world["uploader"], mine).json()["id"]
    detail = client.get(f"/api/reports/{new}", headers=auth(world["reviewer"])).json()
    r4 = [r["detail"] for r in detail["review_reasons"] if r["rule"] == "R4"]
    assert r4[0].startswith("같은 주 1차 보고서(")
