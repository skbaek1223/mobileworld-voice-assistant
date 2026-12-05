"""상태 확인과 서비스 정보. 소유: backend-engineer."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from ..core import clock, deps
from ..core.config import VERSION

router = APIRouter(tags=["system"])


@router.get("/healthz")
def healthz(conn=Depends(deps.get_db)):
    """운영용 상태 확인: DB 에 SELECT 1 을 해 본다. DB 가 안 되면 500(공통 오류 모양)."""
    conn.execute("SELECT 1").fetchone()
    n = conn.execute("SELECT count(*) FROM schema_migrations").fetchone()[0]
    return {"ok": True, "service": "bapmajung", "version": VERSION, "db": "ok", "migrations": n, "time": clock.now_iso()}


@router.get("/api/meta")
def meta(request: Request):
    """화면이 처음에 읽는 서비스 정보(로그인 없이). 비밀값은 없다."""
    st = request.app.state.settings
    return {
        "service": "bapmajung", "version": VERSION, "server_time": clock.now_iso(),
        "test_mode": True,                              # 결제·배달은 항상 테스트(실결제·실배달 경로 없음)
        "test_notice": "테스트 서비스예요. 실제 결제나 배달은 되지 않아요.",
        "demo_login_enabled": st.demo_login,
        "poll_interval_ms": st.poll_interval_ms,
        "invite_code_digits": st.invite_digits,
        "password_min_len": st.password_min_len,
        "legal_versions": {"terms": st.terms_version, "privacy": st.privacy_version},
        "routers_failed": sorted(getattr(request.app.state, "routers_failed", {})),
    }
