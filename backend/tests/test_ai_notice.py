"""AI 작성 표시·팀장 수정 표시·게시 방식 꼬리말 (2026-12-02 팀장 지시).

화면 보고서(API-06 report_html)와 메일 요약 틀에 같은 문장이 들어간다. 화면·메일 문구에 '절'을 쓰지 않는다.
"""

from app.services.report_builder import AI_NOTICE, EDITED_NOTICE, publish_note
from tests.helpers import auth
from tests.test_review import _approve, _make


def _html(client, world, report_id):
    return client.get(f"/api/reports/{report_id}", headers=auth(world["reviewer"])).json()["report_html"]


def test_notice_wording_has_no_section_word():
    notes = [AI_NOTICE, EDITED_NOTICE] + [
        publish_note(s, t) for s in ("PENDING_APPROVAL", "REJECTED", "APPROVED", "DELIVERED") for t in ("REVIEW", "AUTO")
    ]
    assert all("절" not in n for n in notes if n)


def test_report_shows_ai_notice_edit_mark_and_publish_way(client, db, world):
    report_id = _make(client, world)  # 팀장 검토 대기
    html = _html(client, world, report_id)
    assert AI_NOTICE in html and EDITED_NOTICE not in html and "팀장 검토 대기: 아직 게시되지 않았습니다" in html
    client.patch(f"/api/reports/{report_id}", json={"sections": {"summary": "팀장이 고친 요약"}}, headers=auth(world["reviewer"]))
    assert EDITED_NOTICE in _html(client, world, report_id)
    assert _approve(client, world["reviewer"], report_id).status_code == 200
    html = _html(client, world, report_id)
    assert "게시 방식: 팀장 승인 후 게시" in html and EDITED_NOTICE in html


def test_auto_published_and_rejected_footers(client, db, world):
    auto = _make(client, world, review=False)
    assert "게시 방식: 자동 게시" in _html(client, world, auto)
    pending = _make(client, world)
    client.post(f"/api/reports/{pending}/reject", json={"reason": "다시"}, headers=auth(world["reviewer"]))
    html = _html(client, world, pending)
    assert "팀장이 반려해 게시되지 않았습니다" in html and "팀장 검토 대기" not in html


def test_mails_carry_same_notice_and_publish_way(client, db, world, outbox):
    report_id = _make(client, world)
    review_mail = next(m for m in outbox if m["to"] == "lead@example.com")
    assert AI_NOTICE in review_mail["html"] and "팀장 검토 대기" in review_mail["html"]
    assert "게시 방식" not in review_mail["html"]  # 검토 요청 메일에는 게시 방식 대신 '팀장 검토 대기'
    client.patch(f"/api/reports/{report_id}", json={"sections": {"summary": "팀장이 고친 요약"}}, headers=auth(world["reviewer"]))
    outbox.clear()
    _approve(client, world["reviewer"], report_id)
    recipient_mail = next(m for m in outbox if m["to"] == "cs1@example.com")
    html = recipient_mail["html"]
    assert AI_NOTICE in html and EDITED_NOTICE in html and "게시 방식: 팀장 승인 후 게시" in html
    assert "절" not in html.replace("거절", "")
