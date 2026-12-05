"""음성 툴이 플랫폼을 부르는 통로.

로그인한 사용자의 세션 쿠키를 그대로 실어 **같은 프로세스 안의 계약 API**(docs/03_api_contract.md)를 부른다(ASGI, 네트워크 없음).
그래서 음성으로 한 일과 화면을 눌러 한 일이 같은 라우터 → 같은 서비스 함수 → 같은 권한·한도·알레르기 검사를 탄다.
음성 쪽이 역할·금액·한도·상태를 정하지 않는다. 브라우저가 올린 주문·설정을 받아 주는 통로는 없다.

(계약 18절은 "서비스 함수를 직접 부른다"이지만 3절에 도메인 서비스 함수 이름이 정해지지 않아, 이름이 확정된 HTTP 계약을 같은 프로세스 안에서
 부르는 방식으로 했다. change_requests.md 에 적었다.)

- 계약에는 있지만 아직 구현되지 않은 주소(다른 담당이 개발 중)는 부르지 않고 `backend_unavailable` 로 돌려준다.
- 응답을 못 받으면(예외) 역시 `backend_unavailable`. 세션에 예외를 던지지 않는다.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Protocol

from starlette.routing import Match

log = logging.getLogger("bapmajung.voice")
SKIP_ROUTES = ("api_not_found", "web")


@dataclass
class ApiResult:
    status: int
    body: Any = None
    missing: bool = False              # 계약 주소가 아직 서버에 없음

    @property
    def ok(self) -> bool:
        return 200 <= self.status < 300

    @property
    def error_code(self) -> str | None:
        if self.missing:
            return "backend_unavailable"
        if self.ok:
            return None
        if isinstance(self.body, dict) and isinstance(self.body.get("error"), dict):
            return self.body["error"].get("code")
        return "backend_unavailable" if self.status >= 500 else "error"

    @property
    def error_message(self) -> str | None:
        if isinstance(self.body, dict) and isinstance(self.body.get("error"), dict):
            return self.body["error"].get("message")
        return None


class Platform(Protocol):
    async def request(self, method: str, path: str, *, params: dict | None = None, json: Any = None,
                      idempotency_key: str | None = None) -> ApiResult: ...


def route_exists(app, method: str, path: str) -> bool:
    """이 앱에 (method, path) 를 처리하는 라우트가 있는지. 없는 /api 주소를 잡는 api_not_found 와 정적 파일은 빼고 본다."""
    scope = {"type": "http", "path": path, "root_path": "", "method": method.upper()}
    for route in getattr(app, "routes", []):
        if getattr(route, "name", "") in SKIP_ROUTES:
            continue
        try:
            match, _ = route.matches(scope)
        except Exception:
            continue
        if match == Match.FULL:
            return True
    return False


@dataclass
class InProcessPlatform:
    """사용자 1명의 세션으로 같은 앱의 API 를 부른다."""
    app: Any
    cookie_name: str
    token: str
    slot: str | None = None
    calls: list = field(default_factory=list)     # (method, path, status) — 테스트·기록용(본문은 남기지 않는다)

    async def request(self, method, path, *, params=None, json=None, idempotency_key=None) -> ApiResult:
        import httpx

        if not route_exists(self.app, method, path):
            self.calls.append((method, path, "missing"))
            return ApiResult(404, None, missing=True)
        headers = {"cookie": f"{self.cookie_name}={self.token}", "user-agent": "bapmajung-voice"}
        if self.slot:
            headers["x-bm-slot"] = self.slot
        if idempotency_key:
            headers["idempotency-key"] = idempotency_key
        try:
            transport = httpx.ASGITransport(app=self.app)
            async with httpx.AsyncClient(transport=transport, base_url="http://voice.internal") as client:
                r = await client.request(method, path, params=params, json=json, headers=headers)
        except Exception as exc:
            log.error("음성 → API 호출 실패: %s %s (%s)", method, path, type(exc).__name__)
            self.calls.append((method, path, "error"))
            return ApiResult(503, None, missing=False)
        self.calls.append((method, path, r.status_code))
        try:
            body = r.json()
        except ValueError:
            body = None
        return ApiResult(r.status_code, body)

    async def create_order(self, *, for_user_id: int | None, idempotency_key: str) -> ApiResult:
        """주문 만들기. 주문 서비스(`app.services.orders.create`, via 인자 있음)가 있으면 그 함수를 이 사용자의 Actor 로 직접 불러
        via='voice' 로 남긴다(화면의 POST /api/orders 와 같은 함수). 없으면 계약 HTTP 경로로."""
        from starlette.concurrency import run_in_threadpool

        fn = _service("orders", "create")
        if fn is None or "via" not in getattr(fn, "__code__", type("x", (), {"co_varnames": ()})).co_varnames:
            return await self.request("POST", "/api/orders", json={"confirm": True, **({"for_user_id": for_user_id} if for_user_id else {})},
                                      idempotency_key=idempotency_key)
        st = self.app.state.settings

        def work() -> ApiResult:
            from ..core import db, deps, errors
            conn = db.connect(st.db_path)
            try:
                actor = deps.load_actor(conn, st, self.token)
                if not actor:
                    return ApiResult(401, errors.session_expired().body())
                status, body = fn(conn, actor, idem_key=idempotency_key, for_user_id=for_user_id, confirm=True,
                                  acknowledge_unknown_allergy=False, via="voice")
                return ApiResult(status, body)
            except errors.ApiError as exc:
                return ApiResult(exc.status, exc.body())
            except Exception as exc:
                log.error("음성 → 주문 서비스 실패: %s", type(exc).__name__)
                return ApiResult(503, None)
            finally:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                conn.close()

        res = await run_in_threadpool(work)
        self.calls.append(("SERVICE", "orders.create", res.status))
        return res


def _service(module: str, name: str):
    """다른 도메인 서비스 함수(있으면). 없으면 None — 통합 전에는 HTTP 경로를 쓴다."""
    import importlib
    full = __package__.rsplit(".", 1)[0] + ".services." + module
    try:
        mod = importlib.import_module(full)
    except ModuleNotFoundError as exc:
        if exc.name != full:
            raise
        return None
    return getattr(mod, name, None)
