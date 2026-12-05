"""가족·구성원·초대 번호·연결 동의·공유 범위·도움 요청. 소유: backend-engineer.

흐름
  보호자 가입(가족 자동 생성) → 구성원 추가(어르신·아동 프로필, 계정은 managed) → 초대 번호 발급(8자리·15분·1회)
  → 구성원 기기에서 번호 입력(기기 세션) → 어르신: 본인이 연결을 받아들임(pending_consent → active)
                                          아동: 보호자가 관리하므로 바로 active
  → 연결되면 보호자가 구성원의 주문 내역을 본다(항목별 공유 끄기는 없다 — D27).
  → 어르신은 언제든 연결을 끊을 수 있고(PR-14), 그 순간 보호자의 접근이 막힌다.
"""
from __future__ import annotations

from datetime import timedelta

from ..core import access, audit, clock, errors, events, ratelimit, security
from ..core.config import Settings
from ..core.db import tx
from ..core.deps import Actor
from ..domain import rules
from . import auth

MEMBER_ROLES = ("senior", "child")
GUARDIAN_TITLES = tuple(rules.GUARDIAN_TITLES) + ("엄마", "아빠", "할머니", "할아버지")
TEXT = {
    "code_short": "번호 {n}자리를 모두 눌러 주세요",
    "code_mismatch": "번호가 맞지 않거나 시간이 지났어요. 보호자께 번호를 다시 받아 주세요",
}


# ------------------------------------------------------------------ 가족
def ensure_family(conn, guardian_user_id: int, guardian_name: str) -> int:
    f = access.family_of_guardian(conn, guardian_user_id)
    if f:
        return f["id"]
    now = clock.now_iso()
    fid = conn.execute("INSERT INTO families(name, owner_user_id, created_at, updated_at) VALUES (?,?,?,?)",
                       (f"{guardian_name} 가족", guardian_user_id, now, now)).lastrowid
    conn.execute(
        """INSERT INTO family_members(family_id, user_id, member_role, status, created_by_user_id, created_at, updated_at, consented_at)
           VALUES (?,?,'guardian','active',?,?,?,?)""", (fid, guardian_user_id, guardian_user_id, now, now, now))
    return fid


def _my_link(conn, user_id: int):
    return conn.execute("SELECT * FROM family_members WHERE user_id = ? AND status <> 'unlinked'", (user_id,)).fetchone()


def my_family_brief(conn, actor: Actor) -> dict | None:
    """/api/me 에 들어가는 짧은 가족 정보."""
    m = _my_link(conn, actor.user_id)
    if not m:
        return None
    f = conn.execute("SELECT id, name FROM families WHERE id = ?", (m["family_id"],)).fetchone()
    return {"id": f["id"], "name": f["name"], "member_id": m["id"], "member_role": m["member_role"], "link_status": m["status"]}


def _open_invite(conn, member_id: int):
    return conn.execute("SELECT * FROM invites WHERE member_id = ? AND used_at IS NULL AND revoked_at IS NULL AND expires_at > ?",
                        (member_id, clock.now_iso())).fetchone()


def member_view(conn, m) -> dict:
    """보호자에게 보이는 구성원 모양(Member)."""
    u = auth.get_user(conn, m["user_id"])
    now = clock.now_iso()
    devices = conn.execute("SELECT count(*) FROM sessions WHERE user_id = ? AND kind = 'device' AND revoked_at IS NULL AND expires_at > ? AND idle_expires_at > ?",
                           (m["user_id"], now, now)).fetchone()[0]
    inv = _open_invite(conn, m["id"])
    return {"id": m["id"], "user_id": m["user_id"], "member_role": m["member_role"], "display_name": u["display_name"],
            "relation_label": m["relation_label"], "guardian_title": m["guardian_title"], "child_age_band": u["child_age_band"],
            "status": m["status"], "device_count": devices, "invite": {"expires_at": inv["expires_at"]} if inv else None,
            "is_demo": bool(u["is_demo"]), "created_at": m["created_at"]}


