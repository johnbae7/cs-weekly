"""docs/prd.md 12.2 수동 확인 7개를 API로 이어서 따라간다(화면이 부르는 순서 그대로)."""

from pathlib import Path

from sqlalchemy import text

from app.core.config import get_settings

DATA = Path(__file__).resolve().parents[2] / "data" / "samples"
PW = "Harbor-blue-2026"


def _login(client, email, password=PW):
    res = client.post("/api/auth/login", json={"email": email, "password": password})
    return res, ({"Authorization": f"Bearer {res.json()['access_token']}"} if res.status_code == 200 else None)


def _signup(client, name, email):
    assert client.post("/api/auth/signup", json={"name": name, "email": email, "password": PW}).status_code == 201


def test_full_flow_from_signup_to_withdrawal(client, db, outbox, monkeypatch):
    from tests.helpers import make_user

    monkeypatch.setattr(get_settings(), "llm_provider_order", "mock")
    lead = make_user(db, "lead@example.com", "reviewer", name="김팀장")
    make_user(db, "lead2@example.com", "reviewer", name="부팀장")  # 마지막 검토자 보호에 걸리지 않게
    _, lead_h = _login(client, "lead@example.com", "test-password-1")

    # 1) 가입 → 로그인 → '열람 승인 대기' → 팀장이 승인 → 다시 로그인 → 게시판이 열린다
    people = {"writer": ("박작성", "uploader", None), "md": ("남엠디", "recipient", "ops"), "cs": ("이상담", "recipient", "cs"), "ceo": ("최대표", "recipient", "exec")}
    headers = {}
    for key, (name, role, group) in people.items():
        email = f"{key}@example.com"
        _signup(client, name, email)
        res, h = _login(client, email)
        assert res.json()["user"]["status"] == "PENDING"
        assert client.get("/api/reports", headers=h).status_code == 403  # 열람 승인 대기
        pending = client.get("/api/admin/users?status=PENDING", headers=lead_h).json()["items"]
        user_id = next(u["id"] for u in pending if u["email"] == email)
        body = {"role": role} | ({"recipient_group": group} if group else {})
        assert client.post(f"/api/admin/users/{user_id}/approve", json=body, headers=lead_h).status_code == 200
        res, headers[key] = _login(client, email)
        assert res.json()["user"]["status"] == "ACTIVE" and client.get("/api/reports", headers=headers[key]).status_code == 200
    recipients = [{"recipient_group": g, "name": n, "email": f"{k}@example.com"} for k, (n, r, g) in people.items() if r == "recipient"]
    assert client.put("/api/recipients", json={"items": recipients}, headers=lead_h).status_code == 200

    # 2) 작성자가 W47 파일로 생성 → 2트랙으로 게시. W48(비교 기준 W47) → 1트랙, 사유 R2·R3, 이슈 2건
    def up(name):
        res = client.post("/api/uploads", files={"file": (name, (DATA / name).read_bytes())}, headers=headers["writer"])
        assert res.status_code == 201, res.text
        return res.json()["id"]

    w46, w47, w48 = up("W46.csv"), up("W47.csv"), up("W48.xlsx")
    outbox.clear()
    r47 = client.post("/api/reports", json={"upload_id": w47, "compare_upload_id": w46}, headers=headers["writer"]).json()["id"]
    r48 = client.post("/api/reports", json={"upload_id": w48, "compare_upload_id": w47}, headers=headers["writer"]).json()["id"]
    board = {i["id"]: i for i in client.get("/api/reports", headers=headers["writer"]).json()["items"]}
    assert (board[r47]["status"], board[r47]["track"], board[r47]["review_rules"]) == ("DELIVERED", "AUTO", [])
    assert (board[r48]["status"], board[r48]["track"], board[r48]["review_rules"]) == ("PENDING_APPROVAL", "REVIEW", ["R2", "R3"])
    assert db.execute(text("SELECT count(*) FROM issues WHERE report_id = :r"), {"r": r48}).scalar_one() == 0  # 이슈는 게시 때 생긴다
    auto_mail = sorted(m["to"] for m in outbox if m["subject"].endswith("· 게시"))
    assert auto_mail == ["cs@example.com", "md@example.com"]  # 일반 주: 경영진 제외
    assert any(m["subject"].endswith("· 검토 요청") and m["to"] == "lead@example.com" for m in outbox)

    # 3) 팀장이 문장을 고치고 승인 → 게시. 전달 이력과 열람 현황이 보인다
    outbox.clear()
    assert client.patch(f"/api/reports/{r48}", json={"sections": {"next_actions": ["T5 불량 원인을 제조사에 확인합니다."]}}, headers=lead_h).status_code == 200
    assert client.post(f"/api/reports/{r48}/approve", json={"reasons_confirmed": True}, headers=lead_h).status_code == 200
    detail = client.get(f"/api/reports/{r48}", headers=lead_h).json()
    assert detail["status"] == "DELIVERED" and "T5 불량 원인을 제조사에 확인합니다." in detail["report_html"]
    assert db.execute(text("SELECT count(*) FROM issues WHERE report_id = :r"), {"r": r48}).scalar_one() == 2  # 게시되며 R2·R3 이슈
    assert sorted(m["to"] for m in outbox) == ["ceo@example.com", "cs@example.com", "md@example.com"]  # 검토 필요 주: 경영진 포함
    assert "조치 담당 상품·물류" in outbox[0]["html"] and "/issues" in outbox[0]["html"]  # 담당 부서에 조치 입력 안내
    assert len(client.get(f"/api/reports/{r48}/deliveries", headers=lead_h).json()["items"]) == 3
    status = {g["recipient_group"]: (g["read_count"], g["total"]) for g in client.get(f"/api/reports/{r48}/reads", headers=lead_h).json()["groups"]}
    assert status == {"cs": (0, 1), "ops": (0, 1), "exec": (0, 1)}

    # 4) 수신자가 링크로 들어와 로그인 → 보고서가 열리고 읽음이 기록된다
    link = next(m for m in outbox if m["to"] == "md@example.com")["html"]
    assert f"/view/{r48}" in link  # 수신자 링크는 열람 전용 화면(예전 /reports/{id} 링크는 화면이 넘긴다)
    assert client.get(f"/api/reports/{r48}", headers=headers["md"]).status_code == 200
    assert client.post(f"/api/reports/{r48}/reads", headers=headers["md"]).status_code == 201
    status = {g["recipient_group"]: (g["read_count"], g["total"]) for g in client.get(f"/api/reports/{r48}/reads", headers=lead_h).json()["groups"]}
    assert status["ops"] == (1, 1) and status["cs"] == (0, 1)

    # 5) 담당 부서가 이슈를 '조치 중' → '해결'로 바꾼다. 팀장이 되돌린다
    mine = client.get("/api/issues", headers=headers["md"]).json()["items"]
    assert len(mine) == 2 and client.get("/api/issues", headers=headers["cs"]).json()["items"] == []
    issue_id = next(i["id"] for i in mine if i["rule"] == "R2")
    assert client.patch(f"/api/issues/{issue_id}", json={"status": "IN_PROGRESS", "action_note": "제조사에 확인 요청"}, headers=headers["md"]).status_code == 200
    assert client.patch(f"/api/issues/{issue_id}", json={"status": "RESOLVED", "action_result": "해당 생산분 교환"}, headers=headers["md"]).status_code == 200
    assert client.patch(f"/api/issues/{issue_id}", json={"status": "IN_PROGRESS"}, headers=headers["cs"]).status_code == 403  # 다른 부서
    back = client.patch(f"/api/issues/{issue_id}", json={"status": "IN_PROGRESS", "note": "교환 수량을 적어 주세요"}, headers=lead_h)
    assert back.status_code == 200 and back.json()["status"] == "IN_PROGRESS"

    # 6) 팀장이 수신자 계정을 비활성화 → 로그인은 되지만 게시판이 열리지 않고, 재전달·재알림 대상에서 빠진다
    cs_id = db.execute(text("SELECT id FROM users WHERE email = 'cs@example.com'")).scalar_one()
    assert client.patch(f"/api/admin/users/{cs_id}/status", json={"status": "DISABLED"}, headers=lead_h).status_code == 200
    res, cs_h = _login(client, "cs@example.com")
    assert res.status_code == 200 and client.get("/api/reports", headers=cs_h).status_code == 403
    outbox.clear()
    assert client.post(f"/api/reports/{r48}/remind", headers=lead_h).json() == {"queued": 1}  # 미열람 중 경영진만
    assert [m["to"] for m in outbox] == ["ceo@example.com"]
    assert client.post(f"/api/reports/{r48}/deliveries", headers=lead_h).json() == {"queued": 0}

    # 7) 사용자가 탈퇴(비밀번호 입력) → 같은 계정으로 로그인되지 않는다
    assert client.request("DELETE", "/api/auth/me", json={"password": "틀린-비밀번호-1"}, headers=headers["ceo"]).status_code == 400
    assert client.request("DELETE", "/api/auth/me", json={"password": PW}, headers=headers["ceo"]).status_code == 200
    assert _login(client, "ceo@example.com")[0].status_code == 401
    assert client.get("/api/reports", headers=headers["ceo"]).status_code == 401  # 기존 토큰도 차단
    assert db.execute(text("SELECT active FROM recipients WHERE email = 'ceo@example.com'")).scalar_one() is False

    # V-5: 판정된 이슈는 모두 상태가 기록돼 있고, 읽음 기록이 남아 있다
    assert db.execute(text("SELECT count(*) FROM issues WHERE status IS NULL OR updated_at IS NULL")).scalar_one() == 0
    assert db.execute(text("SELECT count(*) FROM report_reads")).scalar_one() == 1
    assert lead.id


def test_generation_time_for_800_rows_is_far_below_5_minutes(client, db, monkeypatch):
    """V-3 참고값: 주 1개 파일(806건)의 업로드부터 초안 완성까지(LLM 제외) 걸리는 시간. 실제 LLM 시간은 별도로 잰다."""
    import time

    from tests.helpers import auth, make_user

    monkeypatch.setattr(get_settings(), "llm_provider_order", "mock")
    user = make_user(db, "up@example.com", "uploader")
    started = time.perf_counter()
    upload_id = client.post("/api/uploads", files={"file": ("W48.csv", (DATA / "W48.csv").read_bytes())}, headers=auth(user)).json()["id"]
    client.post("/api/reports", json={"upload_id": upload_id}, headers=auth(user))
    elapsed = time.perf_counter() - started
    assert db.execute(text("SELECT status FROM reports")).scalar_one() == "PENDING_APPROVAL"
    assert elapsed < 30, f"{elapsed:.1f}초"
