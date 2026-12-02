"""오류 응답 형식 한 곳 (잠정, 협의 3): {"code": "...", "message": "..."}

형식이 바뀌면 이 파일만 고친다. 프론트는 api/client.js 한 곳에서 읽는다.
"""

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger(__name__)


class AppError(Exception):
    def __init__(self, status_code: int, code: str, message: str, extra: dict | None = None):
        self.status_code = status_code
        self.code = code
        self.message = message
        self.extra = extra or {}


_DEFAULT_CODES = {401: "UNAUTHORIZED", 403: "FORBIDDEN", 404: "NOT_FOUND", 405: "METHOD_NOT_ALLOWED", 409: "CONFLICT"}


_DEFAULT_MESSAGES = {
    401: "로그인이 필요합니다.",
    403: "이 작업을 할 권한이 없습니다.",
    404: "요청한 주소를 찾을 수 없습니다.",
    405: "허용되지 않은 요청 방식입니다.",
    409: "지금 상태에서는 할 수 없는 작업입니다.",
}


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(_: Request, exc: AppError):
        headers = {"WWW-Authenticate": "Bearer"} if exc.status_code == 401 else None
        body = {"code": exc.code, "message": exc.message, **exc.extra}
        return JSONResponse(body, status_code=exc.status_code, headers=headers)

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(_: Request, exc: StarletteHTTPException):
        # 프레임워크의 영어 문구("Not Found" 등)를 그대로 내보내지 않는다(2026-12-03 오류 문구 점검)
        code = _DEFAULT_CODES.get(exc.status_code, "ERROR")
        message = _DEFAULT_MESSAGES.get(exc.status_code, "요청을 처리할 수 없습니다.")
        return JSONResponse({"code": code, "message": message}, status_code=exc.status_code)

    @app.exception_handler(Exception)
    async def _unexpected(_: Request, exc: Exception):
        # 오류 내용(스택, SQL, 연결 문자열)은 응답에 싣지 않는다. 서버 로그에만 남는다
        logger.exception("처리하지 못한 오류", exc_info=exc)
        return JSONResponse(
            {"code": "INTERNAL_ERROR", "message": "서버에서 오류가 발생했습니다. 잠시 뒤 다시 시도하십시오."}, status_code=500
        )

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_: Request, exc: RequestValidationError):
        # 입력값(비밀번호 등)이 응답에 되돌아가지 않게 위치와 사유만 낸다
        errors = [
            {"field": ".".join(str(p) for p in e["loc"] if p != "body"), "reason": e["msg"]} for e in exc.errors()
        ]
        return JSONResponse(
            {"code": "VALIDATION_ERROR", "message": "입력 형식이 올바르지 않습니다.", "errors": errors},
            status_code=400,
        )