def family_view(conn, actor: Actor) -> dict:
    """보호자: 가족과 구성원 전체. 구성원: 자기 연결과 보호자 이름만(아동 응답에 결제·건강·연락처 없음 — 아동 UX 6절)."""
    m = _my_link(conn, actor.user_id)
    if not m:
        return {"family": None, "members": [], "my_link": None}
    f = conn.execute("SELECT * FROM families WHERE id = ?", (m["family_id"],)).fetchone()
    fam = {"id": f["id"], "name": f["name"]}
    if m["member_role"] == "guardian":
        rows = conn.execute("SELECT * FROM family_members WHERE family_id = ? AND member_role <> 'guardian' AND status <> 'unlinked' ORDER BY id",
                            (f["id"],)).fetchall()
        return {"family": fam, "members": [member_view(conn, r) for r in rows], "my_link": None}
    return {"family": fam, "members": [], "my_link": link_view(conn, m)}


def link_view(conn, m) -> dict:
    """구성원 본인에게 보이는 연결 모양(FamilyLink)."""
    gs = conn.execute(
        """SELECT u.display_name FROM family_members g JOIN users u ON u.id = g.user_id
           WHERE g.family_id = ? AND g.member_role = 'guardian' AND g.status = 'active'""", (m["family_id"],)).fetchall()
    return {"id": m["id"], "status": m["status"], "member_role": m["member_role"], "guardian_title": m["guardian_title"],
            "guardians": [{"display_name": g["display_name"]} for g in gs],
            "needs_consent": m["status"] == "pending_consent",
            "can_unlink": m["member_role"] != "child",           # 아동은 보호자가 관리(끊을 수 없다)
            "monitoring_notice": m["status"] == "active"}        # 연결되면 보호자가 주문 내역을 본다 → 화면에 알린다


# ------------------------------------------------------------------ 구성원 관리(보호자)
def _clean_member_fields(body: dict, *, creating: bool) -> dict:
    fields, out = {}, {}
    if creating or "member_role" in body:
        if body.get("member_role") not in MEMBER_ROLES:
            fields["member_role"] = "어르신 또는 아이 중에서 골라 주세요"
        out["member_role"] = body.get("member_role")
    if creating or body.get("display_name") is not None:
        name = str(body.get("display_name") or "").strip()
        if not name or len(name) > 30:
            fields["display_name"] = "이름(부를 이름)을 넣어 주세요"
        out["display_name"] = name
    for k in ("relation_label", "guardian_title"):
        if body.get(k) is not None:
            v = str(body[k]).strip()
            if len(v) > 20:
                fields[k] = "20자 안으로 넣어 주세요"
            out[k] = v or None
    role = out.get("member_role")
    if "child_age_band" in body or (creating and role == "child"):
        band = body.get("child_age_band")
        if role == "child" and band not in ("preschool", "lower_elementary"):
            fields["child_age_band"] = "미취학 또는 초등 저학년 중에서 골라 주세요"
        if role == "senior" and band is not None:
            fields["child_age_band"] = "아이에게만 넣을 수 있어요"
        out["child_age_band"] = band
    if fields:
        raise errors.bad_request("invalid_member", "구성원 정보를 다시 확인해 주세요", fields=fields)
    return out


