"""마이그레이션 0009(2026-12-03): 승인·로그인·반려 시각, 업로드 때 민감정보 검사 기록, 보안 기록 접속 IP, SESSION_SECRET."""

import importlib.util
from pathlib import Path

import jwt
import pytest
from sqlalchemy import text

from app.core.config import get_settings
from tests.conftest import TEST_PASSWORD
from tests.helpers import auth, events, make_user
from tests.test_review import _approve, _make
from tests.test_uploads import ROW, csv_bytes, upload

MIGRATION = Path(__file__).resolve().parents[1] / "migrations" / "versions" / "0009_audit_times_pii.py"


def _one(db, sql, **params):
    return db.execute(text(sql), params).one()


# ---------------------------------------------------------------- 업로드 때 민감정보 검사(consults.pii_kinds)


def test_upload_records_pii_kinds_for_every_row(client, db, world):
    rows = [
        {**ROW, "상담ID": "A-1", "문의내용": "배송이 늦어요"},
        {**ROW, "상담ID": "A-2", "문의내용": "연락처는 010-1234-5678 입니다"},
        {**ROW, "상담ID": "A-3", "고객명": "홍비밀", "문의내용": "홍비밀 이름으로 주문했어요"},
    ]
    assert upload(client, world["uploader"], "a.csv", csv_bytes(rows)).status_code == 201
    stored = dict(db.execute(text("SELECT consult_id, pii_kinds FROM consults")).all())
    assert stored["A-1"] == [] and stored["A-2"] == ["phone"] and stored["A-3"] == ["customer"]


def test_r1_uses_stored_kinds_for_rows_outside_the_llm_sample(client, db, world, monkeypatch):
    """LLM에는 일부 행만 보내도(LLM_MAX_ROWS) R1은 업로드 때 모든 행을 검사한 기록으로 판정한다."""
    monkeypatch.setattr(get_settings(), "llm_max_rows", 1)
    rows = [
        {**ROW, "상담ID": "A-1", "접수일시": "2026-11-23 09:00:00", "문의내용": "배송이 늦어요"},
        {**ROW, "상담ID": "A-2", "접수일시": "2026-11-23 10:00:00", "문의내용": "연락처는 010-1234-5678 입니다"},
    ]
    report_id = _make(client, world, review=False, rows=rows)
    detail = client.get(f"/api/reports/{report_id}", headers=auth(world["reviewer"])).json()
    assert [r["rule"] for r in detail["review_reasons"]] == ["R1"] and detail["track"] == "REVIEW"
    assert "010-1234-5678" not in str(detail["review_reasons"])
    assert any(e["action"] == "guardrail_mask" and e["reason"] == "input:phone rows=1" for e in events(db))


def test_old_uploads_without_record_are_judged_from_raw_text(client, db, world):
    """0009 이전 업로드(pii_kinds가 비어 있음)는 지금처럼 원문으로 판정한다."""
    rows = [{**ROW, "상담ID": "A-1", "문의내용": "연락처는 010-1234-5678 입니다"}]
    upload_id = upload(client, world["uploader"], "a.csv", csv_bytes(rows)).json()["id"]
    db.execute(text("UPDATE consults SET pii_kinds = NULL"))
    db.commit()
    res = client.post("/api/reports", json={"upload_id": upload_id}, headers=auth(world["uploader"]))
    detail = client.get(f"/api/reports/{res.json()['id']}", headers=auth(world["reviewer"])).json()
    assert [r["rule"] for r in detail["review_reasons"]] == ["R1"]


# ---------------------------------------------------------------- 시각 칸


def test_user_approval_and_login_times(client, db, world):
    client.post("/api/auth/signup", json={"name": "새사람", "email": "new@example.com", "password": "Harbor-blue-2026"})
    new_id = _one(db, "SELECT id FROM users WHERE email = 'new@example.com'").id
    assert tuple(_one(db, "SELECT approved_at, last_login_at FROM users WHERE id = :i", i=new_id)) == (None, None)
    body = {"role": "recipient", "recipient_group": "cs"}
    assert client.post(f"/api/admin/users/{new_id}/approve", json=body, headers=auth(world["reviewer"])).status_code == 200
    assert client.post("/api/auth/login", json={"email": "new@example.com", "password": "Harbor-blue-2026"}).status_code == 200
    db.expire_all()
    row = _one(db, "SELECT approved_at, last_login_at FROM users WHERE id = :i", i=new_id)
    assert row.approved_at is not None and row.last_login_at is not None

    listed = client.get("/api/admin/users", headers=auth(world["reviewer"])).json()["items"]
    mine = next(u for u in listed if u["id"] == new_id)
    assert mine["approved_at"] and mine["last_login_at"]
    seeded = next(u for u in listed if u["id"] == world["uploader"].id)
    assert seeded["approved_at"] is None and seeded["last_login_at"] is None  # 승인 기록·로그인이 없으면 비어 있다


