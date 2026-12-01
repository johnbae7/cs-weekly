"""요청 횟수 제한 (위협 목록 T-05, T-20, T-23, T-35). 정해진 시간 창 안의 횟수를 메모리에서 센다.

- 프로세스 메모리에 둔다. Pod가 여러 개면 Pod마다 따로 센다(전체 한도는 Pod 수만큼 커진다).
  정확한 전체 한도가 필요하면 Ingress의 제한 기능이나 공용 저장소로 옮긴다(인프라와 협의).
- 한도가 0이면 그 제한을 끈다.
- 클라이언트 IP: Ingress가 붙이는 X-Forwarded-For의 마지막 값을 쓴다(앞쪽 값은 클라이언트가 꾸밀 수 있다).
  헤더가 없으면 연결 주소를 쓴다. Ingress 앞에 프록시가 더 있으면 이 규칙을 다시 맞춘다.
"""

import threading
import time

from fastapi import Request

from app.core.errors import AppError

_lock = threading.Lock()
_hits: dict[tuple[str, str], list[float]] = {}
_MAX_KEYS = 50_000  # 메모리 상한. 넘으면 오래된 기록부터 비운다


def reset() -> None:
    """시험용: 기록을 모두 지운다."""
    with _lock:
        _hits.clear()


def client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "")
    last = forwarded.split(",")[-1].strip()
    return last or (request.client.host if request.client else "unknown")


def allow(scope: str, key: str, limit: int, window_seconds: int) -> bool:
    """창 안의 횟수가 한도 미만이면 이번 요청을 세고 True. 한도에 닿았으면 False."""
    if limit <= 0 or window_seconds <= 0:
        return True
    now = time.monotonic()
    with _lock:
        if len(_hits) > _MAX_KEYS:
            for stale in [k for k, v in _hits.items() if not v or now - v[-1] > 3600]:
                del _hits[stale]
        recent = [t for t in _hits.get((scope, key), []) if now - t < window_seconds]
        if len(recent) >= limit:
            _hits[(scope, key)] = recent
            return False
        recent.append(now)
        _hits[(scope, key)] = recent
        return True


def blocked(scope: str, key: str, limit: int, window_seconds: int) -> bool:
    """세지 않고 보기만 한다: 창 안의 횟수가 이미 한도에 닿았는가."""
    if limit <= 0 or window_seconds <= 0:
        return False
    now = time.monotonic()
    with _lock:
        return len([t for t in _hits.get((scope, key), []) if now - t < window_seconds]) >= limit


def too_many(message: str = "요청이 너무 많습니다. 잠시 후 다시 시도해 주십시오.") -> AppError:
    return AppError(429, "TOO_MANY_REQUESTS", message)