def add_member(conn, st: Settings, actor: Actor, body: dict) -> dict:
    v = _clean_member_fields(body, creating=True)
    if v["member_role"] == "child" and body.get("guardian_consent") is not True:
        raise errors.bad_request("guardian_consent_required", "아이 프로필을 만들려면 보호자 동의가 필요해요",
                                 fields={"guardian_consent": "보호자(법정대리인) 동의에 표시해 주세요"})
    with tx(conn):
        fid = ensure_family(conn, actor.user_id, actor.display_name)
        n = conn.execute("SELECT count(*) FROM family_members WHERE family_id = ? AND member_role <> 'guardian' AND status <> 'unlinked'",
                         (fid,)).fetchone()[0]
        if n >= st.family_max_members:
            raise errors.conflict("too_many_members", f"가족 구성원은 {st.family_max_members}명까지 등록할 수 있어요")
        uid = auth.create_user(conn, st, role=v["member_role"], display_name=v["display_name"],
                               child_age_band=v.get("child_age_band"), managed=True, is_demo=actor.is_demo)
        now = clock.now_iso()
        default_title = "보호자" if v["member_role"] == "child" else rules.DEFAULT_GUARDIAN_TITLE
        mid = conn.execute(
            """INSERT INTO family_members(family_id, user_id, member_role, relation_label, guardian_title, status,
                                          created_by_user_id, created_at, updated_at) VALUES (?,?,?,?,?,'invited',?,?,?)""",
            (fid, uid, v["member_role"], v.get("relation_label"), v.get("guardian_title") or default_title, actor.user_id, now, now)).lastrowid
        if v["member_role"] == "child":
            conn.execute("INSERT INTO consents(user_id, kind, version, granted, given_by_user_id, related_id, created_at) VALUES (?,?,?,1,?,?,?)",
                         (uid, "child_guardian", st.privacy_version, actor.user_id, mid, now))
        audit.audit(conn, "family.member.create", actor_user_id=actor.user_id, target_type="family_member", target_id=mid,
                    detail={"member_role": v["member_role"]})
        return member_view(conn, conn.execute("SELECT * FROM family_members WHERE id = ?", (mid,)).fetchone())


def get_member(conn, actor: Actor, member_id: int):
    """보호자의 가족 구성원 줄. 다른 가족이거나 없으면 404."""
    m = conn.execute(
        """SELECT m.* FROM family_members m JOIN families f ON f.id = m.family_id
           WHERE m.id = ? AND f.owner_user_id = ? AND m.member_role <> 'guardian' AND m.status <> 'unlinked'""",
        (member_id, actor.user_id)).fetchone()
    if not m:
        raise errors.not_found("가족 구성원을 찾을 수 없어요")
    return m


def update_member(conn, actor: Actor, member_id: int, body: dict) -> dict:
    with tx(conn):
        m = get_member(conn, actor, member_id)
        body = dict(body, member_role=m["member_role"])
        v = _clean_member_fields(body, creating=False)
        now = clock.now_iso()
        if "display_name" in v:
            conn.execute("UPDATE users SET display_name = ?, updated_at = ? WHERE id = ?", (v["display_name"], now, m["user_id"]))
        if m["member_role"] == "child" and v.get("child_age_band"):
            conn.execute("UPDATE users SET child_age_band = ?, updated_at = ? WHERE id = ?", (v["child_age_band"], now, m["user_id"]))
        for k in ("relation_label", "guardian_title"):
            if k in v:
                conn.execute(f"UPDATE family_members SET {k} = ?, updated_at = ? WHERE id = ?", (v[k], now, member_id))
        audit.audit(conn, "family.member.update", actor_user_id=actor.user_id, target_type="family_member", target_id=member_id,
                    detail={"changed": sorted(k for k in v if k != "member_role")})
        return member_view(conn, conn.execute("SELECT * FROM family_members WHERE id = ?", (member_id,)).fetchone())


def _end_link(conn, m, by_user_id: int, reason: str) -> None:
    """연결을 끝낸다: 상태 unlinked, 열린 초대 번호 무효, 동의 철회 기록."""
    now = clock.now_iso()
    conn.execute("UPDATE family_members SET status = 'unlinked', unlinked_at = ?, unlinked_by_user_id = ?, updated_at = ? WHERE id = ?",
                 (now, by_user_id, now, m["id"]))
    conn.execute("UPDATE invites SET revoked_at = ? WHERE member_id = ? AND used_at IS NULL AND revoked_at IS NULL", (now, m["id"]))
    conn.execute("UPDATE consents SET withdrawn_at = ? WHERE kind = 'family_link' AND related_id = ? AND withdrawn_at IS NULL", (now, m["id"]))
    audit.audit(conn, "family.link.end", actor_user_id=by_user_id, target_type="family_member", target_id=m["id"], detail={"reason": reason})


