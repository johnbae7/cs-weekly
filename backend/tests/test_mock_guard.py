"""T7-4-10: 시험용 문장(mock) 보고서 보호. 재전달(API-10)·재알림(API-24)은 409, 메일에는 시험용 표시.

일반 보고서(world 픽스처: 업체 이름 claude, 외부 호출 없음)는 기존대로 보낸다.
"""

from sqlalchemy import text

from app.core.config import get_settings
from app.services import delivery
from tests.helpers import auth, events
from tests.test_review import _approve, _deliveries, _make, _status


def _provider(db, report_id=1):
    return db.execute(text("SELECT llm_provider FROM reports WHERE id = :i"), {"i": report_id}).scalar_one()


def _mock_report(client, db, world, outbox, monkeypatch, *, fail_for=()):
    """mock 업체로 만든 1트랙 보고서를 승인해 게시한다. fail_for 주소는 게시 메일이 실패한다."""
    monkeypatch.setattr(get_settings(), "llm_provider_order", "mock")
    outbox.fail_for = set(fail_for)
    _make(client, world)
    _approve(client, world["reviewer"])
    assert _provider(db) == "mock"
    return 1


def test_mock_report_redelivery_is_409_and_sends_nothing(client, db, world, outbox, monkeypatch):
    _mock_report(client, db, world, outbox, monkeypatch, fail_for={"ops1@example.com"})
    assert _status(db) == "DELIVERY_FAILED"  # 일반 보고서였다면 재전달할 수 있는 상태
    outbox.clear()
    outbox.fail_for = set()
    before = _deliveries(db)

    res = client.post("/api/reports/1/deliveries", headers=auth(world["reviewer"]))
    assert res.status_code == 409
    assert res.json()["code"] == "MOCK_REPORT" and res.json()["message"] == delivery.MOCK_RESEND_BLOCKED
    assert outbox == [] and _deliveries(db) == before and _status(db) == "DELIVERY_FAILED"
    assert events(db, "delivery")[-1]["reason"] == "state"
    # 권한 검사 순서는 그대로: 역할(403)이 먼저
    assert client.post("/api/reports/1/deliveries", headers=auth(world["uploader"])).status_code == 403


def test_mock_report_reminder_is_409_and_sends_nothing(client, db, world, outbox, monkeypatch):
    _mock_report(client, db, world, outbox, monkeypatch)
    assert _status(db) == "DELIVERED"
    outbox.clear()
    res = client.post("/api/reports/1/remind", headers=auth(world["reviewer"]))
    assert res.status_code == 409
    assert res.json()["code"] == "MOCK_REPORT" and res.json()["message"] == delivery.MOCK_RESEND_BLOCKED
    assert outbox == []
    assert events(db, "remind")[-1]["reason"] == "state"
    assert client.post("/api/reports/1/remind", headers=auth(world["uploader"])).status_code == 403


def test_mock_report_mail_carries_test_text_notice(client, db, world, outbox, monkeypatch):
    """게시·검토 요청 메일 모두 시험용 표시가 들어간다. 화면(API-06)의 mock_text와 같은 기준."""
    monkeypatch.setattr(get_settings(), "llm_provider_order", "mock")
    _make(client, world)
    review_mails = list(outbox)
    assert review_mails and all(delivery.MOCK_NOTICE in m["html"] for m in review_mails)
    outbox.clear()
    _approve(client, world["reviewer"])
    assert outbox and all("시험용" in m["html"] and delivery.MOCK_NOTICE in m["html"] for m in outbox)
    assert client.get("/api/reports/1", headers=auth(world["reviewer"])).json()["mock_text"] is True


def test_normal_report_mail_has_no_notice_and_resend_still_works(client, db, world, outbox):
    outbox.fail_for = {"ops1@example.com"}
    _make(client, world)
    _approve(client, world["reviewer"])
    assert _provider(db) == "claude" and _status(db) == "DELIVERY_FAILED"
    assert outbox and all(delivery.MOCK_NOTICE not in m["html"] for m in outbox)
    assert client.get("/api/reports/1", headers=auth(world["reviewer"])).json()["mock_text"] is False
    outbox.clear()
    outbox.fail_for = set()

    res = client.post("/api/reports/1/deliveries", headers=auth(world["reviewer"]))
    assert res.status_code == 202 and res.json() == {"queued": 1}
    assert [m["to"] for m in outbox] == ["ops1@example.com"] and _status(db) == "DELIVERED"
    outbox.clear()
    res = client.post("/api/reports/1/remind", headers=auth(world["reviewer"]))
    assert res.status_code == 202 and res.json()["queued"] > 0 and outbox


def test_mock_report_is_not_resent_by_service_redeliver_paths(client, db, world, outbox, monkeypatch):
    """API 밖의 재전달 경로(서비스 함수, 복구 재전달·게시 다시 실행)도 mock 보고서는 보내지 않는다(T7-4-12 병합)."""
    _mock_report(client, db, world, outbox, monkeypatch, fail_for={"ops1@example.com"})
    outbox.clear()
    outbox.fail_for = set()
    before = _deliveries(db)
    assert delivery.redeliver(db, 1) == 0 and outbox == [] and _deliveries(db) == before
    # 게시가 끊긴 채 오래된 mock 보고서(복구 대상 조건)도 보내지 않는다
    db.execute(text("UPDATE reports SET status = 'APPROVED', published_at = now() - interval '30 minutes' WHERE id = 1"))
    db.commit()
    res = client.post("/api/reports/1/deliveries", headers=auth(world["reviewer"]))
    assert res.status_code == 409 and res.json()["code"] == "MOCK_REPORT"
    assert delivery.redeliver(db, 1) == 0 and outbox == [] and _deliveries(db) == before
    db.execute(text("UPDATE reports SET published_at = NULL, approved_at = now() - interval '30 minutes' WHERE id = 1"))
    db.commit()
    assert delivery.redeliver(db, 1) == 0 and outbox == [] and _status(db) == "APPROVED"
