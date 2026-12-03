"""위협 목록(W1-08 초안)에 맞춘 보완: 요청 횟수 제한, 고객 정보 가림, 수신 도메인 제한."""

from sqlalchemy import text

from app.core.config import get_settings
from app.services import guardrails, review_rules
from tests.helpers import auth, events, make_recipient, make_user


def test_login_attempts_from_one_ip_are_limited(client, db, monkeypatch):
    """T-05: 같은 IP에서 로그인을 반복하면 429. 다른 IP는 영향이 없다."""
    monkeypatch.setattr(get_settings(), "rate_limit_login_per_minute", 3)
    body = {"email": "nobody@example.com", "password": "wrong-password-1"}
    assert [client.post("/api/auth/login", json=body).status_code for _ in range(4)] == [401, 401, 401, 429]
    blocked = client.post("/api/auth/login", json=body)
    assert blocked.json()["code"] == "TOO_MANY_REQUESTS"
    assert client.post("/api/auth/login", json=body, headers={"X-Forwarded-For": "198.51.100.7"}).status_code == 401
    assert [e["reason"] for e in events(db, "login") if e["result"] == "blocked"].count("rate_limit") == 2


def test_forwarded_for_uses_the_last_hop(client, db, monkeypatch):
    """X-Forwarded-For의 앞쪽 값은 클라이언트가 꾸밀 수 있으므로 마지막 값(Ingress가 붙인 값)으로 센다."""
    monkeypatch.setattr(get_settings(), "rate_limit_login_per_minute", 1)
    body = {"email": "nobody@example.com", "password": "wrong-password-1"}
    first = client.post("/api/auth/login", json=body, headers={"X-Forwarded-For": "1.1.1.1, 203.0.113.9"})
    second = client.post("/api/auth/login", json=body, headers={"X-Forwarded-For": "2.2.2.2, 203.0.113.9"})
    assert (first.status_code, second.status_code) == (401, 429)


def test_signups_from_one_ip_are_limited(client, db, monkeypatch):
    """T-05: 대량 가입·계정 열거 속도를 묶는다."""
    monkeypatch.setattr(get_settings(), "rate_limit_signup_per_hour", 2)
    codes = [
        client.post(
            "/api/auth/signup", json={"name": f"가입자{i}", "email": f"new{i}@example.com", "password": "blue-harbor-27"}
        ).status_code
        for i in range(3)
    ]
    assert codes == [201, 201, 429]
    assert db.execute(text("SELECT count(*) FROM users")).scalar_one() == 2


def _upload_row(db, user):
    return db.execute(
        text(
            "INSERT INTO uploads (uploader_id, period_start, period_end, week_key, file_name, file_type, file_size, "
            "row_count) VALUES (:u, '2026-11-23', '2026-11-29', '2026-W48', 'W48.csv', 'csv', 1, 1) RETURNING id"
        ),
        {"u": user.id},
    ).scalar_one()


def test_report_creation_is_limited_per_user(client, db, monkeypatch):
    """T-20, T-35: 생성 중인 보고서가 한도에 닿으면 새 요청은 429이고 보고서가 만들어지지 않는다."""
    monkeypatch.setattr(get_settings(), "generation_max_concurrent_per_user", 1)
    user = make_user(db, "up@example.com", "uploader")
    upload_id = _upload_row(db, user)
    db.execute(
        text("INSERT INTO reports (upload_id, requested_by, status) VALUES (:up, :u, 'GENERATING')"),
        {"up": upload_id, "u": user.id},
    )
    db.commit()
    res = client.post("/api/reports", json={"upload_id": upload_id}, headers=auth(user))
    assert res.status_code == 429 and res.json()["code"] == "TOO_MANY_REQUESTS"
    assert db.execute(text("SELECT count(*) FROM reports")).scalar_one() == 1


def test_report_creation_hourly_limit(client, db, monkeypatch):
    monkeypatch.setattr(get_settings(), "generation_max_per_hour", 2)
    monkeypatch.setattr("app.routers.reports.generation.run_generation", lambda *a, **k: None)
    monkeypatch.setattr(get_settings(), "generation_max_concurrent_per_user", 0)
    user = make_user(db, "up@example.com", "uploader")
    upload_id = _upload_row(db, user)
    db.commit()
    codes = [client.post("/api/reports", json={"upload_id": upload_id}, headers=auth(user)).status_code for _ in range(3)]
    assert codes == [202, 202, 429]


