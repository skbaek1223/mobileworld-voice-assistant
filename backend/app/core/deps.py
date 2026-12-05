"""FastAPI 의존성: DB 연결, 로그인한 사용자(Actor), 역할 검사.

역할은 항상 서버가 세션에서 읽는다. 요청 본문·주소에 적힌 역할은 믿지 않는다.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta

from fastapi import Depends, Request

from . import clock, db, errors, security
from .config import SLOTS, Settings

COOKIE_BASE = "bm_sid"
TOUCH_EVERY_SEC = 60          # 세션의 마지막 사용 시각은 1분에 한 번만 고친다(쓰기 줄이기)


@dataclass
class Actor:
    user_id: int
    role: str
    display_name: str
    child_age_band: str | None
    managed: bool
    is_demo: bool
    session_id: int
    session_kind: str
    session_expires_at: str
    session_idle_expires_at: str

    @property
    def is_preschool(self) -> bool:
        return self.role == "child" and self.child_age_band == "preschool"


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_db(request: Request):
    conn = db.connect(request.app.state.settings.db_path)
    try:
        yield conn
    finally:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        conn.close()


def slot_of(request) -> str | None:
    s = (request.headers.get("x-bm-slot") or request.query_params.get("slot") or "").strip().lower()
    return s if s in SLOTS else None


def cookie_name(slot: str | None) -> str:
    return COOKIE_BASE + ("_" + slot if slot else "")


def client_ip(request) -> str:
    st: Settings = request.app.state.settings
    if st.trust_proxy_headers:
        # S-02: 클라이언트가 마음대로 적을 수 있는 X-Forwarded-For 앞쪽 값은 믿지 않는다.
        # Cloudflare 가 덮어쓰는 CF-Connecting-IP, 없으면 X-Forwarded-For 의 마지막 값(가장 가까운 프록시가 붙인 값)만 쓴다.
        h = request.headers.get("cf-connecting-ip") or (request.headers.get("x-forwarded-for") or "").split(",")[-1]
        if h.strip():
            return h.strip()
    return request.client.host if request.client else ""


def client_ip_key(request) -> str:
    return security.ip_key(request.app.state.settings.secret_key, client_ip(request))


def session_hours(st: Settings, kind: str, role: str) -> tuple[int, int]:
    """(안 쓰면 끝나는 시간, 무조건 끝나는 시간). D19: 어르신·아이 기기 30일(쓸 때마다 연장), 보호자·일반 14일, 음식점·운영자 12시간."""
    if kind == "device":
        return st.session_idle_hours_device, st.session_abs_hours_device
    if kind == "demo":
        return st.session_idle_hours_demo, st.session_abs_hours_demo
    h = st.session_hours_staff if role in ("merchant", "admin") else st.session_hours_password
    return h, h


def load_actor(conn, st: Settings, token: str | None) -> Actor | None:
    """쿠키 값으로 세션을 찾는다. 없거나 끝났으면 None. (웹소켓 쪽도 이 함수를 쓴다)"""
    if not token:
        return None
    r = conn.execute(
        """SELECT s.id AS sid, s.kind, s.last_seen_at, s.idle_expires_at, s.expires_at, s.revoked_at,
                  u.id AS uid, u.role, u.display_name, u.child_age_band, u.managed, u.is_demo, u.status
           FROM sessions s JOIN users u ON u.id = s.user_id WHERE s.token_hash = ?""",
        (security.token_hash(token),)).fetchone()
    if not r or r["revoked_at"] or r["status"] != "active":
        return None
    now = clock.now()
    now_s = clock.iso(now)
    if now_s >= r["expires_at"] or now_s >= r["idle_expires_at"]:
        return None
    idle = r["idle_expires_at"]
    if (now - clock.parse(r["last_seen_at"])).total_seconds() >= TOUCH_EVERY_SEC:
        idle_h, _ = session_hours(st, r["kind"], r["role"])
        idle = min(clock.iso(now + timedelta(hours=idle_h)), r["expires_at"])
        conn.execute("UPDATE sessions SET last_seen_at = ?, idle_expires_at = ? WHERE id = ?", (now_s, idle, r["sid"]))
    return Actor(user_id=r["uid"], role=r["role"], display_name=r["display_name"], child_age_band=r["child_age_band"],
                 managed=bool(r["managed"]), is_demo=bool(r["is_demo"]), session_id=r["sid"], session_kind=r["kind"],
                 session_expires_at=r["expires_at"], session_idle_expires_at=idle)


def optional_actor(request: Request, conn=Depends(get_db)) -> Actor | None:
    return load_actor(conn, request.app.state.settings, request.cookies.get(cookie_name(slot_of(request))))


def current_actor(request: Request, conn=Depends(get_db)) -> Actor:
    token = request.cookies.get(cookie_name(slot_of(request)))
    actor = load_actor(conn, request.app.state.settings, token)
    if not actor:
        raise errors.session_expired() if token else errors.not_authenticated()
    return actor


def require_roles(*roles: str):
    """예: actor: Actor = Depends(require_roles("guardian", "admin")). 역할이 다르면 403."""
    def dep(actor: Actor = Depends(current_actor)) -> Actor:
        if actor.role not in roles:
            raise errors.forbidden("forbidden_role", "이 계정으로는 할 수 없는 일이에요")
        return actor
    return dep
