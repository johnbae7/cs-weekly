"""7단계: 검토·승인과 게시·전달 핵심 (docs/prd.md 12.1 검토·전달 / T4-4-1 ~ T4-5-1, T5-2-1)."""

import pytest
from sqlalchemy import text

from app.services import delivery
from tests.helpers import auth, events, make_recipient, make_user  # noqa: F401
from tests.test_uploads import ROW, csv_bytes, upload


def _make(client, world, *, review=True, rows=None):
    """보고서 1건. review=True면 R4로 1트랙(승인 대기), False면 2트랙."""
    rows = rows or [{**ROW, "고객명": "홍비밀", "전화번호": "010-7777-6666", "문의내용": "배송이 늦어요"}]
    upload_id = upload(client, world["uploader"], "a.csv", csv_bytes(rows)).json()["id"]
    res = client.post("/api/reports", json={"upload_id": upload_id, "request_review": review}, headers=auth(world["uploader"]))
    return res.json()["id"]


def _status(db, report_id=1):
    return db.execute(text("SELECT status FROM reports WHERE id = :i"), {"i": report_id}).scalar_one()


def _deliveries(db):
    return [tuple(r) for r in db.execute(text("SELECT email, status, error FROM deliveries ORDER BY id")).all()]


def _approve(client, user, report_id=1, confirmed=True):
    return client.post(f"/api/reports/{report_id}/approve", json={"reasons_confirmed": confirmed}, headers=auth(user))


# ---------------------------------------------------------------- 검토·승인 요청 메일 (T4-4-1)


def test_review_request_mail_goes_to_active_reviewers_only(client, db, world, outbox):
    _make(client, world)
    assert _status(db) == "PENDING_APPROVAL"
    assert [m["to"] for m in outbox] == ["lead@example.com"]  # 비활성 검토자와 수신자에게는 가지 않는다
    mail = outbox[0]
    assert mail["subject"] == "[존배몰 CS 주간리포트] 2026-W48 (11/23~11/23) · 검토 요청"
    assert "https://cs.example.com/reports/1" in mail["html"] and "작성자가 팀장 검토를 요청" in mail["html"]
    assert "총 문의 <strong>1건</strong>" in mail["html"] and "위험도 <strong>" in mail["html"]
    for secret in ("홍비밀", "010-7777-6666", "배송이 늦어요", "<table class", "<script"):
        assert secret not in mail["html"]  # 원문·개인정보·본문 표는 넣지 않는다
    assert _deliveries(db) == []


# ---------------------------------------------------------------- 문장 수정 (API-07)


def test_edit_text_sections_only(client, db, world):
    _make(client, world)
    before = db.execute(text("SELECT metrics_json, sections_json FROM reports")).one()
    body = {
        "sections": {
            "summary": "첫 줄입니다.\n둘째 줄입니다.",
            "complaints": [{"title": c["title"] + " (수정)", "detail": "고친 설명"} for c in before.sections_json["complaints"]],
            "next_actions": ["확인 하나", " ", "확인 둘"],
            "comparison_text": "비교 문장",
            "metrics_json": {"kpi": {"total": 0}},  # 숫자 절은 받지 않는다(무시)
        },
        "metrics_json": {"kpi": {"total": 0}},
        "status": "APPROVED",
    }
    res = client.patch("/api/reports/1", json=body, headers=auth(world["reviewer"]))
    assert res.status_code == 200
    after = db.execute(text("SELECT metrics_json, sections_json, status FROM reports")).one()
    assert after.metrics_json == before.metrics_json and after.status == "PENDING_APPROVAL"  # 숫자 절·상태 불변
    assert res.json() == after.sections_json
    assert after.sections_json["summary"] == "첫 줄입니다.\n둘째 줄입니다."
    assert after.sections_json["next_actions"] == ["확인 하나", "확인 둘"]
    assert after.sections_json["comparison_text"] == "비교 문장"
    assert [c["evidence_ids"] for c in after.sections_json["complaints"]] == [c["evidence_ids"] for c in before.sections_json["complaints"]]
    assert "고친 설명" in client.get("/api/reports/1", headers=auth(world["reviewer"])).json()["report_html"]

    partial = client.patch("/api/reports/1", json={"sections": {"summary": "한 줄만"}}, headers=auth(world["reviewer"]))
    assert partial.json()["summary"] == "한 줄만" and partial.json()["comparison_text"] == "비교 문장"