def remove_member(conn, actor: Actor, member_id: int) -> None:
    """보호자가 구성원을 가족에서 뺀다. 그 구성원의 기기는 모두 로그아웃되고, 보호자가 만든 계정은 '삭제됨'이 된다.
    (남은 개인정보의 파기는 privacy-security-engineer 의 삭제 절차가 맡는다 — PR-23)"""
    with tx(conn):
        m = get_member(conn, actor, member_id)
        _end_link(conn, m, actor.user_id, "removed_by_guardian")
        auth.revoke_sessions(conn, m["user_id"], "unlinked")
        now = clock.now_iso()
        conn.execute("UPDATE users SET status = 'deleted', deleted_at = ?, updated_at = ? WHERE id = ? AND managed = 1", (now, now, m["user_id"]))
        audit.audit(conn, "family.member.remove", actor_user_id=actor.user_id, target_type="family_member", target_id=member_id)


# ------------------------------------------------------------------ 초대 번호
def issue_invite(conn, st: Settings, actor: Actor, member_id: int) -> dict:
    """새 번호를 만든다(전에 만든 안 쓴 번호는 무효). 번호 원문은 이 응답에서 한 번만 보인다."""
    with tx(conn):
        m = get_member(conn, actor, member_id)
        now = clock.now()
        conn.execute("UPDATE invites SET revoked_at = ? WHERE member_id = ? AND used_at IS NULL AND revoked_at IS NULL", (clock.iso(now), member_id))
        for _ in range(20):
            code = security.new_invite_code(st.invite_digits)
            h = security.invite_hmac(st.secret_key, code)
            if not conn.execute("SELECT 1 FROM invites WHERE code_hmac = ? AND used_at IS NULL AND revoked_at IS NULL AND expires_at > ?",
                                (h, clock.iso(now))).fetchone():
                break
        else:
            raise errors.ApiError(503, "invite_unavailable", "번호를 만들지 못했어요. 잠시 뒤 다시 해 주세요")
        expires = clock.iso(now + timedelta(minutes=st.invite_ttl_min))
        conn.execute("INSERT INTO invites(family_id, member_id, code_hmac, created_by_user_id, created_at, expires_at) VALUES (?,?,?,?,?,?)",
                     (m["family_id"], member_id, h, actor.user_id, clock.iso(now), expires))
        audit.audit(conn, "family.invite.issue", actor_user_id=actor.user_id, target_type="family_member", target_id=member_id)
    return {"code": code, "code_display": " ".join(code[i:i + 4] for i in range(0, len(code), 4)),
            "expires_at": expires, "ttl_sec": st.invite_ttl_min * 60, "single_use": True}


def revoke_invite(conn, actor: Actor, member_id: int) -> int:
    with tx(conn):
        get_member(conn, actor, member_id)
        n = conn.execute("UPDATE invites SET revoked_at = ? WHERE member_id = ? AND used_at IS NULL AND revoked_at IS NULL",
                         (clock.now_iso(), member_id)).rowcount
        if n:
            audit.audit(conn, "family.invite.revoke", actor_user_id=actor.user_id, target_type="family_member", target_id=member_id)
    return n


