"""사용자별 화면 설정(D09, 접근성 요구 2장). 소유: backend-engineer."""
from __future__ import annotations

from ..core import clock, errors

FONT_SCALES = (1.0, 1.25, 1.5)          # 보통 / 크게 / 아주 크게
BUTTON_SCALES = (1.0, 1.2, 1.47)        # 버튼 높이 60 / 72 / 88px
VOICE_RATES = (0.8, 1.0, 1.2)           # 느리게 / 보통 / 빠르게
LABELS3 = ("보통", "크게", "아주 크게")
FIELDS = ("font_scale", "button_scale", "voice_rate", "voice_enabled", "voice_autoplay")


def defaults(role: str, child_age_band: str | None = None) -> dict:
    d = {"font_scale": 1.0, "button_scale": 1.0, "voice_rate": 1.0, "voice_enabled": True, "voice_autoplay": False}
    if role == "senior":
        d["voice_rate"] = 0.8                      # 접근성 문서 2장: 고령자 기본은 느리게
    if role == "child":
        d["voice_autoplay"] = child_age_band == "preschool"   # 미취학은 화면에 들어오면 읽어 주기
    return d


def options() -> dict:
    return {
        "font_scale": [{"value": v, "label": l} for v, l in zip(FONT_SCALES, LABELS3)],
        "button_scale": [{"value": v, "label": l, "min_height_px": h} for v, l, h in zip(BUTTON_SCALES, LABELS3, (60, 72, 88))],
        "voice_rate": [{"value": v, "label": l} for v, l in zip(VOICE_RATES, ("느리게", "보통", "빠르게"))],
        "voice_enabled": [True, False], "voice_autoplay": [True, False],
    }


def ensure_row(conn, user_id: int, role: str, child_age_band: str | None) -> None:
    d = defaults(role, child_age_band)
    conn.execute(
        """INSERT OR IGNORE INTO ui_settings(user_id, font_scale, button_scale, voice_rate, voice_enabled, voice_autoplay, updated_at)
           VALUES (?,?,?,?,?,?,?)""",
        (user_id, d["font_scale"], d["button_scale"], d["voice_rate"], int(d["voice_enabled"]), int(d["voice_autoplay"]), clock.now_iso()))


def get(conn, user_id: int) -> dict:
    r = conn.execute("SELECT * FROM ui_settings WHERE user_id = ?", (user_id,)).fetchone()
    if not r:
        u = conn.execute("SELECT role, child_age_band FROM users WHERE id = ?", (user_id,)).fetchone()
        return dict(defaults(u["role"], u["child_age_band"]), updated_at=None) if u else None
    return {"font_scale": r["font_scale"], "button_scale": r["button_scale"], "voice_rate": r["voice_rate"],
            "voice_enabled": bool(r["voice_enabled"]), "voice_autoplay": bool(r["voice_autoplay"]), "updated_at": r["updated_at"]}


def _pick(v, allowed):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    for a in allowed:
        if abs(a - f) < 1e-6:
            return a
    return None


def validate(patch: dict) -> dict:
    out, fields = {}, {}
    for k, v in patch.items():
        if v is None:
            continue
        if k == "font_scale":
            out[k] = _pick(v, FONT_SCALES)
        elif k == "button_scale":
            out[k] = _pick(v, BUTTON_SCALES)
        elif k == "voice_rate":
            out[k] = _pick(v, VOICE_RATES)
        elif k in ("voice_enabled", "voice_autoplay"):
            out[k] = v if isinstance(v, bool) else None
        else:
            fields[k] = "없는 설정이에요"
            continue
        if out[k] is None:
            fields[k] = "고를 수 없는 값이에요"
    if fields:
        raise errors.bad_request("invalid_ui_settings", "설정 값을 다시 확인해 주세요", fields=fields)
    return out


def update(conn, target_user_id: int, patch: dict, by_user_id: int) -> dict:
    """쓰기 트랜잭션 안에서 부른다. 바뀐 뒤의 설정을 돌려준다."""
    vals = validate(patch)
    u = conn.execute("SELECT role, child_age_band FROM users WHERE id = ?", (target_user_id,)).fetchone()
    ensure_row(conn, target_user_id, u["role"], u["child_age_band"])
    if vals:
        sets = ", ".join(f"{k} = ?" for k in vals)
        conn.execute(f"UPDATE ui_settings SET {sets}, updated_at = ?, updated_by_user_id = ? WHERE user_id = ?",
                     [int(v) if isinstance(v, bool) else v for v in vals.values()] + [clock.now_iso(), by_user_id, target_user_id])
    return get(conn, target_user_id)
