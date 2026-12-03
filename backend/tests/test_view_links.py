"""열람 전용 화면(/view/{id})으로 가는 메일 링크와 읽음 기록 (2026-12-02 팀장 지시).

- 수신자에게 가는 링크 메일·재알림은 /view/{id}. 팀장 검토 요청·작성자 알림은 상세 화면(/reports/{id}) 그대로
- 보고서를 여는 것(API-06)만으로는 읽음이 생기지 않는다. 읽음은 수신자가 API-22를 부를 때만(작성자·팀장은 403)
- 수신자에게 게시 전·다른 그룹 보고서는 403과 보안 기록
"""

from sqlalchemy import text

from tests.helpers import auth, events
from tests.test_review import _approve, _make


def _reads(db):
    return db.execute(text("SELECT count(*) FROM report_reads")).scalar_one()


def test_recipient_mails_link_to_view_screen_reviewer_mail_to_detail(client, db, world, outbox):
    report_id = _make(client, world)  # 팀장 검토 요청 → 팀장에게 검토 메일
    review_mail = next(m for m in outbox if m["to"] == "lead@example.com")
    assert f"https://cs.example.com/reports/{report_id}" in review_mail["html"]  # 검토는 상세 화면에서
    outbox.clear()
    _approve(client, world["reviewer"], report_id)
    for mail in outbox:
        if mail["to"] == "lead@example.com":
            continue
        assert f"https://cs.example.com/view/{report_id}" in mail["html"]
        assert f"/reports/{report_id}" not in mail["html"]
    # 재알림도 열람 화면으로
    outbox.clear()
    assert client.post(f"/api/reports/{report_id}/remind", headers=auth(world["reviewer"])).status_code == 202
    assert outbox and all(f"/view/{report_id}" in m["html"] for m in outbox)


def test_opening_report_does_not_record_reads_except_recipient_call(client, db, world):
    report_id = _make(client, world)
    _approve(client, world["reviewer"], report_id)
    for user in (world["uploader"], world["reviewer"], world["cs1"]):
        assert client.get(f"/api/reports/{report_id}", headers=auth(user)).status_code == 200
    assert _reads(db) == 0  # 여는 것만으로는 기록되지 않는다
    for user in (world["uploader"], world["reviewer"]):
        assert client.post(f"/api/reports/{report_id}/reads", headers=auth(user)).status_code == 403
    assert client.post(f"/api/reports/{report_id}/reads", headers=auth(world["cs1"])).status_code == 201
    assert client.post(f"/api/reports/{report_id}/reads", headers=auth(world["cs1"])).status_code in (200, 201)
    assert _reads(db) == 1  # 수신자 본인 1건(다시 열어도 1건)


def test_recipient_cannot_open_unpublished_or_other_group_report(client, db, world):
    pending = _make(client, world)  # 게시 전
    auto = _make(client, world, review=False)  # 2트랙 자동 게시: CS팀·상품·물류만(경영진 아님)
    assert client.get(f"/api/reports/{pending}", headers=auth(world["cs1"])).status_code == 403
    assert client.get(f"/api/reports/{auto}", headers=auth(world["exec1"])).status_code == 403
    blocked = [e for e in events(db) if e["action"] == "report_read" and e["result"] == "blocked"]
    assert len(blocked) >= 2