def _alert_if_guessing(conn, st: Settings) -> None:
    """지난 창(window) 안의 서비스 전체 초대 번호 실패가 한도에 딱 닿는 순간 운영자에게 한 번 알린다(막지는 않는다)."""
    since = clock.iso(clock.now() - timedelta(minutes=st.invite_window_min))
    n = conn.execute("SELECT count(*) FROM auth_attempts WHERE kind = 'invite' AND success = 0 AND at > ?", (since,)).fetchone()[0]
    if n == st.invite_max_fail_global:
        events.emit(conn, "admin.alert", to_admins=True, notify=True,
                    payload={"kind": "invite_guessing", "failures": n, "window_min": st.invite_window_min},
                    title="초대 번호 대입 의심",
                    body=f"최근 {st.invite_window_min}분 동안 틀린 초대 번호가 {n}회 들어왔어요. 접속별 제한은 계속 작동해요.")


ROLE_NAME_KO = {"senior": "어르신", "child": "아이"}


def redeem_invite(conn, st: Settings, code: str, *, ip_key: str, user_agent: str | None, slot: str | None = None):
    """번호가 맞으면 그 구성원의 기기 세션을 만든다. (토큰, max_age, user_id, 구성원 줄)을 돌려준다.
    틀림·만료·이미 씀·무효를 구분해 알려 주지 않는다. 여러 번 틀리면 429(이 기기, 그리고 서비스 전체)."""
    code = "".join(ch for ch in str(code or "") if ch.isdigit())
    w = st.invite_window_min
    # S-02: 서비스 전체 한도로 막으면 공격자가 한도를 채워 모든 가족의 연결을 막을 수 있다 → 막는 것은 접속(주소)별로만,
    # 전체 실패가 많으면 운영자에게 알린다(_alert_if_guessing). 번호는 8자리·15분·1회용이라 주소를 바꿔도 맞히기 어렵다.
    wait = ratelimit.retry_after(conn, "invite", window_min=w, max_fail=st.invite_max_fail_per_ip, ip_key=ip_key)
    if wait:
        raise errors.rate_limited(wait)
    if len(code) != st.invite_digits:
        raise errors.bad_request("invite_code_format", TEXT["code_short"].format(n=st.invite_digits))
    failed = None
    with tx(conn):
        now = clock.now_iso()
        inv = conn.execute(
            """SELECT i.*, m.user_id AS member_user_id, m.status AS member_status, m.member_role
               FROM invites i JOIN family_members m ON m.id = i.member_id
               WHERE i.code_hmac = ? AND i.used_at IS NULL AND i.revoked_at IS NULL AND i.expires_at > ? AND m.status <> 'unlinked'""",
            (security.invite_hmac(st.secret_key, code), now)).fetchone()
        ratelimit.record(conn, "invite", ip_key=ip_key, success=bool(inv))
        if not inv:
            failed = errors.ApiError(401, "invite_code_invalid", TEXT["code_mismatch"])
            _alert_if_guessing(conn, st)
        elif slot and slot != inv["member_role"]:
            # 다른 역할 화면(slot)에서 넣은 번호: 번호를 쓰지 않고 알려 준다. 맞는 화면에서 같은 번호를 다시 넣으면 된다.
            who = ROLE_NAME_KO.get(inv["member_role"], inv["member_role"])
            failed = errors.ApiError(409, "invite_wrong_slot", f"이 번호는 {who} 기기용이에요. '{who}로 시작'에서 같은 번호를 넣어 주세요.",
                                     extra={"member_role": inv["member_role"]})
        else:
            token, sid, max_age = auth.create_session(conn, st, inv["member_user_id"], "device", user_agent=user_agent, invite_id=inv["id"])
            conn.execute("UPDATE invites SET used_at = ?, used_session_id = ? WHERE id = ?", (now, sid, inv["id"]))
            if inv["member_status"] == "invited":
                # 아동은 보호자가 관리(동의는 프로필을 만들 때 받음) → 바로 연결. 어르신은 본인 동의를 기다린다(PR-12).
                new = "active" if inv["member_role"] == "child" else "pending_consent"
                conn.execute("UPDATE family_members SET status = ?, updated_at = ?, consented_at = ? WHERE id = ?",
                             (new, now, now if new == "active" else None, inv["member_id"]))
            m = conn.execute("SELECT * FROM family_members WHERE id = ?", (inv["member_id"],)).fetchone()
            name = auth.get_user(conn, m["user_id"])["display_name"]
            events.emit(conn, "family.device_linked", user_ids=[inv["created_by_user_id"]], payload={"member_id": m["id"], "status": m["status"]},
                        notify=True, title="기기가 연결됐어요", body=f"{name}님의 기기에서 번호를 넣었어요")
            audit.audit(conn, "family.invite.redeem", actor_user_id=m["user_id"], target_type="family_member", target_id=m["id"], ip_key=ip_key)
    if failed:
        raise failed
    return token, max_age, m["user_id"], m


