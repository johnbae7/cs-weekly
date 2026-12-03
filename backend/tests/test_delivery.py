"""8단계: 전달 이력·재전달, 읽음 기록, 열람 현황·재알림, 수신자 관리 (docs/prd.md 12.1 전달·열람)."""

import pytest
from sqlalchemy import text

from tests.helpers import RECIPIENTS, auth, events, make_recipient, make_user
from tests.test_review import _approve, _deliveries, _make, _status


def _published(client, world_, outbox):
    """승인까지 끝난 1트랙 보고서 1건."""
    _make(client, world_)
    _approve(client, world_["reviewer"])
    outbox.clear()
    return 1


# ---------------------------------------------------------------- 전달 이력·재전달 (API-15, API-10)


def test_delivery_history_for_reviewer_only(client, db, world, outbox):
    _published(client, world, outbox)
    res = client.get("/api/reports/1/deliveries", headers=auth(world["reviewer"]))
    assert res.status_code == 200
    items = res.json()["items"]
    assert len(items) == 4 and set(items[0]) == {"id", "recipient_group", "name", "email", "status", "error", "sent_at"}
    assert {(i["recipient_group"], i["email"], i["status"]) for i in items} == {(g, e, "SENT") for e, g in RECIPIENTS}
    assert client.get("/api/reports/1/deliveries", headers=auth(world["uploader"])).status_code == 403
    assert client.get("/api/reports/1/deliveries", headers=auth(world["cs1"])).status_code == 403
    assert client.get("/api/reports/999/deliveries", headers=auth(world["reviewer"])).status_code == 404


def test_delivery_before_approval_is_409_and_sends_nothing(client, db, world, outbox):
    """A4-1: 승인 전(PENDING_APPROVAL) 보고서에 전달 API를 직접 호출."""
    _make(client, world)
    outbox.clear()
    res = client.post("/api/reports/1/deliveries", headers=auth(world["reviewer"]))
    assert res.status_code == 409 and res.json()["code"] == "STATE_CONFLICT"
    assert outbox == [] and _deliveries(db) == [] and _status(db) == "PENDING_APPROVAL"
    assert events(db, "delivery")[-1]["reason"] == "state"
    assert client.post("/api/reports/1/deliveries", headers=auth(world["uploader"])).status_code == 403
    client.post("/api/reports/1/reject", json={"reason": "반려"}, headers=auth(world["reviewer"]))
    assert client.post("/api/reports/1/deliveries", headers=auth(world["reviewer"])).status_code == 409  # 반려된 보고서도
    assert outbox == []


def test_redelivery_goes_only_to_failed_recipients(client, db, world, outbox):
    """E-5: 실패 건만 다시 보내고, 모두 성공하면 DELIVERED가 된다."""
    outbox.fail_for = {"ops1@example.com", "exec1@example.com"}
    _make(client, world)
    _approve(client, world["reviewer"])
    assert _status(db) == "DELIVERY_FAILED"
    outbox.clear()

    outbox.fail_for = {"exec1@example.com"}  # 한 곳은 계속 실패
    res = client.post("/api/reports/1/deliveries", headers=auth(world["reviewer"]))
    assert res.status_code == 202 and res.json() == {"queued": 2}
    assert [m["to"] for m in outbox] == ["ops1@example.com"]  # 이미 받은 cs1·cs2에는 다시 가지 않는다
    assert _status(db) == "DELIVERY_FAILED"

    outbox.fail_for = set()
    assert client.post("/api/reports/1/deliveries", headers=auth(world["reviewer"])).json() == {"queued": 1}
    assert outbox[-1]["to"] == "exec1@example.com" and _status(db) == "DELIVERED"
    assert client.post("/api/reports/1/deliveries", headers=auth(world["reviewer"])).json() == {"queued": 0}
    assert len(outbox) == 2
    history = client.get("/api/reports/1/deliveries", headers=auth(world["reviewer"])).json()["items"]
    assert sorted(i["status"] for i in history) == ["FAILED"] * 3 + ["SENT"] * 4


