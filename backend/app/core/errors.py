"""오류 응답을 한 모양으로: {"error": {"code": "...", "message": "화면에 보여도 되는 한국어", "fields": {...}}}"""
from __future__ import annotations

import logging
import uuid

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

log = logging.getLogger("bapmajung.error")


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, *, fields: dict | None = None,
                 headers: dict | None = None, extra: dict | None = None):
        super().__init__(code)
        self.status, self.code, self.message = status, code, message
        self.fields, self.headers, self.extra = fields, headers, extra

    def body(self) -> dict:
        e = {"code": self.code, "message": self.message}
        if self.fields:
            e["fields"] = self.fields
        if self.extra:
            e.update(self.extra)
        return {"error": e}


# 자주 쓰는 오류(문구를 한 곳에)
def bad_request(code="invalid_request", message="보낸 내용을 다시 확인해 주세요", fields=None):
    return ApiError(400, code, message, fields=fields)


def not_authenticated():
    return ApiError(401, "not_authenticated", "로그인이 필요해요")


def session_expired():
    return ApiError(401, "session_expired", "로그인한 지 오래되어 다시 로그인해야 해요")


def forbidden(code="forbidden", message="이 일은 할 수 없어요"):
    return ApiError(403, code, message)


def not_found(message="찾을 수 없어요"):
    return ApiError(404, "not_found", message)


def conflict(code, message):
    return ApiError(409, code, message)


def rate_limited(retry_after: int, message="여러 번 틀려서 잠시 쉬어야 해요. 조금 뒤에 다시 해 주세요"):
    return ApiError(429, "rate_limited", message, headers={"Retry-After": str(max(1, int(retry_after)))},
                    extra={"retry_after_sec": max(1, int(retry_after))})


_STATUS_TEXT = {
    400: ("invalid_request", "보낸 내용을 다시 확인해 주세요"),
    401: ("not_authenticated", "로그인이 필요해요"),
    403: ("forbidden", "이 일은 할 수 없어요"),
    404: ("not_found", "찾을 수 없어요"),
    405: ("method_not_allowed", "이 주소는 이 방식으로 부를 수 없어요"),
    413: ("too_large", "보낸 내용이 너무 커요"),
    422: ("invalid_request", "보낸 내용을 다시 확인해 주세요"),
}


def install(app) -> None:
    @app.exception_handler(ApiError)
    def _api_error(request: Request, exc: ApiError):
        return JSONResponse(exc.body(), status_code=exc.status, headers=exc.headers)

    @app.exception_handler(RequestValidationError)
    def _validation(request: Request, exc: RequestValidationError):
        fields, bad_json = {}, False
        for e in exc.errors():
            loc = [str(x) for x in e.get("loc", []) if x not in ("body", "query", "path")]
            if e.get("type") == "json_invalid":
                bad_json = True
            fields[".".join(loc) or "body"] = "값을 다시 확인해 주세요"
        if bad_json:
            return JSONResponse({"error": {"code": "invalid_json", "message": "보낸 내용을 읽을 수 없어요"}}, status_code=400)
        return JSONResponse({"error": {"code": "invalid_request", "message": "보낸 내용을 다시 확인해 주세요", "fields": fields}},
                            status_code=400)

    @app.exception_handler(StarletteHTTPException)
    def _http(request: Request, exc: StarletteHTTPException):
        code, msg = _STATUS_TEXT.get(exc.status_code, ("error", "요청을 처리하지 못했어요"))
        return JSONResponse({"error": {"code": code, "message": msg}}, status_code=exc.status_code,
                            headers=getattr(exc, "headers", None))

    @app.exception_handler(Exception)
    def _unexpected(request: Request, exc: Exception):
        rid = uuid.uuid4().hex[:12]
        from . import audit            # 순환 import 를 피하려고 여기서
        audit.record_error(request.app, rid, request.method, request.url.path, 500, exc)
        log.error("unexpected error rid=%s %s %s: %s", rid, request.method, request.url.path, type(exc).__name__)
        return JSONResponse({"error": {"code": "server_error", "message": "잠깐 문제가 생겼어요. 조금 뒤에 다시 해 주세요",
                                       "request_id": rid}}, status_code=500)
