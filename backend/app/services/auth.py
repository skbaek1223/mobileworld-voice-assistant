"""계정·세션: 가입, 로그인(시도 제한), 로그아웃, 비밀번호 변경, 내 정보. 소유: backend-engineer."""
from __future__ import annotations

import re
from datetime import timedelta

from ..core import audit, clock, errors, ratelimit, security
from ..core.config import HOME_PATHS, Settings
from ..core.db import tx
from ..core.deps import Actor, session_hours

LOGIN_ID_RE = re.compile(r"[a-z0-9]{4,20}")
SIGNUP_ROLES = ("general", "guardian", "senior")     # 아동은 보호자가 만든다. 음식점은 입점 신청, 운영자는 서버 설정으로만.
TEXT = {
    "name": "이름을 넣어 주세요",
    "id_format": "아이디는 영어 소문자와 숫자로 4~20자예요",
    "id_taken": "이미 있는 아이디예요. 다른 아이디를 넣어 주세요",
    "password": "비밀번호는 {n}자 이상이에요",
    "password_same_as_id": "아이디와 다른 비밀번호를 넣어 주세요",
    "role": "가입할 수 없는 종류예요",
    "agree": "약관과 개인정보 처리에 동의해야 가입할 수 있어요",
    "login_empty": "아이디와 비밀번호를 넣어 주세요",
    "login_failed": "아이디나 비밀번호가 맞지 않아요. 다시 확인해 주세요",
    "suspended": "지금은 쓸 수 없는 계정이에요. 고객 문의로 알려 주세요",
}


def norm_login_id(v) -> str:
    return str(v or "").strip().lower()[:64]


def public_user(u) -> dict:
    """응답에 넣는 사용자 모양(User). 비밀번호 해시 등은 절대 넣지 않는다."""
    return {"id": u["id"], "role": u["role"], "login_id": u["login_id"], "display_name": u["display_name"],
            "child_age_band": u["child_age_band"], "managed": bool(u["managed"]), "is_demo": bool(u["is_demo"]),
            "home_path": HOME_PATHS[u["role"]], "created_at": u["created_at"]}


def get_user(conn, user_id: int):
    return conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()


def device_label(user_agent: str | None) -> str:
    ua = (user_agent or "").lower()
    dev = "아이폰" if "iphone" in ua else "아이패드" if "ipad" in ua else "안드로이드" if "android" in ua else "컴퓨터"
    br = "삼성 인터넷" if "samsungbrowser" in ua else "엣지" if "edg/" in ua else "크롬" if "chrome" in ua else \
         "사파리" if "safari" in ua else "파이어폭스" if "firefox" in ua else "브라우저"
    return f"{dev} · {br}"


def check_password_rules(password: str, login_id: str, st: Settings) -> str | None:
    if len(password or "") < st.password_min_len or len(password) > 128:
        return TEXT["password"].format(n=st.password_min_len)
    if login_id and password.lower() == login_id:
        return TEXT["password_same_as_id"]
    return None


def create_user(conn, st: Settings, *, role: str, display_name: str, login_id: str | None = None, password: str | None = None,
                child_age_band: str | None = None, managed: bool = False, is_demo: bool = False,
                password_hash: str | None = None) -> int:
    """사용자 한 줄을 만든다(검증은 부르는 쪽에서). ui_settings 기본값도 같이 넣는다."""
    from . import ui_settings
    now = clock.now_iso()
    ph = password_hash or (security.hash_password(password, st.scrypt_n) if password else None)
    cur = conn.execute(
        """INSERT INTO users(role, login_id, password_hash, password_changed_at, display_name, child_age_band, managed, is_demo,
                             created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)""",
        (role, login_id, ph, now if ph else None, display_name.strip(), child_age_band, 1 if managed else 0, 1 if is_demo else 0, now, now))
    ui_settings.ensure_row(conn, cur.lastrowid, role, child_age_band)
    return cur.lastrowid