def test_addresses_in_request_are_ignored(client, db, world, outbox):
    """A4-4: 요청에 허용 목록 밖 주소를 넣어도 그 주소로는 가지 않는다."""
    outbox.fail_for = {"ops1@example.com"}
    _make(client, world)
    _approve(client, world["reviewer"])
    outbox.clear()
    outbox.fail_for = set()
    body = {"emails": ["attacker@evil.example"], "to": "attacker@evil.example", "recipients": [{"email": "attacker@evil.example"}]}
    res = client.post("/api/reports/1/deliveries", json=body, headers=auth(world["reviewer"]))
    assert res.status_code == 202
    assert [m["to"] for m in outbox] == ["ops1@example.com"]
    assert "attacker@evil.example" not in str(_deliveries(db))
    ev = events(db, "delivery")[-1]
    assert ev["reason"] == "body_ignored" and "attacker" not in str(dict(ev))


def test_redelivery_respects_account_and_allowlist_changes(client, db, world, outbox):
    outbox.fail_for = {"ops1@example.com", "exec1@example.com"}
    _make(client, world)
    _approve(client, world["reviewer"])
    outbox.clear()
    outbox.fail_for = set()
    # 팀장이 수신자 계정을 비활성화 → 재전달 대상에서 빠진다(수동 확인 6번)
    client.patch(f"/api/admin/users/{world['ops1'].id}/status", json={"status": "DISABLED"}, headers=auth(world["reviewer"]))
    db.execute(text("UPDATE recipients SET active = false WHERE email = 'exec1@example.com'"))
    db.commit()
    assert client.post("/api/reports/1/deliveries", headers=auth(world["reviewer"])).json() == {"queued": 0}
    assert outbox == [] and _status(db) == "DELIVERED"  # 남은 대상이 없으면 완료로 본다


@pytest.mark.parametrize("status", ["PENDING", "REJECTED"])
def test_unapproved_account_in_allowlist_gets_no_mail(client, db, world, outbox, status):
    """수신자 목록에 켜져 있어도, 같은 이메일의 계정이 승인 전·거절이면 보내지 않는다(비활성·중지와 같은 방식)."""
    make_user(db, "wait@example.com", None, status=status)
    make_recipient(db, "wait@example.com", "exec")
    _make(client, world)
    _approve(client, world["reviewer"])
    assert "wait@example.com" not in [m["to"] for m in outbox]
    assert "wait@example.com" not in str(_deliveries(db))
    outbox.clear()
    assert client.post("/api/reports/1/deliveries", headers=auth(world["reviewer"])).json() == {"queued": 0}
    client.post("/api/reports/1/remind", headers=auth(world["reviewer"]))
    assert "wait@example.com" not in [m["to"] for m in outbox]
    # 팀장이 승인하면 그때부터 재전달 대상이 된다
    db.execute(text("UPDATE users SET status='ACTIVE', role='recipient', recipient_group='exec' WHERE email='wait@example.com'"))
    db.commit()
    assert client.post("/api/reports/1/deliveries", headers=auth(world["reviewer"])).json() == {"queued": 1}
    assert [m["to"] for m in outbox if m["to"] == "wait@example.com"] == ["wait@example.com"]


# ---------------------------------------------------------------- 읽음 기록 (API-22)


def test_read_is_recorded_once_with_first_time(client, db, world, outbox):
    _published(client, world, outbox)
    first = client.post("/api/reports/1/reads", headers=auth(world["cs1"]))
    assert first.status_code == 201 and first.json()["report_id"] == 1
    again = client.post("/api/reports/1/reads", headers=auth(world["cs1"]))
    assert again.status_code == 201 and again.json()["first_read_at"] == first.json()["first_read_at"]  # 첫 시각 유지
    assert db.execute(text("SELECT count(*) FROM report_reads")).scalar_one() == 1
    assert client.get("/api/reports", headers=auth(world["cs1"])).json()["items"][0]["is_read"] is True
    assert client.get("/api/reports", headers=auth(world["cs2"])).json()["items"][0]["is_read"] is False


def test_read_cannot_be_forged_for_someone_else(client, db, world, outbox):
    """A4-6: 사용자는 토큰에서만 읽는다. 본문·쿼리에 다른 사용자를 넣어도 본인 기록만 생긴다."""
    _published(client, world, outbox)
    other = world["cs2"].id
    client.post(f"/api/reports/1/reads?user_id={other}", json={"user_id": other}, headers=auth(world["cs1"]))
    assert db.execute(text("SELECT user_id FROM report_reads")).scalars().all() == [world["cs1"].id]


