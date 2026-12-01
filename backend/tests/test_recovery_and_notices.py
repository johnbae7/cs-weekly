"""비밀번호 찾기, 작성자 알림 메일, 직전 기간만 급증 판정."""

import re
from pathlib import Path

import pytest
from sqlalchemy import text

from app.core.config import get_settings
from tests.conftest import TEST_PASSWORD
from tests.helpers import auth, events, make_user

DATA = Path(__file__).resolve().parents[2] / "data" / "year2026"
NEW_PASSWORD = "green-harbor-48"


def _login(client, email, password=TEST_PASSWORD):
    return client.post("/api/auth/login", json={"email": email, "password": password})


def _ticket(outbox) -> str:
    return re.search(r"#ticket=([\w.\-]+)", outbox[-1]["html"]).group(1)


# ---------------------------------------------------------------- 비밀번호 찾기


def test_password_reset_by_mail(client, db, outbox):
    user = make_user(db, "up@example.com", "uploader")
    db.execute(text("UPDATE users SET failed_login_count = 3, locked_until = now() + interval '10 minutes' WHERE id = :i"), {"i": user.id})
    db.commit()
    old = auth(user)
    res = client.post("/api/auth/password/forgot", json={"email": "UP@example.com"})
    assert res.status_code == 202 and res.json() == {"accepted": True}
    assert outbox[-1]["to"] == "up@example.com" and "비밀번호 재설정" in outbox[-1]["subject"]
    assert "https://" in outbox[-1]["html"] or "http://" in outbox[-1]["html"]
    ticket = _ticket(outbox)

    assert client.post("/api/auth/password/reset", json={"ticket": ticket, "new_password": "short"}).status_code == 400
    assert client.post("/api/auth/password/reset", json={"ticket": ticket, "new_password": NEW_PASSWORD}).status_code == 204
    assert _login(client, "up@example.com", NEW_PASSWORD).status_code == 200  # 잠금도 풀렸다
    assert _login(client, "up@example.com").status_code == 401
    assert client.get("/api/reports", headers=old).status_code == 401  # 이전 토큰은 무효
    # 같은 링크는 다시 쓸 수 없다
    again = client.post("/api/auth/password/reset", json={"ticket": ticket, "new_password": "other-harbor-55"})
    assert again.status_code == 400 and again.json()["code"] == "RESET_INVALID"
    assert events(db, "password_reset")[-1]["result"] == "blocked"


def test_forgot_gives_the_same_answer_for_unknown_accounts(client, db, outbox):
    make_user(db, "gone@example.com", "uploader", status="SUSPENDED")
    for email in ("nobody@example.com", "gone@example.com"):
        res = client.post("/api/auth/password/forgot", json={"email": email})
        assert res.status_code == 202 and res.json() == {"accepted": True}
    assert outbox == []
    bad = client.post("/api/auth/password/reset", json={"ticket": "not-a-ticket", "new_password": NEW_PASSWORD})
    assert bad.status_code == 400 and bad.json()["code"] == "RESET_INVALID"


def test_forgot_is_rate_limited_per_address(client, db, outbox):
    make_user(db, "up@example.com", "uploader")
    for _ in range(5):
        assert client.post("/api/auth/password/forgot", json={"email": "up@example.com"}).status_code == 202
    assert len(outbox) == 3  # 같은 주소로는 한 시간에 3통까지
    assert client.post("/api/auth/password/forgot", json={"email": "up@example.com"}).status_code == 429  # IP 제한


def test_access_token_cannot_be_used_as_a_reset_ticket(client, db):
    user = make_user(db, "up@example.com", "uploader")
    token = auth(user)["Authorization"].split()[1]
    res = client.post("/api/auth/password/reset", json={"ticket": token, "new_password": NEW_PASSWORD})
    assert res.status_code == 400 and _login(client, "up@example.com").status_code == 200


# ---------------------------------------------------------------- 작성자 알림


@pytest.fixture
def notices_on(monkeypatch):
    monkeypatch.setattr(get_settings(), "notify_requester_enabled", True)


def _upload(client, user, week):
    path = DATA / f"{week}.csv"
    res = client.post("/api/uploads", files={"file": (path.name, path.read_bytes())}, headers=auth(user))
    assert res.status_code == 201, res.text
    return res.json()["id"]