def test_edit_runs_output_guardrail_again(client, db, world):
    _make(client, world)
    wrong = client.patch("/api/reports/1", json={"sections": {"summary": "상담 999건이 접수되었습니다."}}, headers=auth(world["reviewer"]))
    assert wrong.status_code == 400 and wrong.json()["code"] == "NUMBER_MISMATCH" and "999건" in wrong.json()["message"]
    ok = client.patch("/api/reports/1", json={"sections": {"summary": "상담 1건, 담당 010-5555-4444"}}, headers=auth(world["reviewer"]))
    assert ok.status_code == 200 and ok.json()["summary"] == "상담 1건, 담당 [전화번호]"
    reasons = db.execute(text("SELECT review_reasons FROM reports")).scalar_one()
    assert [r["rule"] for r in reasons] == ["R1", "R4"]
    assert events(db, "guardrail_mask")[-1]["reason"] == "edit:phone"
    bad_count = client.patch("/api/reports/1", json={"sections": {"complaints": []}}, headers=auth(world["reviewer"]))
    assert bad_count.status_code == 400
    week = client.patch("/api/reports/1", json={"sections": {"summary": "47주차에 상담 1건이 접수되었습니다."}}, headers=auth(world["reviewer"]))
    assert week.status_code == 400 and week.json()["code"] == "VALIDATION_ERROR" and "47주차" in week.json()["message"]
    assert "47주차" not in db.execute(text("SELECT sections_json->>'summary' FROM reports")).scalar_one()


@pytest.mark.parametrize("who", ["uploader", "cs1"])
def test_only_reviewer_can_edit_approve_reject(client, db, world, who):
    _make(client, world)
    user = world[who]
    assert client.patch("/api/reports/1", json={"sections": {"summary": "x"}}, headers=auth(user)).status_code == 403
    assert _approve(client, user).status_code == 403
    assert client.post("/api/reports/1/reject", json={"reason": "x"}, headers=auth(user)).status_code == 403
    assert client.post("/api/reports/999/approve", json={"reasons_confirmed": True}, headers=auth(user)).status_code == 403
    assert _status(db) == "PENDING_APPROVAL"
    assert len([e for e in events(db) if e["result"] == "blocked" and e["reason"] == "role"]) == 4


# ---------------------------------------------------------------- 승인 (API-08)


def test_approve_requires_confirmation(client, db, world):
    _make(client, world)
    res = _approve(client, world["reviewer"], confirmed=False)
    assert res.status_code == 400 and res.json()["code"] == "REASONS_NOT_CONFIRMED"
    assert client.post("/api/reports/1/approve", json={}, headers=auth(world["reviewer"])).status_code == 400
    assert _status(db) == "PENDING_APPROVAL"
    assert _approve(client, world["reviewer"], report_id=999).status_code == 404


def test_approve_publishes_to_three_groups(client, db, world, outbox):
    """검토 필요 주: 승인하면 게시되고 cs·ops·exec 모두 링크 메일을 받는다(N-2)."""
    _make(client, world)
    outbox.clear()
    res = _approve(client, world["reviewer"])
    assert res.status_code == 200 and res.json()["status"] == "APPROVED"
    report = db.execute(text("SELECT status, approved_by, published_at FROM reports")).one()
    assert report.status == "DELIVERED" and report.approved_by == world["reviewer"].id and report.published_at is not None
    assert sorted(m["to"] for m in outbox) == ["cs1@example.com", "cs2@example.com", "exec1@example.com", "ops1@example.com"]
    assert _deliveries(db) == [(email, "SENT", None) for email in ("cs1@example.com", "cs2@example.com", "exec1@example.com", "ops1@example.com")]
    mail = outbox[0]
    assert mail["subject"].endswith("· 게시") and "https://cs.example.com/view/1" in mail["html"]  # 수신자는 열람 전용 화면
    assert "/reports/1" not in mail["html"]
    assert "승인 김팀장" in mail["html"] and "홍비밀" not in mail["html"] and "010-7777-6666" not in mail["html"]
    assert events(db, "report_approve")[0]["user_id"] == world["reviewer"].id


def test_approved_report_cannot_be_changed(client, db, world):
    """A4-3: 승인된 보고서 수정은 409. 두 번 승인도 409."""
    _make(client, world)
    assert _approve(client, world["reviewer"]).status_code == 200
    again = _approve(client, world["reviewer"])
    assert again.status_code == 409 and again.json()["code"] == "STATE_CONFLICT"
    edit = client.patch("/api/reports/1", json={"sections": {"summary": "바꿈"}}, headers=auth(world["reviewer"]))
    assert edit.status_code == 409
    assert client.post("/api/reports/1/reject", json={"reason": "늦은 반려"}, headers=auth(world["reviewer"])).status_code == 409
    assert db.execute(text("SELECT count(*) FROM deliveries")).scalar_one() == 4  # 메일도 한 번만
    assert "바꿈" not in db.execute(text("SELECT sections_json->>'summary' FROM reports")).scalar_one()


