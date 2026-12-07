"""10단계: 운영 (docs/prd.md 8.6, 12.1 운영). 상태 확인, 지표, 오류 형식, 설정값."""

import re
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core.config import Settings
from tests.helpers import auth, events, make_user

ROOT = Path(__file__).resolve().parents[2]


def _metric(client, prefix):
    for line in client.get("/metrics").text.splitlines():
        if line.startswith(prefix):
            return float(line.split()[-1])
    return 0.0


def test_health_does_not_touch_db_but_ready_does(client, monkeypatch):
    """/health는 DB가 꺼져도 200, /health/ready는 503. 오류 상세를 내보내지 않는다."""
    from app.core import database

    monkeypatch.setattr(database, "_engine", None)
    monkeypatch.setattr(database.get_settings(), "database_url", "postgresql+psycopg://nobody:wrong@127.0.0.1:1/none")
    assert client.get("/health").json() == {"status": "ok"}
    ready = client.get("/health/ready")
    assert ready.status_code == 503 and ready.json() == {"status": "not_ready", "db": "unavailable"}
    assert "127.0.0.1" not in ready.text and "nobody" not in ready.text


def test_route_label_is_a_template_not_the_real_path(client, db):
    user = make_user(db, "r@example.com", "reviewer")
    client.get("/api/reports/12345", headers=auth(user))
    body = client.get("/metrics").text
    assert 'route="/api/reports/{report_id}",status="404"' in body
    # 실제 주소가 라벨에 들어가면 라벨 종류가 끝없이 늘어난다. route 라벨만 본다: 본문 전체에서 '12345'를 찾으면
    # 지표의 생성 시각(_created 1.796619170123456e+09 같은 값)에 우연히 걸려 가끔 실패한다(2026-12-07)
    routes = re.findall(r'route="([^"]*)"', body)
    assert routes and not any("12345" in route for route in routes)
    for skipped in ('route="/health"', 'route="/health/ready"', 'route="/metrics"'):
        assert skipped not in body


def test_every_denial_writes_one_event_and_one_metric(client, db):
    uploader = make_user(db, "u@example.com", "uploader")
    calls = [
        ("get", "/api/admin/users", "user_list"),
        ("get", "/api/issues", "issue_list"),
        ("get", "/api/recipients", "recipients_read"),
        ("post", "/api/reports/1/remind", "remind"),
    ]
    for method, path, action in calls:
        before = _metric(client, f'cs_security_events_total{{action="{action}",result="blocked"}}')
        assert getattr(client, method)(path, headers=auth(uploader)).status_code == 403
        assert _metric(client, f'cs_security_events_total{{action="{action}",result="blocked"}}') == before + 1
    blocked = [e for e in events(db) if e["result"] == "blocked"]
    assert [e["action"] for e in blocked] == [c[2] for c in calls]
    assert all(e["user_id"] == uploader.id and e["reason"] == "role" for e in blocked)


def test_unexpected_error_is_500_without_details(db, app_engine, monkeypatch):
    """처리하지 못한 오류도 {code, message} 형식이고, 내부 내용이 응답에 나가지 않는다."""
    from app.core import database
    from app.main import app
    from app.services import accounts

    def boom(*args, **kwargs):
        raise RuntimeError("비밀 내용: postgresql://user:pw@host/db")

    monkeypatch.setattr(accounts, "login", boom)
    monkeypatch.setattr(database, "_engine", app_engine)
    database.SessionLocal.configure(bind=app_engine)
    with TestClient(app, raise_server_exceptions=False) as client:
        before = _metric(client, 'cs_http_errors_total{method="POST",route="/api/auth/login"}')
        res = client.post("/api/auth/login", json={"email": "a@example.com", "password": "whatever-12"})
        assert res.status_code == 500
        assert res.json() == {"code": "INTERNAL_ERROR", "message": "서버에서 오류가 발생했습니다. 잠시 뒤 다시 시도하십시오."}
        assert "비밀" not in res.text and "postgresql" not in res.text
        assert _metric(client, 'cs_http_errors_total{method="POST",route="/api/auth/login"}') == before + 1


