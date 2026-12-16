import inspect

from fastapi.testclient import TestClient

from app.main import app
from app.routers import health as health_router

client = TestClient(app)


def test_health_is_ok_without_db():
    res = client.get("/health")
    assert res.status_code == 200
    assert res.json()["status"] == "ok"


def test_ready_is_503_without_db(monkeypatch):
    monkeypatch.setattr("app.routers.health.db_is_ready", lambda: False)
    res = client.get("/health/ready")
    assert res.status_code == 503


def test_ready_is_200_with_db(monkeypatch):
    monkeypatch.setattr("app.routers.health.db_is_ready", lambda: True)
    res = client.get("/health/ready")
    assert res.status_code == 200


def test_metrics_exposed_without_prefix():
    res = client.get("/metrics")
    assert res.status_code == 200


def test_health_and_metrics_are_async():
    """DB 연결 대기로 스레드 풀이 차도 응답하도록 이벤트 루프에서 실행 (이슈 #16)."""
    assert inspect.iscoroutinefunction(health_router.health)
    assert inspect.iscoroutinefunction(health_router.metrics)


def test_health_ready_is_sync():
    """DB를 확인하므로 async로 바꾸면 이벤트 루프 전체가 막힘 (이슈 #16)."""
    assert not inspect.iscoroutinefunction(health_router.health_ready)