def test_failed_login_and_session_restore_do_not_count_as_login(client, db):
    user = make_user(db, "up@example.com", "uploader")
    assert client.post("/api/auth/login", json={"email": "up@example.com", "password": "wrong-password-1"}).status_code == 401
    assert _one(db, "SELECT last_login_at FROM users WHERE id = :i", i=user.id).last_login_at is None
    assert client.post("/api/auth/login", json={"email": "up@example.com", "password": TEST_PASSWORD}).status_code == 200
    db.expire_all()
    first = _one(db, "SELECT last_login_at FROM users WHERE id = :i", i=user.id).last_login_at
    assert first is not None
    origin = get_settings().app_base_url
    assert client.post("/api/auth/session", headers={"Origin": origin}).status_code == 200
    db.expire_all()
    assert _one(db, "SELECT last_login_at FROM users WHERE id = :i", i=user.id).last_login_at == first


def test_report_approval_and_rejection_times(client, db, world):
    first, second = _make(client, world), _make(client, world)
    assert _approve(client, world["reviewer"], first).status_code == 200
    res = client.post(f"/api/reports/{second}/reject", json={"reason": "다시 확인"}, headers=auth(world["reviewer"]))
    assert res.status_code == 200
    a = _one(db, "SELECT approved_at, rejected_by, rejected_at FROM reports WHERE id = :i", i=first)
    r = _one(db, "SELECT approved_at, rejected_by, rejected_at FROM reports WHERE id = :i", i=second)
    assert a.approved_at is not None and (a.rejected_by, a.rejected_at) == (None, None)
    assert r.approved_at is None and r.rejected_by == world["reviewer"].id and r.rejected_at is not None


# ---------------------------------------------------------------- 보안 기록 접속 IP


def test_security_events_record_client_ip_with_the_rate_limit_rule(client, db):
    """접속 IP는 로그인·횟수 제한과 같은 규칙(X-Forwarded-For의 마지막 값, 없으면 연결 주소)으로 남긴다."""
    body = {"email": "nobody@example.com", "password": "wrong-password-1"}
    client.post("/api/auth/login", json=body, headers={"X-Forwarded-For": "203.0.113.9, 198.51.100.7"})
    client.post("/api/auth/login", json=body)
    ips = [r.ip for r in db.execute(text("SELECT ip FROM security_events WHERE action = 'login' ORDER BY id")).all()]
    assert ips == ["198.51.100.7", "testclient"]


# ---------------------------------------------------------------- 기존 행 채우기(0009 upgrade)


def test_backfill_reads_times_from_security_events(client, db, world):
    spec = importlib.util.spec_from_file_location("m0009", MIGRATION)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    approved, rejected, untouched = _make(client, world), _make(client, world), _make(client, world)
    _approve(client, world["reviewer"], approved)
    client.post(f"/api/reports/{rejected}/reject", json={"reason": "다시 확인"}, headers=auth(world["reviewer"]))
    lead = world["reviewer"].id
    db.execute(text("UPDATE reports SET approved_at = NULL, rejected_by = NULL, rejected_at = NULL"))
    db.execute(text("UPDATE users SET approved_by = :l WHERE id = :u"), {"l": lead, "u": world["cs1"].id})
    db.execute(text(
        "INSERT INTO security_events (user_id, action, target, result) VALUES (:l, 'user_approve', :t, 'allowed'), "
        "(:l, 'user_approve', 'user:abc', 'allowed')"
    ), {"l": lead, "t": f"user:{world['cs1'].id}"})
    db.commit()
    for statement in module._BACKFILL:
        db.execute(text(statement))
    db.commit()
    assert _one(db, "SELECT approved_at FROM users WHERE id = :i", i=world["cs1"].id).approved_at is not None
    assert _one(db, "SELECT approved_at FROM users WHERE id = :i", i=world["ops1"].id).approved_at is None  # 기록이 없으면 비워 둔다
    assert _one(db, "SELECT approved_at FROM reports WHERE id = :i", i=approved).approved_at is not None
    r = _one(db, "SELECT rejected_by, rejected_at FROM reports WHERE id = :i", i=rejected)
    assert r.rejected_by == lead and r.rejected_at is not None
    assert tuple(_one(db, "SELECT approved_at, rejected_by FROM reports WHERE id = :i", i=untouched)) == (None, None)


# ---------------------------------------------------------------- SESSION_SECRET


def test_session_cookie_uses_its_own_secret_when_set(client, db, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "session_secret", "s" * 64)
    make_user(db, "up@example.com", "uploader")
    res = client.post("/api/auth/login", json={"email": "up@example.com", "password": TEST_PASSWORD})
    cookie = client.cookies.get("cs_session")
    assert jwt.decode(cookie, "s" * 64, algorithms=["HS256"])["typ"] == "session"
    with pytest.raises(jwt.InvalidSignatureError):
        jwt.decode(cookie, settings.jwt_secret, algorithms=["HS256"])
    jwt.decode(res.json()["access_token"], settings.jwt_secret, algorithms=["HS256"])  # 접근 토큰은 JWT_SECRET 그대로

    origin = {"Origin": settings.app_base_url}
    assert client.post("/api/auth/session", headers=origin).status_code == 200
    monkeypatch.setattr(settings, "session_secret", "t" * 64)  # 세션 키만 바꾸면 쿠키만 무효가 된다
    assert client.post("/api/auth/session", headers=origin).status_code == 401
    assert client.get("/api/reports", headers={"Authorization": f"Bearer {res.json()['access_token']}"}).status_code in (200, 403)