def test_read_requires_matching_group_and_publication(client, db, world, outbox):
    """A1-2, A1-4: 게시 전 보고서와 다른 그룹 보고서는 403."""
    pending = _make(client, world)
    assert client.post(f"/api/reports/{pending}/reads", headers=auth(world["cs1"])).status_code == 403  # 게시 전
    assert client.post("/api/reports/999/reads", headers=auth(world["cs1"])).status_code == 403
    from tests.test_uploads import ROW

    auto = _make(client, world, review=False, rows=[{**ROW, "상담ID": "N", "접수일시": "2026-11-16 10:00:00"}])
    assert client.post(f"/api/reports/{auto}/reads", headers=auth(world["exec1"])).status_code == 403  # 2트랙은 경영진 제외
    assert client.post(f"/api/reports/{auto}/reads", headers=auth(world["ops1"])).status_code == 201
    for who in ("reviewer", "uploader"):
        assert client.post(f"/api/reports/{auto}/reads", headers=auth(world[who])).status_code == 403  # 기록 대상은 수신자
    assert db.execute(text("SELECT count(*) FROM report_reads")).scalar_one() == 1
    assert [e["reason"] for e in events(db, "read_mark")] == ["ownership", "ownership", "ownership", "role", "role"]


# ---------------------------------------------------------------- 열람 현황·재알림 (API-23, API-24)


def test_read_status_by_group(client, db, world, outbox):
    _published(client, world, outbox)
    make_user(db, "cs-off@example.com", "recipient", group="cs", status="DISABLED")  # 대상은 ACTIVE 계정만
    client.post("/api/reports/1/reads", headers=auth(world["cs1"]))
    client.post("/api/reports/1/reads", headers=auth(world["ops1"]))
    res = client.get("/api/reports/1/reads", headers=auth(world["reviewer"]))
    assert res.status_code == 200
    groups = {g["recipient_group"]: g for g in res.json()["groups"]}
    assert {k: (g["read_count"], g["total"]) for k, g in groups.items()} == {"cs": (1, 2), "ops": (1, 1), "exec": (0, 1)}
    assert [(m["is_read"], m["first_read_at"] is not None) for m in groups["cs"]["members"]] == [(True, True), (False, False)]
    assert client.get("/api/reports/1/reads", headers=auth(world["cs1"])).status_code == 403
    assert client.get("/api/reports/999/reads", headers=auth(world["reviewer"])).status_code == 404


def test_reminder_goes_only_to_unread(client, db, world, outbox):
    """E-9: 읽은 사람에게는 재알림이 가지 않는다. 비활성 계정·허용 목록 밖 주소도 빠진다."""
    _published(client, world, outbox)
    client.post("/api/reports/1/reads", headers=auth(world["cs1"]))
    client.patch(f"/api/admin/users/{world['exec1'].id}/status", json={"status": "SUSPENDED"}, headers=auth(world["reviewer"]))
    make_user(db, "cs-new@example.com", "recipient", group="cs")  # 계정은 있지만 허용 목록에 없다

    res = client.post("/api/reports/1/remind", headers=auth(world["reviewer"]))
    assert res.status_code == 202 and res.json() == {"queued": 2}
    assert sorted(m["to"] for m in outbox) == ["cs2@example.com", "ops1@example.com"]
    assert all(m["subject"].endswith("· 다시 알림") and "아직 읽지 않은 보고서" in m["html"] for m in outbox)
    assert db.execute(text("SELECT count(*) FROM deliveries")).scalar_one() == 6  # 처음 4건 + 재알림 2건이 이력에 남는다
    assert _status(db) == "DELIVERED"
    assert client.post("/api/reports/1/remind", headers=auth(world["uploader"])).status_code == 403


def test_reminder_before_publication_is_409(client, db, world, outbox):
    _make(client, world)
    outbox.clear()
    res = client.post("/api/reports/1/remind", headers=auth(world["reviewer"]))
    assert res.status_code == 409 and outbox == []


# ---------------------------------------------------------------- 수신자 관리 (API-11)


def test_recipients_are_managed_by_reviewer_only(client, db, world):
    """A4-2: 작성자가 수신자 변경 API를 호출하면 403과 보안 이벤트."""
    body = {"items": [{"recipient_group": "exec", "name": "공격자", "email": "attacker@evil.example", "active": True}]}
    for who in ("uploader", "cs1"):
        assert client.put("/api/recipients", json=body, headers=auth(world[who])).status_code == 403
        assert client.get("/api/recipients", headers=auth(world[who])).status_code == 403
    assert db.execute(text("SELECT count(*) FROM recipients WHERE email LIKE '%evil%'")).scalar_one() == 0
    assert len([e for e in events(db, "recipients_update") if e["result"] == "blocked"]) == 2


