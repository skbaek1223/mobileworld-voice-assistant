"""밥마중 플랫폼(v6) 서버 진입점. 소유: backend-engineer.

    uvicorn app.main:app --app-dir backend --port 8610 --workers 1      (scripts/run_dev.sh 참고)

- 앱 1개, 워커 1개(SQLite 쓰기를 한 프로세스에서만 — D11).
- `app/routers/` 의 모듈을 훑어 `router` 를 자동 등록한다. 도메인 담당은 이 파일을 고치지 않는다.
- `web/` 를 정적으로 서빙한다(/, /app/, /senior/, /child/, /guardian/, /merchant/, /admin/, /shared/).
"""
from __future__ import annotations

import importlib
import logging
import pkgutil
import sys
from contextlib import asynccontextmanager
from logging.handlers import TimedRotatingFileHandler
from urllib.parse import urlparse

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.routing import Match

from .core import audit, db, errors, jobs
from .core.config import VERSION, Settings, load_settings

log = logging.getLogger("bapmajung")
UNSAFE = ("POST", "PUT", "PATCH", "DELETE")
CSRF_EXEMPT_PREFIXES = ("/api/webhooks/",)      # PG 서버가 부르는 주소(서명으로 검증한다)


def _setup_logging(st: Settings) -> None:
    root = logging.getLogger("bapmajung")
    root.setLevel(logging.INFO)
    if not any(isinstance(f, audit.MaskingFilter) for f in root.filters):
        root.addFilter(audit.MaskingFilter())
    if st.env != "test" and not any(isinstance(h, TimedRotatingFileHandler) for h in root.handlers):
        st.log_dir.mkdir(parents=True, exist_ok=True)
        h = TimedRotatingFileHandler(st.log_dir / "app.log", when="midnight", backupCount=7, encoding="utf-8")   # 날짜별 7일 보관
        h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
        h.addFilter(audit.MaskingFilter())
        root.addHandler(h)
    for name in ("uvicorn.access", "uvicorn.error"):
        lg = logging.getLogger(name)
        if not any(isinstance(f, audit.MaskingFilter) for f in lg.filters):
            lg.addFilter(audit.MaskingFilter())


def _include_routers(app: FastAPI, strict: bool) -> None:
    """app.routers 아래 모듈을 이름 순서로 import 해서 `router` 를 등록한다.
    개발·테스트에서는 한 모듈이 깨져도 나머지는 뜬다(여럿이 동시에 작업하므로). 깨진 모듈은 /api/meta 의 routers_failed 에 보인다."""
    from . import routers as pkg
    app.state.routers_loaded, app.state.routers_failed = [], {}
    for info in sorted(pkgutil.iter_modules(pkg.__path__), key=lambda i: i.name):
        if info.name.startswith("_"):
            continue
        try:
            mod = importlib.import_module(f"{pkg.__name__}.{info.name}")
            r = getattr(mod, "router", None)
            if r is not None:
                app.include_router(r)
                app.state.routers_loaded.append(info.name)
        except Exception as exc:
            if strict:
                raise
            app.state.routers_failed[info.name] = type(exc).__name__
            log.error("라우터 모듈을 불러오지 못했습니다: %s (%s: %s)", info.name, type(exc).__name__, exc)
    # 음성 모듈(음성팀 소유)은 app/voice/__init__.py 에 `router` 가 있으면 등록한다(/ws/voice 등)
    try:
        voice = importlib.import_module(f"{__package__}.voice")
        if getattr(voice, "router", None) is not None:
            app.include_router(voice.router)
            app.state.routers_loaded.append("voice")
    except ModuleNotFoundError as exc:
        if exc.name != f"{__package__}.voice":
            if strict:
                raise
            app.state.routers_failed["voice"] = type(exc).__name__
    except Exception as exc:
        if strict:
            raise
        app.state.routers_failed["voice"] = type(exc).__name__
        log.error("음성 모듈을 불러오지 못했습니다: %s", type(exc).__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    st = settings or load_settings()
    _setup_logging(st)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        conn = db.connect(st.db_path)
        try:
            applied = db.migrate(conn)
            if applied:
                log.info("스키마 적용: %s", ", ".join(applied))
            from . import seed
            seed.bootstrap(conn, st)
        finally:
            conn.close()
        if st.env != "test" and st.extra.get("jobs", True):
            jobs.start(app)
        yield
        jobs.stop()

    app = FastAPI(title="밥마중 플랫폼 API", version=VERSION, lifespan=lifespan,
                  docs_url=None if st.env == "prod" else "/api/docs", redoc_url=None,
                  openapi_url=None if st.env == "prod" else "/api/openapi.json")
    app.state.settings = st
    errors.install(app)

    @app.middleware("http")
    async def guard(request: Request, call_next):
        path = request.url.path
        # 다른 사이트가 사용자의 쿠키로 요청을 보내는 것(CSRF)을 막는다: 브라우저가 보낸 Origin 이 우리 주소가 아니면 거절.
        if request.method in UNSAFE and path.startswith("/api/") and not path.startswith(CSRF_EXEMPT_PREFIXES):
            origin = request.headers.get("origin")
            if origin and origin != "null":
                host = request.headers.get("host", "")
                if urlparse(origin).netloc != host and origin.rstrip("/") not in st.allowed_origins:
                    return JSONResponse({"error": {"code": "csrf_origin", "message": "다른 사이트에서 보낸 요청은 받을 수 없어요"}}, status_code=403)
            elif origin == "null":
                return JSONResponse({"error": {"code": "csrf_origin", "message": "다른 사이트에서 보낸 요청은 받을 수 없어요"}}, status_code=403)
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        if path.startswith("/api/") or path == "/healthz":
            response.headers.setdefault("Cache-Control", "no-store")
        return response

    _include_routers(app, strict=(st.env == "prod"))

    @app.api_route("/api/{rest:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"], include_in_schema=False)
    def api_not_found(rest: str, request: Request):
        """없는 API 주소는 정적 파일로 넘기지 않고 JSON 404 로 답한다(구현 전 도메인에 가짜 응답을 주지 않는다).
        주소는 있는데 방식(GET/POST…)만 다르면 405."""
        for route in request.app.router.routes:
            if getattr(route, "name", "") in ("api_not_found", "web"):
                continue
            if route.matches(request.scope)[0] == Match.PARTIAL:
                raise errors.ApiError(405, "method_not_allowed", "이 주소는 이 방식으로 부를 수 없어요")
        raise errors.ApiError(404, "not_found", "없는 주소예요")

    # 화면(정적 파일). web/ 이 아직 없어도 서버는 뜬다(요청 때 찾는다).
    app.mount("/", StaticFiles(directory=str(st.web_dir), html=True, check_dir=False), name="web")
    return app


def __getattr__(name: str):
    """`uvicorn app.main:app` 일 때만 앱을 만든다(테스트는 create_app(settings) 을 직접 부른다)."""
    if name == "app":
        this = sys.modules[__name__]
        this.app = create_app()
        return this.app
    raise AttributeError(name)