def test_concurrent_approval_only_one_wins(client, db, world):
    """다른 서버가 먼저 승인했다면 조건부 UPDATE가 0행이라 409가 된다."""
    from app.core.errors import AppError
    from app.models import Report
    from app.services import review

    _make(client, world)
    stale = db.get(Report, 1)  # PENDING_APPROVAL로 읽어 둔 상태
    db.execute(text("UPDATE reports SET status = 'APPROVED' WHERE id = 1"))
    db.commit()
    with pytest.raises(AppError) as exc:
        review.approve(db, world["reviewer"], stale)
    assert exc.value.status_code == 409


# ---------------------------------------------------------------- 반려 (API-09)


def test_reject_needs_reason_and_shows_in_uploader_list(client, db, world, outbox):
    _make(client, world)
    outbox.clear()
    for body in ({}, {"reason": ""}, {"reason": "   "}):
        res = client.post("/api/reports/1/reject", json=body, headers=auth(world["reviewer"]))
        assert res.status_code == 400 and res.json()["code"] == "REASON_REQUIRED"
    res = client.post("/api/reports/1/reject", json={"reason": " 요약이 실제와 다릅니다 "}, headers=auth(world["reviewer"]))
    assert res.json() == {"id": 1, "status": "REJECTED", "rejected_reason": "요약이 실제와 다릅니다"}
    item = client.get("/api/reports", headers=auth(world["uploader"])).json()["items"][0]
    assert (item["status"], item["rejected_reason"]) == ("REJECTED", "요약이 실제와 다릅니다")  # E-4
    assert outbox == [] and _deliveries(db) == []  # 반려는 게시·메일이 없다
    assert _approve(client, world["reviewer"]).status_code == 409
    assert client.get("/api/reports/1", headers=auth(world["cs1"])).status_code == 403


# ---------------------------------------------------------------- 2트랙 자동 게시 (T4-5-1)


def test_auto_track_publishes_without_approval(client, db, world, outbox):
    """일반 주: 승인 없이 게시. cs·ops만 받고 경영진은 받지 않는다. 팀장은 알림을 받는다(N-1)."""
    _make(client, world, review=False)
    report = db.execute(text("SELECT status, track, approved_by, published_at FROM reports")).one()
    assert (report.status, report.track, report.approved_by) == ("DELIVERED", "AUTO", None) and report.published_at
    link_mails = [m for m in outbox if m["subject"].endswith("· 게시")]
    notices = [m for m in outbox if m["subject"].endswith("· 자동 게시 알림")]
    assert sorted(m["to"] for m in link_mails) == ["cs1@example.com", "cs2@example.com", "ops1@example.com"]
    assert [m["to"] for m in notices] == ["lead@example.com"]
    assert "exec1@example.com" not in [m["to"] for m in outbox]
    assert "승인 없이 게시" in notices[0]["html"]
    assert [d[0] for d in _deliveries(db)] == ["cs1@example.com", "cs2@example.com", "ops1@example.com"]
    # 2트랙 보고서는 승인·반려·수정 대상이 아니다
    assert _approve(client, world["reviewer"]).status_code == 409
    assert client.patch("/api/reports/1", json={"sections": {"summary": "x"}}, headers=auth(world["reviewer"])).status_code == 409


def test_recipient_visibility_follows_publication_and_group(client, db, world):
    auto = _make(client, world, review=False)
    review_id = _make(client, world, rows=[{**ROW, "상담ID": "N-2", "접수일시": "2026-11-16 10:00:00"}])
    assert [r["id"] for r in client.get("/api/reports", headers=auth(world["cs1"])).json()["items"]] == [auto]
    assert client.get("/api/reports", headers=auth(world["exec1"])).json()["items"] == []  # 2트랙은 경영진 제외
    assert client.get(f"/api/reports/{auto}", headers=auth(world["exec1"])).status_code == 403
    assert client.get(f"/api/reports/{review_id}", headers=auth(world["cs1"])).status_code == 403  # 게시 전
    _approve(client, world["reviewer"], report_id=review_id)
    assert client.get(f"/api/reports/{review_id}", headers=auth(world["exec1"])).status_code == 200
    assert len(client.get("/api/reports", headers=auth(world["cs1"])).json()["items"]) == 2


# ---------------------------------------------------------------- 전달 가드레일


def test_inactive_recipients_and_blocked_accounts_are_skipped(client, db, world, outbox):
    """통제 2: 허용 목록에서 꺼진 주소, 계정이 비활성·중지인 주소에는 보내지 않는다."""
    db.execute(text("UPDATE recipients SET active = false WHERE email = 'cs2@example.com'"))
    db.execute(text("UPDATE users SET status = 'DISABLED' WHERE email = 'ops1@example.com'"))
    db.execute(text("UPDATE users SET status = 'SUSPENDED' WHERE email = 'exec1@example.com'"))
    db.commit()
    make_recipient(db, "no-account@example.com", "ops")  # 계정이 없는 허용 주소는 받는다
    _make(client, world)
    outbox.clear()
    _approve(client, world["reviewer"])
    assert sorted(m["to"] for m in outbox) == ["cs1@example.com", "no-account@example.com"]
    assert _status(db) == "DELIVERED"