def create_session(conn, st: Settings, user_id: int, kind: str, *, user_agent: str | None = None, invite_id: int | None = None):
    """세션을 만들고 (쿠키에 넣을 토큰, 세션 id, 만료 시각들)을 돌려준다. 토큰 원문은 저장하지 않는다."""
    token = security.new_token()
    now = clock.now()
    role = conn.execute("SELECT role FROM users WHERE id = ?", (user_id,)).fetchone()["role"]
    idle_h, abs_h = session_hours(st, kind, role)
    expires = clock.iso(now + timedelta(hours=abs_h))
    idle = min(clock.iso(now + timedelta(hours=idle_h)), expires)
    cur = conn.execute(
        """INSERT INTO sessions(token_hash, user_id, kind, device_label, invite_id, created_at, last_seen_at, idle_expires_at, expires_at)
           VALUES (?,?,?,?,?,?,?,?,?)""",
        (security.token_hash(token), user_id, kind, device_label(user_agent), invite_id, clock.iso(now), clock.iso(now), idle, expires))
    return token, cur.lastrowid, abs_h * 3600


def signup(conn, st: Settings, body: dict, *, ip_key: str) -> int:
    role = body.get("role") or "guardian"
    login_id = norm_login_id(body.get("login_id"))
    password = body.get("password") or ""
    name = str(body.get("display_name") or "").strip()
    fields = {}
    if role not in SIGNUP_ROLES:
        fields["role"] = TEXT["role"]
    if not name or len(name) > 30:
        fields["display_name"] = TEXT["name"]
    if not LOGIN_ID_RE.fullmatch(login_id):
        fields["login_id"] = TEXT["id_format"]
    pw_err = check_password_rules(password, login_id, st)
    if pw_err:
        fields["password"] = pw_err
    if not (body.get("agree_terms") is True and body.get("agree_privacy") is True):
        fields["agree"] = TEXT["agree"]
    if fields:
        raise errors.bad_request("invalid_signup", "가입 내용을 다시 확인해 주세요", fields=fields)
    with tx(conn):
        if conn.execute("SELECT 1 FROM users WHERE login_id = ?", (login_id,)).fetchone():
            raise errors.bad_request("invalid_signup", "가입 내용을 다시 확인해 주세요", fields={"login_id": TEXT["id_taken"]})
        uid = create_user(conn, st, role=role, display_name=name, login_id=login_id, password=password)
        now = clock.now_iso()
        for kind, ver in (("terms", st.terms_version), ("privacy", st.privacy_version)):
            conn.execute("INSERT INTO consents(user_id, kind, version, granted, given_by_user_id, created_at) VALUES (?,?,?,1,?,?)",
                         (uid, kind, ver, uid, now))
        if role == "guardian":
            from . import family
            family.ensure_family(conn, uid, name)
        audit.audit(conn, "auth.signup", actor_user_id=uid, target_type="user", target_id=uid, detail={"role": role}, ip_key=ip_key)
    return uid


def login(conn, st: Settings, login_id: str, password: str, *, ip_key: str) -> int:
    """맞으면 user_id. 틀리면 401(아이디가 있는지 알려 주지 않는다), 여러 번 틀리면 429."""
    login_id = norm_login_id(login_id)
    if not login_id or not password:
        raise errors.bad_request("empty_credentials", TEXT["login_empty"])
    w = st.login_window_min
    wait = max(
        ratelimit.retry_after(conn, "login", window_min=w, max_fail=st.login_max_fail_per_account_ip, subject=login_id, ip_key=ip_key),
        ratelimit.retry_after(conn, "login", window_min=w, max_fail=st.login_max_fail_per_account, subject=login_id),
        ratelimit.retry_after(conn, "login", window_min=w, max_fail=st.login_max_fail_per_ip, ip_key=ip_key))
    if wait:
        raise errors.rate_limited(wait)
    u = conn.execute("SELECT * FROM users WHERE login_id = ?", (login_id,)).fetchone()
    ok = False
    if u and u["password_hash"] and u["status"] != "deleted":
        ok = security.verify_password(password, u["password_hash"])
    else:
        security.dummy_verify(password, st.scrypt_n)
    with tx(conn):
        ratelimit.record(conn, "login", subject=login_id, ip_key=ip_key, success=ok)
        if not ok:
            raise_after = errors.ApiError(401, "login_failed", TEXT["login_failed"])
        elif u["status"] != "active":
            raise_after = errors.forbidden("account_suspended", TEXT["suspended"])
        else:
            raise_after = None
            if security.needs_rehash(u["password_hash"], st.scrypt_n):     # 옛 해시(PBKDF2 등)는 로그인에 성공했을 때 새 방식으로 바꾼다
                conn.execute("UPDATE users SET password_hash = ?, updated_at = ? WHERE id = ?",
                             (security.hash_password(password, st.scrypt_n), clock.now_iso(), u["id"]))
            audit.audit(conn, "auth.login", actor_user_id=u["id"], target_type="user", target_id=u["id"], ip_key=ip_key)
    if raise_after:
        raise raise_after
    return u["id"]