def test_remind_has_a_minimum_interval(client, db, world, outbox):
    """T-23: 같은 보고서의 재알림을 잇달아 누르면 두 번째는 429이고 메일이 나가지 않는다."""
    db.execute(
        text(
            "INSERT INTO uploads (uploader_id, period_start, period_end, week_key, file_name, file_type, file_size, "
            "row_count) VALUES (:u, '2026-11-23', '2026-11-29', '2026-W48', 'W48.csv', 'csv', 1, 1)"
        ),
        {"u": world["uploader"].id},
    )
    db.execute(
        text(
            "INSERT INTO reports (upload_id, requested_by, status, track, published_at) "
            "VALUES (1, :u, 'DELIVERED', 'AUTO', now())"
        ),
        {"u": world["uploader"].id},
    )
    db.commit()
    lead = auth(world["reviewer"])
    assert client.post("/api/reports/1/remind", headers=lead).status_code == 202
    sent = len(outbox)
    second = client.post("/api/reports/1/remind", headers=lead)
    assert second.status_code == 429 and len(outbox) == sent


def test_customer_values_in_text_are_masked_before_llm():
    """T-16: 문의내용에 그 행의 고객명·주소·주문번호가 그대로 적혀 있으면 가리고 R1로 올린다."""
    row = {
        "consult_id": "C1", "inquiry_type": "배송", "product_name": "텀블러 500ml",
        "content": "홍길동입니다. 주문 ORD-W48-00001 건을 서울특별시 가상구 테스트로 12로 보내 주세요.",
        "resolution": "홍길동 고객께 안내 완료",
        "private": ["홍길동", "서울특별시 가상구 테스트로 12", "ORD-W48-00001"],
    }
    checked = guardrails.check_input([row], None)
    sent = checked.rows[0]
    assert set(sent) == {"consult_id", "inquiry_type", "product_name", "content", "resolution"}  # private는 보내지 않는다
    for secret in row["private"]:
        assert secret not in sent["content"] and secret not in sent["resolution"]
    assert sent["content"].count("[고객정보]") == 3
    assert checked.pii_kinds == ["customer"] and checked.pii_consult_ids == ["C1"]
    decision = review_rules.judge(
        input_pii=checked.pii_kinds, output_pii=[], request_review=False, invalid_evidence=0, number_mismatches=0,
        risk_score=10,
    )
    assert decision.track == "REVIEW" and "고객 정보" in decision.reasons[0]["detail"]


def test_rows_without_customer_values_are_not_flagged():
    row = {
        "consult_id": "C1", "inquiry_type": "배송", "product_name": "텀블러 500ml",
        "content": "텀블러 500ml 주문했는데 언제 도착하나요?", "resolution": "배송 일정 안내",
        "private": ["김민준", None, "ORD-W48-00001"],
    }
    checked = guardrails.check_input([row], None)
    assert checked.pii_kinds == [] and checked.rows[0]["content"] == row["content"]


def test_recipient_domains_can_be_restricted(client, db, world, monkeypatch):
    """T-21: 허용 도메인을 정하면 그 밖의 주소는 수신자 목록에 넣을 수 없다."""
    monkeypatch.setattr(get_settings(), "mail_allowed_domains", "example.com")
    lead = auth(world["reviewer"])
    before = db.execute(text("SELECT count(*) FROM recipients WHERE active")).scalar_one()
    bad = client.put(
        "/api/recipients",
        json={"items": [{"recipient_group": "cs", "name": "외부", "email": "attacker@evil.test", "active": True}]},
        headers=lead,
    )
    assert bad.status_code == 400 and bad.json()["code"] == "DOMAIN_NOT_ALLOWED"
    assert db.execute(text("SELECT count(*) FROM recipients WHERE active")).scalar_one() == before
    ok = client.put(
        "/api/recipients",
        json={"items": [{"recipient_group": "cs", "name": "내부", "email": "new@example.com", "active": True}]},
        headers=lead,
    )
    assert ok.status_code == 200


def test_existence_is_not_revealed_to_uploaders(client, db):
    """T-01, T-32: 작성자에게 없는 자료와 남의 자료가 같은 응답(403)이다."""
    a, b = make_user(db, "a@example.com", "uploader"), make_user(db, "b@example.com", "uploader")
    make_recipient(db, "cs@example.com")
    other = _upload_row(db, b)
    db.commit()
    for upload_id in (other, 9999):
        assert client.get(f"/api/uploads/{upload_id}/consults", headers=auth(a)).status_code == 403
        assert client.post("/api/reports", json={"upload_id": upload_id}, headers=auth(a)).status_code == 403