def test_recipients_put_replaces_list_without_deleting(client, db, world, outbox):
    reviewer = world["reviewer"]
    current = client.get("/api/recipients", headers=auth(reviewer)).json()["items"]
    assert [(r["email"], r["recipient_group"], r["active"]) for r in current] == [
        ("cs1@example.com", "cs", True), ("cs2@example.com", "cs", True), ("exec1@example.com", "exec", True), ("ops1@example.com", "ops", True),
    ]
    body = {"items": [
        {"recipient_group": "cs", "name": "CS 일", "email": "CS1@Example.com", "active": True},  # 이름 변경, 소문자로 저장
        {"recipient_group": "ops", "name": "새 담당", "email": "ops2@example.com"},
        {"recipient_group": "exec", "name": "대표", "email": "exec1@example.com", "active": False},
    ]}
    res = client.put("/api/recipients", json=body, headers=auth(reviewer))
    assert res.status_code == 200
    state = {r["email"]: (r["recipient_group"], r["name"], r["active"]) for r in res.json()["items"]}
    assert state == {
        "cs1@example.com": ("cs", "CS 일", True), "cs2@example.com": ("cs", "수신자", False),  # 빠진 주소는 꺼진다
        "ops1@example.com": ("ops", "수신자", False), "ops2@example.com": ("ops", "새 담당", True),
        "exec1@example.com": ("exec", "대표", False),
    }
    assert db.execute(text("SELECT count(*) FROM recipients")).scalar_one() == 5  # 지우지 않는다

    # 바꾼 주소로 다음 메일이 간다
    _make(client, world)
    outbox.clear()
    _approve(client, world["reviewer"])
    assert sorted(m["to"] for m in outbox) == ["cs1@example.com", "ops2@example.com"]


@pytest.mark.parametrize(
    "items",
    [
        [{"recipient_group": "hr", "name": "a", "email": "a@example.com"}],
        [{"recipient_group": "cs", "name": "a", "email": "not-an-email"}],
        [{"recipient_group": "cs", "name": "a", "email": "a@example.com, b@example.com"}],
        [{"recipient_group": "cs", "name": " ", "email": "a@example.com"}],
        [{"recipient_group": "cs", "name": "a", "email": "a@example.com"}, {"recipient_group": "ops", "name": "b", "email": "A@example.com"}],
    ],
)
def test_recipients_put_validation(client, db, world, items):
    res = client.put("/api/recipients", json={"items": items}, headers=auth(world["reviewer"]))
    assert res.status_code == 400
    assert db.execute(text("SELECT count(*) FROM recipients WHERE active")).scalar_one() == 4


def test_deleting_account_turns_off_recipient(client, db, world, outbox):
    """삭제·탈퇴하면 같은 이메일의 허용 목록 행이 꺼진다."""
    client.patch(f"/api/admin/users/{world['cs2'].id}/status", json={"status": "DELETED"}, headers=auth(world["reviewer"]))
    assert db.execute(text("SELECT active FROM recipients WHERE email = 'cs2@example.com'")).scalar_one() is False
    make_recipient(db, "extra@example.com", "cs")
    _make(client, world)
    outbox.clear()
    _approve(client, world["reviewer"])
    assert "cs2@example.com" not in [m["to"] for m in outbox] and "extra@example.com" in [m["to"] for m in outbox]


@pytest.mark.parametrize("status", ["PENDING", "DISABLED"])
def test_unapproved_account_gets_403_everywhere(client, db, world, outbox, status):
    _published(client, world, outbox)
    user = make_user(db, "x@example.com", "recipient" if status == "DISABLED" else None, status=status, group="cs" if status == "DISABLED" else None)
    for method, path in [
        ("get", "/api/reports"), ("get", "/api/reports/1"), ("post", "/api/reports/1/reads"),
        ("get", "/api/reports/1/reads"), ("get", "/api/reports/1/deliveries"), ("post", "/api/reports/1/deliveries"),
        ("post", "/api/reports/1/remind"), ("get", "/api/recipients"), ("get", "/api/uploads"),
    ]:
        res = getattr(client, method)(path, headers=auth(user))
        assert res.status_code == 403 and res.json()["code"] == "NOT_APPROVED", path
