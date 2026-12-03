"""1차 배포 조건(2026-12-03 인프라 답변): 도메인 없이 APP_BASE_URL=http://<고정 IP>로 배포해도
세션 쿠키·Origin 검사·메일 링크가 동작하는지 확인한다. 주소는 문서용 예시 IP(203.0.113.0/24)."""

import pytest

from app.core.config import get_settings
from app.services import delivery
from tests.conftest import TEST_PASSWORD
from tests.helpers import make_user

BASE = "http://203.0.113.10"


@pytest.fixture(autouse=True)
def _http_ip(monkeypatch):
    monkeypatch.setattr(get_settings(), "app_base_url", BASE)


def _login(client):
    return client.post("/api/auth/login", json={"email": "up@example.com", "password": TEST_PASSWORD})


def test_session_cookie_without_secure_and_restore_works(client, db):
    make_user(db, "up@example.com", "uploader")
    header = _login(client).headers["set-cookie"]
    assert "Secure" not in header  # http라 Secure를 붙이지 않는다(붙이면 브라우저가 쿠키를 버린다)
    assert "HttpOnly" in header and "SameSite=strict" in header
    assert client.post("/api/auth/session", headers={"Origin": BASE}).status_code == 200


def test_origin_must_match_ip_and_scheme(client, db):
    make_user(db, "up@example.com", "uploader")
    _login(client)
    for origin in ("https://203.0.113.10", "http://203.0.113.11", "http://203.0.113.10:8080"):
        assert client.post("/api/auth/session", headers={"Origin": origin}).status_code == 403


def test_default_port_written_in_base_url_breaks_origin_check(client, db, monkeypatch):
    """브라우저는 Origin에 기본 포트(:80)를 적지 않는다. APP_BASE_URL에 :80을 적으면 새로고침 로그인이 403이 된다.
    그래서 APP_BASE_URL은 'http://<고정 IP>'처럼 포트 없이 적는다(docs/contract.md 4절)."""
    monkeypatch.setattr(get_settings(), "app_base_url", BASE + ":80")
    make_user(db, "up@example.com", "uploader")
    _login(client)
    assert client.post("/api/auth/session", headers={"Origin": BASE}).status_code == 403


def test_mail_links_use_http_ip(monkeypatch):
    assert delivery.view_link(7) == f"{BASE}/view/7"
    monkeypatch.setattr(get_settings(), "app_base_url", BASE + "/")  # 끝에 / 가 있어도 같은 주소
    assert delivery.view_link(7) == f"{BASE}/view/7"


def test_google_login_is_off_without_client_settings(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "google_client_id", "")
    monkeypatch.setattr(get_settings(), "google_client_secret", "")
    assert client.get("/api/auth/providers").json() == {"google": False}