def logout(conn, session_id: int, reason: str = "logout") -> None:
    conn.execute("UPDATE sessions SET revoked_at = ?, revoked_reason = ? WHERE id = ? AND revoked_at IS NULL",
                 (clock.now_iso(), reason, session_id))


def revoke_sessions(conn, user_id: int, reason: str, *, except_session_id: int | None = None, kind: str | None = None) -> int:
    sql, p = "UPDATE sessions SET revoked_at = ?, revoked_reason = ? WHERE user_id = ? AND revoked_at IS NULL", [clock.now_iso(), reason, user_id]
    if except_session_id is not None:
        sql += " AND id <> ?"
        p.append(except_session_id)
    if kind:
        sql += " AND kind = ?"
        p.append(kind)
    return conn.execute(sql, p).rowcount


def list_sessions(conn, user_id: int, current_session_id: int | None = None) -> list[dict]:
    now = clock.now_iso()
    rows = conn.execute(
        "SELECT * FROM sessions WHERE user_id = ? AND revoked_at IS NULL AND expires_at > ? AND idle_expires_at > ? ORDER BY last_seen_at DESC",
        (user_id, now, now)).fetchall()
    return [{"id": r["id"], "kind": r["kind"], "device_label": r["device_label"], "created_at": r["created_at"],
             "last_seen_at": r["last_seen_at"], "expires_at": r["expires_at"], "current": r["id"] == current_session_id} for r in rows]


def change_password(conn, st: Settings, actor: Actor, current: str, new: str) -> int:
    u = get_user(conn, actor.user_id)
    if not u["password_hash"]:
        raise errors.forbidden("no_password_account", "이 계정은 비밀번호가 없어요")
    if not security.verify_password(current or "", u["password_hash"]):
        raise errors.bad_request("wrong_password", "지금 비밀번호가 맞지 않아요", fields={"current_password": "지금 비밀번호가 맞지 않아요"})
    err = check_password_rules(new or "", u["login_id"] or "", st)
    if err:
        raise errors.bad_request("invalid_password", err, fields={"new_password": err})
    with tx(conn):
        now = clock.now_iso()
        conn.execute("UPDATE users SET password_hash = ?, password_changed_at = ?, updated_at = ? WHERE id = ?",
                     (security.hash_password(new, st.scrypt_n), now, now, u["id"]))
        n = revoke_sessions(conn, u["id"], "password_changed", except_session_id=actor.session_id)   # 다른 기기는 모두 로그아웃(PR-33)
        audit.audit(conn, "auth.password_changed", actor_user_id=u["id"], target_type="user", target_id=u["id"], detail={"revoked_sessions": n})
    return n


def me(conn, st: Settings, actor: Actor) -> dict:
    from . import family, ui_settings
    u = get_user(conn, actor.user_id)
    return {
        "user": public_user(u),
        "session": {"id": actor.session_id, "kind": actor.session_kind, "expires_at": actor.session_expires_at,
                    "idle_expires_at": actor.session_idle_expires_at},
        "family": family.my_family_brief(conn, actor),
        "ui_settings": ui_settings.get(conn, actor.user_id),
        "test_mode": True,
    }


def demo_personas(conn) -> list[dict]:
    rows = conn.execute("SELECT id, role, display_name, child_age_band FROM users WHERE is_demo = 1 AND status = 'active' ORDER BY id").fetchall()
    return [{"user_id": r["id"], "role": r["role"], "display_name": r["display_name"], "child_age_band": r["child_age_band"],
             "home_path": HOME_PATHS[r["role"]]} for r in rows]


def demo_login(conn, st: Settings, user_id: int) -> int:
    """데모 계정(is_demo=1)으로 바로 들어가기. BM_DEMO_LOGIN 이 켜져 있을 때만.
    데모 운영자 계정은 BM_DEMO_ADMIN=1 일 때만 시드된다(진짜 운영자 계정은 is_demo=0 이라 이 길로 들어올 수 없다)."""
    if not st.demo_login:
        raise errors.not_found()
    u = conn.execute("SELECT * FROM users WHERE id = ? AND is_demo = 1 AND status = 'active'", (user_id,)).fetchone()
    if u and u["role"] == "admin" and not st.demo_admin:
        u = None
    if not u:
        raise errors.not_found("데모 계정을 찾을 수 없어요")
    return u["id"]