# ------------------------------------------------------------------ 연결 동의·해제(구성원 본인)
def my_link_or_404(conn, actor: Actor, link_id: int):
    m = conn.execute("SELECT * FROM family_members WHERE id = ? AND user_id = ? AND member_role <> 'guardian' AND status <> 'unlinked'",
                     (link_id, actor.user_id)).fetchone()
    if not m:
        raise errors.not_found("가족 연결을 찾을 수 없어요")
    return m


def my_links(conn, actor: Actor) -> list[dict]:
    rows = conn.execute("SELECT * FROM family_members WHERE user_id = ? AND member_role <> 'guardian' AND status <> 'unlinked'", (actor.user_id,)).fetchall()
    return [link_view(conn, m) for m in rows]


def _guardian_ids(conn, family_id: int) -> list[int]:
    return [r[0] for r in conn.execute("SELECT user_id FROM family_members WHERE family_id = ? AND member_role = 'guardian' AND status = 'active'", (family_id,))]


def accept_link(conn, st: Settings, actor: Actor, link_id: int) -> dict:
    """어르신이 가족 연결을 받아들인다(PR-12). 이때부터 보호자가 주문 내역 등을 본다 — 화면이 받아들이기 전에 그 사실을 알린다."""
    with tx(conn):
        m = my_link_or_404(conn, actor, link_id)
        if m["member_role"] == "child":
            raise errors.forbidden("child_cannot_change", "보호자가 관리하는 설정이에요")
        if m["status"] != "pending_consent":
            raise errors.conflict("link_not_pending", "받아들일 연결 요청이 없어요")
        now = clock.now_iso()
        conn.execute("UPDATE family_members SET status = 'active', consented_at = ?, updated_at = ? WHERE id = ?", (now, now, link_id))
        conn.execute("INSERT INTO consents(user_id, kind, version, granted, given_by_user_id, related_id, created_at) VALUES (?,?,?,1,?,?,?)",
                     (actor.user_id, "family_link", st.privacy_version, actor.user_id, link_id, now))
        audit.audit(conn, "family.link.accept", actor_user_id=actor.user_id, target_type="family_member", target_id=link_id)
        events.emit(conn, "family.link_accepted", user_ids=_guardian_ids(conn, m["family_id"]), payload={"member_id": link_id},
                    notify=True, title="가족 연결이 됐어요", body=f"{actor.display_name}님이 가족 연결을 받아들였어요")
        return link_view(conn, conn.execute("SELECT * FROM family_members WHERE id = ?", (link_id,)).fetchone())


def end_link_by_member(conn, actor: Actor, link_id: int, *, declined: bool) -> None:
    """어르신이 연결을 거절하거나 끊는다. 그 순간부터 보호자는 이 사람의 정보를 볼 수 없다."""
    with tx(conn):
        m = my_link_or_404(conn, actor, link_id)
        if m["member_role"] == "child":
            raise errors.forbidden("child_cannot_change", "보호자가 관리하는 설정이에요")
        _end_link(conn, m, actor.user_id, "declined" if declined else "unlinked_by_member")
        events.emit(conn, "family.link_ended", user_ids=_guardian_ids(conn, m["family_id"]), payload={"member_id": link_id},
                    notify=True, title="가족 연결이 끊겼어요", body=f"{actor.display_name}님이 가족 연결을 끊었어요")