def test_security_events_never_hold_secrets(client, db):
    """보안 이벤트에는 식별자와 정해진 사유만 남는다(이메일·토큰·비밀번호·문의 원문 없음)."""
    user = make_user(db, "leak.check@example.com", "uploader", name="홍길동")
    token = auth(user)["Authorization"].split()[1]
    client.post("/api/auth/login", json={"email": "leak.check@example.com", "password": "wrong-password-9"})
    client.get("/api/admin/users", headers=auth(user))
    client.get("/api/admin/users", headers={"Authorization": "Bearer broken.token.value"})
    rows = db.execute(text("SELECT coalesce(action,'') || ' ' || coalesce(target,'') || ' ' || coalesce(reason,'') FROM security_events")).scalars().all()
    dump = " ".join(rows)
    assert len(rows) >= 3
    for secret in ("leak.check@example.com", "홍길동", "wrong-password-9", token, "broken.token.value"):
        assert secret not in dump


def test_env_example_lists_every_setting():
    """설정값을 추가하면 .env.example에도 이름을 적는다(값은 비워 둔다)."""
    example = (ROOT / ".env.example").read_text(encoding="utf-8")
    names = set(re.findall(r"^([A-Z][A-Z0-9_]*)=", example, flags=re.MULTILINE))
    fields = {name.upper() for name in Settings.model_fields}
    assert fields - names == set(), f".env.example에 없는 설정: {sorted(fields - names)}"
    # 비밀값 자리에 실제 값처럼 보이는 것이 들어 있지 않다
    for key in ("JWT_SECRET", "ANTHROPIC_API_KEY", "GEMINI_API_KEY", "GROQ_API_KEY", "SMTP_PASSWORD", "SEED_PASSWORD"):
        assert re.search(rf"^{key}=\s*$", example, flags=re.MULTILINE), key


def test_openapi_lists_28_apis(client):
    """Swagger에 시트의 API 28개가 보인다. 그 밖에 Google 로그인용 4개, 참고용 비교 3개,
    인증 보완 3개(2단계 인증 확인·로그아웃·비밀번호 변경), 새로고침용 세션 되살리기 1개가 더 있다(docs/prd.md 부록 C)."""
    paths = client.get("/openapi.json").json()["paths"]
    operations = {(method.upper(), path) for path, item in paths.items() for method in item}
    extra = {
        op for op in operations
        if "/auth/google/" in op[1] or op[1].endswith("/auth/providers") or "/compare/" in op[1]
        or op[1].endswith(("/auth/login/verify", "/auth/logout", "/auth/password", "/role"))
        or op == ("DELETE", "/api/admin/users/{user_id}")
        or op[1].endswith(("/auth/password/forgot", "/auth/password/reset", "/auth/session"))
    }
    assert len(extra) == 15
    assert len(operations - extra) == 29, sorted(operations)  # API-11이 GET·PUT 두 개라 28개 API = 29개 동작
    summaries = [item[m].get("summary", "") for item in paths.values() for m in item]
    numbers = sorted({int(n) for s in summaries for n in re.findall(r"API-(\d+)", s)})
    assert numbers == [n for n in range(1, 29) if n not in (12, 13, 16)]  # 운영 3개는 요약에 번호를 적지 않았다


def test_framework_errors_use_korean_messages_without_internal_text(client):
    """없는 주소·허용되지 않은 방식에 프레임워크의 영어 문구(Not Found 등)를 그대로 내보내지 않는다."""
    missing = client.get("/api/no-such-path")
    assert missing.status_code == 404 and missing.json() == {"code": "NOT_FOUND", "message": "요청한 주소를 찾을 수 없습니다."}
    wrong = client.get("/api/auth/login")
    assert wrong.status_code == 405 and wrong.json()["message"] == "허용되지 않은 요청 방식입니다."