def test_mail_failure_keeps_publication_and_records_failure(client, db, world, outbox):
    """E-5: 일부 실패하면 게시는 유지하고 DELIVERY_FAILED, 이력에 FAILED."""
    outbox.fail_for = {"ops1@example.com"}
    _make(client, world)
    _approve(client, world["reviewer"])
    report = db.execute(text("SELECT status, published_at FROM reports")).one()
    assert report.status == "DELIVERY_FAILED" and report.published_at is not None
    rows = {d[0]: d[1:] for d in _deliveries(db)}
    assert rows["ops1@example.com"] == ("FAILED", "메일 서버 오류: 시험용 실패") and rows["cs1@example.com"] == ("SENT", None)
    assert client.get("/api/reports/1", headers=auth(world["cs1"])).status_code == 200  # 게시는 유지


def test_publish_refuses_unapproved_report(client, db, world, outbox):
    """A4-1: 승인 전 보고서는 게시·발송되지 않는다(게시 함수 자체가 상태를 다시 확인한다)."""
    from sqlalchemy.orm import Session

    _make(client, world)
    outbox.clear()
    with Session(db.get_bind()) as session:
        assert delivery.publish(session, 1) is None
    assert outbox == [] and _deliveries(db) == []
    report = db.execute(text("SELECT status, published_at FROM reports")).one()
    assert report.status == "PENDING_APPROVAL" and report.published_at is None
    assert events(db, "delivery")[-1]["reason"] == "state PENDING_APPROVAL"


def test_mail_headers_cannot_be_injected(outbox):
    from app.services import mailer

    mailer.send("a@example.com", "제목\r\nBcc: evil@example.com", "<p>본문</p>")
    assert outbox[0]["subject"] == "제목 Bcc: evil@example.com" and "\n" not in outbox[0]["subject"]
    for bad in ("a@example.com\nBcc: x@example.com", "a@example.com, b@example.com", "not-an-address", ""):
        with pytest.raises(mailer.MailError):
            mailer.send(bad, "제목", "<p>본문</p>")
    assert len(outbox) == 1


def test_mail_escapes_ai_text(client, db, world, outbox):
    _make(client, world)
    db.execute(text("""UPDATE reports SET sections_json = jsonb_set(sections_json, '{summary}', '"<script>alert(1)</script>"')"""))
    db.commit()
    outbox.clear()
    _approve(client, world["reviewer"])
    assert "<script>alert" not in outbox[0]["html"] and "&lt;script&gt;" in outbox[0]["html"]


# ---------------------------------------------------------------- 이슈 중복 방지


def test_issues_are_made_on_publication_once_per_week(client, db, world):
    """이슈는 보고서가 게시될 때 생기고(검토 대기·반려에서는 없음), 같은 주는 다시 만들어 게시해도 하나뿐이다.

    같은 주의 이슈가 해결된 뒤 그 주를 다시 생성·게시해도 새 이슈나 '재발'이 생기지 않는다(2026-12-02).
    """
    rows = [{**ROW, "상담ID": f"D-{i}", "상품명": "T5", "문의유형": "상품 문의", "문의내용": "T5 불량입니다"} for i in range(5)]
    upload_id = upload(client, world["uploader"], "a.csv", csv_bytes(rows)).json()["id"]
    for _ in range(3):
        client.post("/api/reports", json={"upload_id": upload_id}, headers=auth(world["uploader"]))
    assert db.execute(text("SELECT count(*) FROM reports WHERE status = 'PENDING_APPROVAL'")).scalar_one() == 3
    assert db.execute(text("SELECT count(*) FROM issues")).scalar_one() == 0  # 검토 대기 보고서에서는 이슈가 없다

    rejected = client.post("/api/reports/3/reject", json={"reason": "시험 보고서"}, headers=auth(world["reviewer"]))
    assert rejected.status_code == 200
    assert db.execute(text("SELECT count(*) FROM issues")).scalar_one() == 0  # 반려해도 생기지 않는다

    assert _approve(client, world["reviewer"], 1).status_code == 200
    issues = db.execute(text("SELECT report_id, rule, product_or_type, recurrence_of FROM issues")).all()
    assert [tuple(r) for r in issues] == [(1, "R2", "T5", None)]

    db.execute(text("UPDATE issues SET status = 'RESOLVED', action_note = '조치', action_result = '교환', resolved_at = now()"))
    db.commit()
    assert _approve(client, world["reviewer"], 2).status_code == 200  # 같은 주를 다시 만든 보고서를 게시
    assert db.execute(text("SELECT count(*) FROM issues")).scalar_one() == 1  # 같은 주는 해결 뒤에도 새 이슈·재발이 없다