# ------------------------------------------------------------------ 구성원 기기(보호자)
def member_sessions(conn, actor: Actor, member_id: int) -> list[dict]:
    m = get_member(conn, actor, member_id)
    return auth.list_sessions(conn, m["user_id"])


def revoke_member_sessions(conn, actor: Actor, member_id: int) -> int:
    with tx(conn):
        m = get_member(conn, actor, member_id)
        n = auth.revoke_sessions(conn, m["user_id"], "guardian_revoked")
        audit.audit(conn, "family.sessions.revoke", actor_user_id=actor.user_id, target_type="family_member", target_id=member_id, detail={"count": n})
    return n


# ------------------------------------------------------------------ 도움 요청(어르신 → 보호자)
def create_help_request(conn, actor: Actor, screen: str | None, order_public_id: str | None) -> dict:
    m = _my_link(conn, actor.user_id)
    if not m or m["status"] != "active" or m["member_role"] == "guardian":
        raise errors.conflict("no_guardian", "연결된 보호자가 없어요")
    with tx(conn):
        order_id = None
        if order_public_id:
            o = conn.execute("SELECT id FROM orders WHERE public_id = ? AND user_id = ?", (order_public_id, actor.user_id)).fetchone()
            order_id = o["id"] if o else None
        now = clock.now_iso()
        hid = conn.execute("INSERT INTO help_requests(user_id, family_id, screen, order_id, created_at) VALUES (?,?,?,?,?)",
                           (actor.user_id, m["family_id"], (screen or "")[:40] or None, order_id, now)).lastrowid
        events.emit(conn, "help.requested", user_ids=_guardian_ids(conn, m["family_id"]),
                    payload={"help_request_id": hid, "member_id": m["id"], "screen": (screen or "")[:40] or None, "order_id": order_public_id if order_id else None},
                    notify=True, title="도움 요청이 왔어요", body=f"{actor.display_name}님이 도움을 요청했어요")
    return {"id": hid, "status": "sent", "created_at": now}


def list_help_requests(conn, actor: Actor, limit: int = 30) -> list[dict]:
    f = access.family_of_guardian(conn, actor.user_id)
    if not f:
        return []
    rows = conn.execute(
        """SELECT h.*, u.display_name, m.id AS member_id, o.public_id AS order_public_id FROM help_requests h
           JOIN users u ON u.id = h.user_id
           JOIN family_members m ON m.user_id = h.user_id AND m.family_id = h.family_id AND m.status = 'active'
           LEFT JOIN orders o ON o.id = h.order_id
           WHERE h.family_id = ? ORDER BY h.id DESC LIMIT ?""", (f["id"], limit)).fetchall()
    return [{"id": r["id"], "member_id": r["member_id"], "display_name": r["display_name"], "screen": r["screen"],
             "order_id": r["order_public_id"], "status": r["status"], "created_at": r["created_at"], "seen_at": r["seen_at"]} for r in rows]


def mark_help_seen(conn, actor: Actor, help_id: int) -> dict:
    f = access.family_of_guardian(conn, actor.user_id)
    with tx(conn):
        h = conn.execute("SELECT * FROM help_requests WHERE id = ? AND family_id = ?", (help_id, f["id"] if f else -1)).fetchone()
        if not h:
            raise errors.not_found()
        now = clock.now_iso()
        if h["status"] == "sent":
            conn.execute("UPDATE help_requests SET status = 'seen', seen_at = ?, seen_by_user_id = ? WHERE id = ?", (now, actor.user_id, help_id))
            events.emit(conn, "help.seen", user_ids=[h["user_id"]], payload={"help_request_id": help_id},
                        notify=True, title="보호자가 확인했어요", body="보호자가 도움 요청을 봤어요")
    return {"id": help_id, "status": "seen"}