def test_writer_is_told_when_the_report_is_published_or_rejected(client, db, world, outbox, notices_on):
    writer, lead = world["uploader"], world["reviewer"]
    w46, w47, w48 = (_upload(client, writer, w) for w in ("W46", "W47", "W48"))
    # 자동 게시(2트랙): 작성자에게 '게시 완료'
    r47 = client.post("/api/reports", json={"upload_id": w47, "compare_upload_id": w46}, headers=auth(writer)).json()["id"]
    mine = [m for m in outbox if m["to"] == "up@example.com"]
    assert len(mine) == 1 and "게시 완료" in mine[0]["subject"] and f"/reports/{r47}" in mine[0]["html"]
    # 승인 대기(1트랙) → 반려: 작성자에게 사유와 함께 '반려'
    r48 = client.post("/api/reports", json={"upload_id": w48, "compare_upload_id": w47}, headers=auth(writer)).json()["id"]
    outbox.clear()
    reason = "배송 문의 원인을 더 적어 주세요. 연락처 010-1234-5678"
    assert client.post(f"/api/reports/{r48}/reject", json={"reason": reason}, headers=auth(lead)).status_code == 200
    assert [m["to"] for m in outbox] == ["up@example.com"]
    assert "반려" in outbox[0]["subject"] and "배송 문의 원인" in outbox[0]["html"]
    assert "010-1234-5678" not in outbox[0]["html"]  # 사유에 든 개인정보 형태는 가린다


def test_writer_is_told_when_generation_fails(client, db, world, outbox, notices_on, monkeypatch):
    from app.services import llm_client

    def boom(*args, **kwargs):
        raise llm_client.LLMUnavailable("all failed")

    monkeypatch.setattr(llm_client, "generate", boom)
    writer = world["uploader"]
    report_id = client.post("/api/reports", json={"upload_id": _upload(client, writer, "W47")}, headers=auth(writer)).json()["id"]
    assert db.execute(text("SELECT status FROM reports WHERE id = :i"), {"i": report_id}).scalar_one() == "GENERATION_FAILED"
    assert [m["to"] for m in outbox] == ["up@example.com"] and "생성 실패" in outbox[0]["subject"]


# ---------------------------------------------------------------- 직전 기간만 급증 판정


def test_surge_is_judged_only_against_the_previous_period(client, db, world):
    """W48을 바로 앞 주(W47)와 비교하면 R3가 나오고, 떨어진 주(W45)와 비교하면 참고용 비교라 R3와 급증 이슈가 없다."""
    writer = world["uploader"]
    w45, _w46, w47, w48 = (_upload(client, writer, w) for w in ("W45", "W46", "W47", "W48"))

    def create(compare):
        rid = client.post("/api/reports", json={"upload_id": w48, "compare_upload_id": compare}, headers=auth(writer)).json()["id"]
        return client.get(f"/api/reports/{rid}", headers=auth(writer)).json()

    far = create(w45)
    assert far["metrics_json"]["compare"]["reference_only"] is True
    assert far["metrics_json"]["compare"]["previous"]["week_key"] == "2026-W45"  # 숫자와 그래프는 그대로 보여 준다
    assert [r["rule"] for r in far["review_reasons"]] == ["R2"]  # 불량 집중은 비교와 무관하게 판정한다
    assert db.execute(text("SELECT count(*) FROM issues WHERE rule = 'R3'")).scalar_one() == 0

    near = create(w47)
    assert near["metrics_json"]["compare"]["reference_only"] is False
    assert "R3" in [r["rule"] for r in near["review_reasons"]]


def test_reports_made_before_the_reference_flag_still_open(client, db, world):
    """예전에 만든 보고서에는 compare.reference_only 값이 없다. 그런 보고서도 상세 화면이 열려야 한다."""
    import json

    writer = world["uploader"]
    w47, w48 = _upload(client, writer, "W47"), _upload(client, writer, "W48")
    rid = client.post("/api/reports", json={"upload_id": w48, "compare_upload_id": w47}, headers=auth(writer)).json()["id"]
    # 예전 형식으로 되돌린다(값을 뺀다)
    metrics = db.execute(text("SELECT metrics_json FROM reports WHERE id = :i"), {"i": rid}).scalar_one()
    del metrics["compare"]["reference_only"]
    db.execute(
        text("UPDATE reports SET metrics_json = CAST(:m AS jsonb) WHERE id = :i"), {"m": json.dumps(metrics), "i": rid}
    )
    db.commit()
    res = client.get(f"/api/reports/{rid}", headers=auth(writer))
    assert res.status_code == 200, res.text
    assert "참고용 비교" not in res.json()["report_html"] and res.json()["report_html"]
