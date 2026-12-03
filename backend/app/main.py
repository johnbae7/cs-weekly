"""FastAPI 앱 진입점.

- 업무 API는 settings.api_prefix(/api) 아래에 등록
- /health, /health/ready, /metrics는 접두사 없이 등록 (프로브·Prometheus가 파드에 직접 접근)
- AD-2: 기준 시간을 넘긴 GENERATING을 주기적으로 GENERATION_FAILED로 (시작할 때 전부 바꾸지 않음)
"""

import asyncio
import logging
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request

from app.core import database
from app.core.config import check_required_secrets, get_settings
from app.core.errors import install_error_handlers
from app.core.metrics import HTTP_ERRORS, HTTP_LATENCY, HTTP_REQUESTS, SKIP_PATHS
from app.core.rate_limit import client_ip
from app.routers import (
    admin_users,
    auth,
    deliveries,
    health,
    issues,
    period_compare,
    recipients,
    reports,
    trends,
    uploads,
)
from app.services import generation, security_log

# 앱의 INFO 로그(게시 결과, LLM 사용량 등)를 표준 출력으로 내보낸다(docs/contract.md: 로그는 표준 출력). 내용·개인정보는 남기지 않는다
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logger = logging.getLogger(__name__)


async def _sweep_loop() -> None:
    """끊긴 보고서 정리(AD-2, E-3): 기준 시간을 넘긴 GENERATING만 주기적으로 실패 처리한다.

    서버가 여러 개 떠 있어도 안전하다(조건부 UPDATE). 시작할 때 전부 실패 처리하지 않는다.
    """
    interval = max(5, get_settings().generation_sweep_seconds)
    while True:
        try:
            if database.get_engine() is not None:
                with database.SessionLocal() as db:
                    swept = await asyncio.to_thread(generation.sweep_stale, db)
                if swept:
                    logger.warning("끊긴 보고서 %s건을 생성 실패로 바꿈", swept)
        except Exception:
            logger.exception("끊긴 보고서 정리 실패")
        await asyncio.sleep(interval)


@asynccontextmanager
async def lifespan(app: FastAPI):
    check_required_secrets(get_settings())  # 비밀값 누락 시 시작 실패
    sweeper = asyncio.create_task(_sweep_loop())
    yield
    sweeper.cancel()


settings = get_settings()

_docs = settings.api_docs_enabled  # 운영에서는 닫는다 (T-27)
app = FastAPI(
    title="CS처리 위클리 API",
    version="0.1.0",
    lifespan=lifespan,
    docs_url="/docs" if _docs else None,
    redoc_url="/redoc" if _docs else None,
    openapi_url="/openapi.json" if _docs else None,
)

install_error_handlers(app)

app.include_router(health.router)
for module in (auth, admin_users, uploads, reports, deliveries, recipients, issues, trends, period_compare):
    app.include_router(module.router, prefix=settings.api_prefix)


# 보안 응답 헤더. API 응답(JSON)은 브라우저가 문서로 해석·저장·삽입하지 못하게 한다.
# Swagger 화면(/docs, /redoc)은 외부 스크립트를 쓰므로 CSP를 붙이지 않는다.
# HTTPS 강제(HSTS)는 TLS를 끝내는 Ingress에서 붙인다(Q-9).
_DOC_PATHS = ("/docs", "/redoc", "/openapi.json")
_SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
}


@app.middleware("http")
async def security_headers(request: Request, call_next):
    security_log.current_ip.set(client_ip(request))  # 보안 기록에 접속 IP를 남긴다(0009)
    response = await call_next(request)
    for name, value in _SECURITY_HEADERS.items():
        response.headers.setdefault(name, value)
    path = request.url.path
    if not path.startswith(_DOC_PATHS):
        response.headers.setdefault("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
    if path.startswith(settings.api_prefix + "/"):
        response.headers.setdefault("Cache-Control", "no-store")  # 토큰·개인정보가 캐시에 남지 않게
    return response


def _route_template(request: Request) -> str:
    """지표의 route 라벨: 실제 주소가 아니라 경로 틀(/api/reports/{report_id}).

    라우터를 접두사와 함께 등록하면 route.path에 접두사가 빠질 수 있어, 요청 경로에서 경로 변수 값만
    이름으로 바꿔 만든다. 맞는 경로가 없으면 "unmatched"(임의 주소가 라벨로 쌓이지 않게).
    """
    if request.scope.get("route") is None:
        return "unmatched"
    segments = request.url.path.split("/")
    for name, value in request.path_params.items():
        for i, segment in enumerate(segments):
            if segment == str(value):
                segments[i] = "{" + name + "}"
                break
    return "/".join(segments)


@app.middleware("http")
async def record_metrics(request: Request, call_next):
    """요청 수·응답 시간·오류 수 기록 (docs/contract.md 5절)."""
    if request.url.path in SKIP_PATHS:
        return await call_next(request)
    start = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        route = _route_template(request)
        HTTP_REQUESTS.labels(request.method, route, "500").inc()
        HTTP_ERRORS.labels(request.method, route).inc()
        HTTP_LATENCY.labels(request.method, route).observe(time.perf_counter() - start)
        raise
    route = _route_template(request)
    HTTP_REQUESTS.labels(request.method, route, str(response.status_code)).inc()
    HTTP_LATENCY.labels(request.method, route).observe(time.perf_counter() - start)
    if response.status_code >= 500:
        HTTP_ERRORS.labels(request.method, route).inc()
    return response
