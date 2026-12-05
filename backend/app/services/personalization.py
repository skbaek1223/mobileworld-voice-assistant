"""개인화 항목(프로필) — 계약 16절, 원문 10.1·10.2·10.4. 소유: personalization-engineer(memory-curator 역할 포함).

항목 하나 = profile_items 한 줄. 모든 항목에 출처(source)·생성/수정 시각·확인 상태(confirm_status)가 있다(원문 10.1).

규칙
- 지금 한 말이 옛 정보보다 우선한다. 옛 값은 지우지 않고 `superseded` 로 남긴다(원문 10.2).
- "오늘은 생선 말고" 같은 일시 선호는 `recent_preference`(+expires_at)로 두고 장기 선호는 그대로 둔다.
- 대화(LLM)에서 장기 선호와 부딪히는 말이 나오면: 최근 선호를 바로 반영하고(recent_preference),
  장기 선호 변경은 `pending_confirmation` 으로 두어 확인 질문을 기다린다.
- 한 번의 행동으로 확정하지 않는다: 행동 기반 항목은 반복 기준(personalization_settings) 이상일 때만 `unconfirmed` 로 생긴다.
- 건강·알레르기(is_sensitive): LLM 은 확정·삭제할 수 없다(403 confirmation_required). LLM 이 낸 것은 `pending_confirmation`.
  막는 쪽(새 알레르기)은 확인 전에도 바로 효력(effective), 푸는 쪽(알레르기 없어짐 = value false)은 확인 뒤에만 효력.
- 건강 정보 동의(consents.health_info)가 없으면 민감 항목을 저장하지 않는다(403 health_consent_required, PR-10).
"""
from __future__ import annotations

import json
from datetime import timedelta

from ..core import access, audit, clock, errors, events

KINDS = ("basic", "food_like", "food_dislike", "recent_preference", "category_pref", "tag_pref", "required_tag",
         "restaurant_pref", "price_pref", "time_pattern", "allergy", "health_condition", "dietary_restriction",
         "voice_pref", "note")
SENSITIVE_KINDS = ("allergy", "health_condition", "dietary_restriction")
MEMORY_KINDS = ("note",)
OPPOSITE = {"food_like": "food_dislike", "food_dislike": "food_like"}
INACTIVE_STATUSES = ("retracted", "superseded")
TIME_SLOTS = ("breakfast", "lunch", "dinner", "late")
NUTRIENTS = ("kcal", "sodium_mg", "sugars_g", "protein_g", "potassium_mg")
MAX_KEY = 60
MAX_VALUE_JSON = 2000

SETTING_DEFAULTS = {"behavior_repeat_threshold": 3, "behavior_window_days": 30, "recent_preference_hours": 24,
                    "recent_order_days": 3}


# ---------------------------------------------------------------- 설정·동의
def setting(conn, key: str):
    """personalization_settings 표(마이그레이션 060)의 값. 줄이 없으면 기본값."""
    try:
        r = conn.execute("SELECT value_json FROM personalization_settings WHERE key = ?", (key,)).fetchone()
    except Exception:           # 표가 아직 없을 때(마이그레이션 전)
        r = None
    return json.loads(r[0]) if r else SETTING_DEFAULTS[key]


def health_consent_state(conn, user_id: int) -> str:
    """'granted' | 'withdrawn' | 'none' — 동의 판정은 privacy(소유: privacy-security-engineer)의 것을 쓴다(S-06)."""
    from . import privacy
    return privacy.consent_status(conn, user_id, "health_info")


def require_health_consent(conn, user_id: int) -> None:
    """민감 항목 저장 전. 없음 → 403 health_consent_required, 철회함 → 403 consent_withdrawn(FR-139)."""
    from . import privacy
    privacy.require_consent(conn, user_id, "health_info")


def has_health_consent(conn, user_id: int) -> bool:
    r = conn.execute("""SELECT 1 FROM consents WHERE user_id = ? AND kind = 'health_info' AND granted = 1 AND withdrawn_at IS NULL
                        LIMIT 1""", (user_id,)).fetchone()
    return bool(r)


# ---------------------------------------------------------------- 모양
def _value(row):
    try:
        return json.loads(row["value_json"])
    except (TypeError, ValueError):
        return None


def is_effective(row, now_iso: str | None = None) -> bool:
    """지금 추천·주문 검사에 쓰이는가(계약 2절 ProfileItem.effective)."""
    if row["deleted_at"] or row["confirm_status"] in INACTIVE_STATUSES:
        return False
    if row["expires_at"] and row["expires_at"] <= (now_iso or clock.now_iso()):
        return False
    if row["confirm_status"] == "pending_confirmation":
        # 막는 쪽은 바로(확인 대기 중인 알레르기도 막는 데 쓴다), 푸는 쪽(value false)과 일반 선호 변경은 확인 뒤
        return bool(row["is_sensitive"]) and _value(row) is not False
    return True


def serialize(row, now_iso: str | None = None) -> dict:
    return {"id": row["id"], "user_id": row["user_id"], "kind": row["kind"], "key": row["key"], "value": _value(row),
            "source": row["source"], "confirm_status": row["confirm_status"], "is_sensitive": bool(row["is_sensitive"]),
            "effective": is_effective(row, now_iso), "expires_at": row["expires_at"],
            "superseded_by_id": row["superseded_by_id"], "created_at": row["created_at"], "updated_at": row["updated_at"]}


def _snap(row) -> dict:
    return {"kind": row["kind"], "key": row["key"], "value": _value(row), "source": row["source"],
            "confirm_status": row["confirm_status"], "expires_at": row["expires_at"]}


def _history(conn, row, action: str, *, before=None, after=None, actor_type: str, actor_user_id: int | None) -> None:
    conn.execute(
        """INSERT INTO profile_item_history(item_id, user_id, action, before_json, after_json, actor_type, actor_user_id, created_at)
           VALUES (?,?,?,?,?,?,?,?)""",
        (row["id"], row["user_id"], action, None if before is None else json.dumps(before, ensure_ascii=False),
         None if after is None else json.dumps(after, ensure_ascii=False), actor_type, actor_user_id, clock.now_iso()))


def _row(conn, item_id: int):
    return conn.execute("SELECT * FROM profile_items WHERE id = ?", (item_id,)).fetchone()


# ---------------------------------------------------------------- 읽기
def items_of(conn, user_id: int, *, kind: str | None = None, include_inactive: bool = True) -> list:
    """지워지지 않은 항목(최신이 앞). include_inactive=False 면 effective 인 것만."""
    sql, params = "SELECT * FROM profile_items WHERE user_id = ? AND deleted_at IS NULL", [user_id]
    if kind:
        sql += " AND kind = ?"
        params.append(kind)
    rows = conn.execute(sql + " ORDER BY id DESC", params).fetchall()
    if include_inactive:
        return rows
    now = clock.now_iso()
    return [r for r in rows if is_effective(r, now)]


def get_profile(conn, actor, subject_user_id: int, *, kind: str | None = None) -> dict:
    """GET /api/profile. 권한 검사(require_view)는 부른 쪽에서 한다."""
    if kind is not None and kind not in KINDS:
        raise errors.bad_request("invalid_request", "없는 종류예요", fields={"kind": "없는 종류예요"})
    state = health_consent_state(conn, subject_user_id)
    if state == "withdrawn" and kind in SENSITIVE_KINDS:
        require_health_consent(conn, subject_user_id)           # 403 consent_withdrawn (계약 17절, FR-139)
    now = clock.now_iso()
    rows = items_of(conn, subject_user_id, kind=kind)
    if kind is None:
        rows = [r for r in rows if r["kind"] not in MEMORY_KINDS]       # 대화 노트는 /api/memory 에서
    if state == "withdrawn":
        rows = [r for r in rows if not r["is_sensitive"]]            # 철회 뒤에는 건강 항목을 보여 주지 않는다(파기됨)
    return {"items": [serialize(r, now) for r in rows],
            "pending_confirmations": [serialize(r, now) for r in rows if r["confirm_status"] == "pending_confirmation"],
            "consent": {"health_info": state == "granted", "health_info_state": state}}


def constraints(conn, user_id: int) -> dict:
    """주문 검사·추천 3단계가 쓰는 '막는' 조건(지금 효력이 있는 것만). 다른 도메인(장바구니·카탈로그)도 이 함수를 쓸 수 있다.
    {allergies: [..], required_tags: [..], dietary_restrictions: [..], health_conditions: [{id, limits?}]}"""
    out = {"allergies": [], "required_tags": [], "dietary_restrictions": [], "health_conditions": []}
    now = clock.now_iso()
    for r in conn.execute("""SELECT * FROM profile_items WHERE user_id = ? AND deleted_at IS NULL
                             AND kind IN ('allergy','required_tag','dietary_restriction','health_condition') ORDER BY id""", (user_id,)):
        if not is_effective(r, now):
            continue
        v = _value(r)
        if v is False:              # "이제 없음"(확인된 해제)
            continue
        if r["kind"] == "allergy":
            out["allergies"].append(r["key"])
        elif r["kind"] == "required_tag":
            out["required_tags"].append(r["key"])
        elif r["kind"] == "dietary_restriction":
            out["dietary_restrictions"].append(r["key"])
        else:
            out["health_conditions"].append({"id": r["key"], "limits": (v or {}).get("limits") if isinstance(v, dict) else None})
    for k in ("allergies", "required_tags", "dietary_restrictions"):
        out[k] = list(dict.fromkeys(out[k]))
    return out


# ---------------------------------------------------------------- 검사
def _invalid(field: str, msg: str):
    return errors.bad_request("invalid_item", msg, fields={field: msg})


def _check_json(value) -> str:
    try:
        s = json.dumps(value, ensure_ascii=False)
    except (TypeError, ValueError):
        raise _invalid("value", "값을 다시 확인해 주세요")
    if len(s) > MAX_VALUE_JSON:
        raise _invalid("value", "값이 너무 길어요")
    return s


def validate(conn, kind: str, key: str, value):
    """종류별 검사. (key, value) 를 정리해 돌려준다. 틀리면 400 invalid_item."""
    if kind not in KINDS:
        raise _invalid("kind", "없는 종류예요")
    key = (key or "").strip()
    if len(key) > MAX_KEY:
        raise _invalid("key", "이름이 너무 길어요")
    if kind == "note":
        if not isinstance(value, str) or not value.strip():
            raise _invalid("value", "기억할 내용을 넣어 주세요")
        if len(value) > 500:
            raise _invalid("value", "내용이 너무 길어요")
        return key or clock.kst().strftime("%Y-%m-%d"), value.strip()
    if not key:
        raise _invalid("key", "이름을 넣어 주세요")
    if value is True:
        value = None            # "있음"은 항목이 있다는 것으로 충분하다. 화면에 'true' 가 보이지 않게 값은 비운다(null)
    if isinstance(value, str):
        value = value.strip() or None
    if kind in SENSITIVE_KINDS and value is False:
        raise _invalid("value", "지우려면 삭제를 눌러 주세요")
    if kind == "health_condition":
        # key 형식 = health_conditions.id(예: hypertension). 이름(예: '고혈압')이나 대소문자가 달라도 id 로 바꿔 저장한다.
        hit = conn.execute("SELECT id FROM health_conditions WHERE id = ? OR lower(id) = lower(?) OR label = ?", (key, key, key)).fetchone()
        if hit:
            key = hit["id"]
        known = hit
        lim = value.get("limits") if isinstance(value, dict) else None
        if lim is not None:
            if not isinstance(lim, dict) or not lim:
                raise _invalid("value", "제한 값을 다시 확인해 주세요")
            for n, rng in lim.items():
                if n not in NUTRIENTS or not isinstance(rng, dict) or not rng or any(
                        b not in ("max", "min") or not isinstance(x, (int, float)) or isinstance(x, bool) or x < 0 for b, x in rng.items()):
                    raise _invalid("value", "제한 값을 다시 확인해 주세요")
        if not known and lim is None:
            raise _invalid("key", "모르는 건강 상태예요. 제한 값을 함께 넣어 주세요")
    if kind == "recent_preference":
        pol = value.get("polarity") if isinstance(value, dict) else value
        if pol not in ("like", "dislike"):
            raise _invalid("value", "좋아요/싫어요를 골라 주세요")
        value = {"polarity": pol}
    if kind == "price_pref":
        if key not in ("max", "min") or not isinstance(value, int) or isinstance(value, bool) or value <= 0:
            raise _invalid("value", "가격 선호는 max/min 과 원 단위 숫자로 넣어 주세요")
    if kind == "time_pattern":
        slot, _, cat = key.partition(":")
        if slot not in TIME_SLOTS or not cat:
            raise _invalid("key", "시간대 형식은 'lunch:죽' 처럼 넣어 주세요")
    _check_json(value)
    return key, value


# ---------------------------------------------------------------- 쓰기(공통)
def _actor_type(actor, subject_user_id: int) -> str:
    if actor.user_id == subject_user_id:
        return "self"
    return "guardian" if actor.role == "guardian" else "system"


def _insert(conn, user_id: int, kind: str, key: str, value, *, source: str, status: str, by_user_id: int | None,
            actor_type: str, expires_at: str | None = None, evidence: dict | None = None):
    now = clock.now_iso()
    confirmed = status == "confirmed"
    iid = conn.execute(
        """INSERT INTO profile_items(user_id, kind, key, value_json, source, confirm_status, is_sensitive, evidence_json, expires_at,
                                     created_by_user_id, confirmed_by_user_id, confirmed_at, created_at, updated_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (user_id, kind, key, _check_json(value), source, status, 1 if kind in SENSITIVE_KINDS else 0,
         json.dumps(evidence, ensure_ascii=False) if evidence else None, expires_at, by_user_id,
         by_user_id if confirmed else None, now if confirmed else None, now, now)).lastrowid
    row = _row(conn, iid)
    _history(conn, row, "create", after=_snap(row), actor_type=actor_type, actor_user_id=by_user_id)
    return row


def _supersede_older(conn, new_row, *, actor_type: str, by_user_id: int | None) -> int:
    """같은 종류·이름(그리고 좋아함↔싫어함 반대편)의 예전 항목을 superseded 로. 지우지 않는다."""
    kinds = [new_row["kind"]] + ([OPPOSITE[new_row["kind"]]] if new_row["kind"] in OPPOSITE else [])
    rows = conn.execute(
        f"""SELECT * FROM profile_items WHERE user_id = ? AND key = ? AND id <> ? AND deleted_at IS NULL
            AND kind IN ({','.join('?' * len(kinds))}) AND confirm_status NOT IN ('retracted','superseded')""",
        (new_row["user_id"], new_row["key"], new_row["id"], *kinds)).fetchall()
    now = clock.now_iso()
    for r in rows:
        conn.execute("UPDATE profile_items SET confirm_status = 'superseded', superseded_by_id = ?, updated_at = ? WHERE id = ?",
                     (new_row["id"], now, r["id"]))
        _history(conn, r, "supersede", before=_snap(r), after={"superseded_by_id": new_row["id"]},
                 actor_type=actor_type, actor_user_id=by_user_id)
    return len(rows)


def _active_same(conn, user_id: int, kind: str, key: str):
    """같은 kind+key 로 지금 쓰이는(사람이 넣었거나 확정된) 항목. 있으면 새로 만들지 않고 이 줄을 갱신한다(중복 저장 방지)."""
    return conn.execute(
        """SELECT * FROM profile_items WHERE user_id = ? AND kind = ? AND key = ? AND deleted_at IS NULL
           AND confirm_status IN ('confirmed','unconfirmed','self_corrected') ORDER BY id DESC LIMIT 1""",
        (user_id, kind, key)).fetchone()


def _refresh_same(conn, actor, row, value, *, source: str, actor_type: str) -> dict:
    """같은 항목을 다시 저장 = 값·출처·확정 상태를 갱신(이력은 update 로 남는다). 응답 id 는 기존 id."""
    before = _snap(row)
    now = clock.now_iso()
    conn.execute("""UPDATE profile_items SET value_json = ?, source = ?, confirm_status = 'confirmed', confirmed_by_user_id = ?,
                    confirmed_at = ?, updated_at = ? WHERE id = ?""",
                 (_check_json(value), source, actor.user_id, now, now, row["id"]))
    new = _row(conn, row["id"])
    _history(conn, new, "update", before=before, after=_snap(new), actor_type=actor_type, actor_user_id=actor.user_id)
    _supersede_older(conn, new, actor_type=actor_type, by_user_id=actor.user_id)      # 반대편(좋아함↔싫어함)·옛 중복 정리
    audit.audit(conn, "profile.item_update", actor_user_id=actor.user_id, target_type="user", target_id=row["user_id"],
                detail={"item_id": row["id"], "kind": row["kind"], "same_key": True})
    return serialize(new)


def _notify_pending(conn, row) -> None:
    uids = [row["user_id"]] + access.guardians_of(conn, row["user_id"])
    events.emit(conn, "profile.confirmation_needed", user_ids=uids, payload={"item_id": row["id"], "kind": row["kind"]},
                notify=True, title="확인이 필요한 정보가 있어요",
                body="대화에서 나온 정보예요. 맞는지 확인해 주세요" if row["is_sensitive"] else "바뀐 입맛이 맞는지 확인해 주세요")


def require_item(conn, actor, item_id: int, *, action: str, memory_only: bool = False, log: bool = True):
    """항목을 찾고 볼(바꿀) 권한을 확인한다. 없거나 다른 가족 것이면 404."""
    row = _row(conn, item_id)
    if not row or row["deleted_at"]:
        raise errors.not_found("항목을 찾을 수 없어요")
    if memory_only and not is_memory_row(row):
        raise errors.not_found("항목을 찾을 수 없어요")
    # access_log.action 은 view|update|delete|export 만 된다(확정·철회는 update 로 남긴다)
    scope = "health" if row["is_sensitive"] else ("memory" if is_memory_row(row) else "orders")
    access.require_view(conn, actor, row["user_id"], scope, action=action, resource=f"profile_item:{item_id}", log=log)
    return row


def is_memory_row(row) -> bool:
    """대화에서 온 것(노트 또는 LLM 이 낸 항목) = 메모리 화면에 보이는 것."""
    return row["kind"] in MEMORY_KINDS or row["source"] == "llm_inferred"


# ---------------------------------------------------------------- 화면(본인·보호자) 쓰기
def create_item(conn, actor, subject_user_id: int, kind: str, key: str, value) -> dict:
    """POST /api/profile/items. 쓰기 트랜잭션 안에서 부른다. 출처는 서버가 정한다."""
    key, value = validate(conn, kind, key, value)
    if kind in SENSITIVE_KINDS:
        require_health_consent(conn, subject_user_id)
    at = _actor_type(actor, subject_user_id)
    source = "self_stated" if at == "self" else "guardian_entered"
    if kind not in ("note", "recent_preference"):
        same = _active_same(conn, subject_user_id, kind, key)
        if same is not None:
            return _refresh_same(conn, actor, same, value, source=source, actor_type=at)
    expires = None
    if kind == "recent_preference":
        expires = clock.after(timedelta(hours=setting(conn, "recent_preference_hours")))
    row = _insert(conn, subject_user_id, kind, key, value, source=source, status="confirmed", by_user_id=actor.user_id,
                  actor_type=at, expires_at=expires)
    if kind not in ("note", "recent_preference"):
        _supersede_older(conn, row, actor_type=at, by_user_id=actor.user_id)
    audit.audit(conn, "profile.item_create", actor_user_id=actor.user_id, target_type="user", target_id=subject_user_id,
                detail={"item_id": row["id"], "kind": kind})
    return serialize(_row(conn, row["id"]))


def update_item(conn, actor, item_id: int, value, *, memory_only: bool = False) -> dict:
    row = require_item(conn, actor, item_id, action="update", memory_only=memory_only)
    if row["confirm_status"] in INACTIVE_STATUSES:
        raise errors.conflict("item_not_active", "지금은 쓰이지 않는 항목이라 고칠 수 없어요")
    key, value = validate(conn, row["kind"], row["key"], value)
    at = _actor_type(actor, row["user_id"])
    before = _snap(row)
    status = row["confirm_status"]
    source = row["source"]
    if source == "llm_inferred":
        # 사람이 화면에서 고쳤다 = 본인 정정(self_corrected) 또는 보호자 확인. 민감 항목은 LLM 출처로 confirmed 가 될 수 없다(스키마).
        status = "self_corrected" if at == "self" else "confirmed"
        source = "self_stated" if at == "self" else "guardian_entered"
    elif status == "pending_confirmation":
        status = "confirmed"
    now = clock.now_iso()
    conn.execute("""UPDATE profile_items SET value_json = ?, confirm_status = ?, source = ?, updated_at = ?,
                    confirmed_by_user_id = CASE WHEN ? IN ('confirmed','self_corrected') THEN ? ELSE confirmed_by_user_id END,
                    confirmed_at = CASE WHEN ? IN ('confirmed','self_corrected') THEN ? ELSE confirmed_at END WHERE id = ?""",
                 (_check_json(value), status, source, now, status, actor.user_id, status, now, item_id))
    new = _row(conn, item_id)
    _history(conn, new, "update", before=before, after=_snap(new), actor_type=at, actor_user_id=actor.user_id)
    audit.audit(conn, "profile.item_update", actor_user_id=actor.user_id, target_type="user", target_id=row["user_id"],
                detail={"item_id": item_id, "kind": row["kind"]})
    return serialize(new)


def _scrub_and_delete(conn, row, *, actor_type: str, actor_user_id: int | None) -> None:
    """지운 항목은 추천·음성에서 바로 빠진다. 내용(값·근거)과 이력의 값도 지운다(삭제 요청을 지킨다)."""
    now = clock.now_iso()
    conn.execute("UPDATE profile_items SET deleted_at = ?, updated_at = ?, value_json = 'null', evidence_json = NULL WHERE id = ?",
                 (now, now, row["id"]))
    conn.execute("UPDATE profile_item_history SET before_json = NULL, after_json = NULL WHERE item_id = ?", (row["id"],))
    _history(conn, row, "delete", before={"kind": row["kind"]}, actor_type=actor_type, actor_user_id=actor_user_id)


def delete_item(conn, actor, item_id: int, *, memory_only: bool = False) -> None:
    row = require_item(conn, actor, item_id, action="delete", memory_only=memory_only)
    at = _actor_type(actor, row["user_id"])
    _scrub_and_delete(conn, row, actor_type=at, actor_user_id=actor.user_id)
    audit.audit(conn, "profile.item_delete", actor_user_id=actor.user_id, target_type="user", target_id=row["user_id"],
                detail={"item_id": item_id, "kind": row["kind"]})


def confirm_item(conn, actor, item_id: int) -> dict:
    """확인 대기 항목을 본인·보호자가 확정. 민감 항목의 LLM 출처는 확인한 사람의 것으로 바뀐다(근거에 'LLM 제안' 기록)."""
    row = require_item(conn, actor, item_id, action="update")
    if row["confirm_status"] != "pending_confirmation":
        raise errors.conflict("not_pending", "확인을 기다리는 항목이 아니에요")
    at = _actor_type(actor, row["user_id"])
    ev = json.loads(row["evidence_json"]) if row["evidence_json"] else {}
    ev["proposed_by"] = row["source"]
    source = "self_stated" if at == "self" else "guardian_entered"
    now = clock.now_iso()
    conn.execute("""UPDATE profile_items SET confirm_status = 'confirmed', source = ?, evidence_json = ?, confirmed_by_user_id = ?,
                    confirmed_at = ?, updated_at = ? WHERE id = ?""",
                 (source, json.dumps(ev, ensure_ascii=False), actor.user_id, now, now, item_id))
    new = _row(conn, item_id)
    _history(conn, new, "confirm", before=_snap(row), after=_snap(new), actor_type=at, actor_user_id=actor.user_id)
    _supersede_older(conn, new, actor_type=at, by_user_id=actor.user_id)
    audit.audit(conn, "profile.item_confirm", actor_user_id=actor.user_id, target_type="user", target_id=row["user_id"],
                detail={"item_id": item_id, "kind": row["kind"]})
    return serialize(new)


def retract_item(conn, actor, item_id: int) -> dict:
    row = require_item(conn, actor, item_id, action="update")
    if row["confirm_status"] != "pending_confirmation":
        raise errors.conflict("not_pending", "확인을 기다리는 항목이 아니에요")
    at = _actor_type(actor, row["user_id"])
    conn.execute("UPDATE profile_items SET confirm_status = 'retracted', updated_at = ? WHERE id = ?", (clock.now_iso(), item_id))
    new = _row(conn, item_id)
    _history(conn, new, "retract", before=_snap(row), after=_snap(new), actor_type=at, actor_user_id=actor.user_id)
    return serialize(new)


# ---------------------------------------------------------------- 대화(LLM·음성)에서 오는 쓰기
def llm_propose(conn, user_id: int, kind: str, key: str, value=None, *, temporary: bool = False,
                evidence: dict | None = None) -> dict:
    """음성 비서(LLM)가 대화에서 알아낸 것을 제안한다. 쓰기 트랜잭션 안에서 부른다. 돌려주는 값:
    {"item": ProfileItem, "recent": ProfileItem?, "needs_confirmation": bool, "superseded": n}

    - 민감 항목: 동의가 없으면 403 health_consent_required. 있으면 pending_confirmation(막는 쪽은 바로 효력).
      "이제 새우 괜찮아" 처럼 푸는 말은 value=False 로 내고, 확인 전에는 효력이 없다.
    - temporary=True(오늘만): recent_preference + expires_at. 장기 선호는 그대로.
    - 장기 선호(food_like/food_dislike)가 지금 확정된 반대 선호와 부딪히면: 최근 선호를 바로 반영 + 장기 변경은 확인 대기.
    - 그 밖의 일반 항목: unconfirmed(가중치를 낮춰 쓴다).
    """
    if kind == "note":
        raise _invalid("kind", "노트는 memory.llm_add_note 로 넣어요")
    sensitive = kind in SENSITIVE_KINDS
    if sensitive:
        if value is False:
            k = (key or "").strip()
            if not k or len(k) > MAX_KEY:
                raise _invalid("key", "이름을 넣어 주세요")
        else:
            key, value = validate(conn, kind, key, value)
        require_health_consent(conn, user_id)
        if value is not False:
            same = _active_same(conn, user_id, kind, key.strip())
            if same is not None and _value(same) is not False:
                # 이미 확정된 같은 알레르기·건강 항목: 중복 제안을 만들지 않는다
                return {"item": serialize(same), "recent": None, "needs_confirmation": False, "superseded": 0}
        row = _insert(conn, user_id, kind, key.strip(), value, source="llm_inferred", status="pending_confirmation",
                      by_user_id=None, actor_type="llm", evidence=evidence)
        _notify_pending(conn, row)
        return {"item": serialize(row), "recent": None, "needs_confirmation": True, "superseded": 0}

    hours = setting(conn, "recent_preference_hours")
    if temporary:
        pol = "dislike" if kind in ("food_dislike",) else ("like" if kind == "food_like" else None)
        if kind == "recent_preference":
            key, value = validate(conn, kind, key, value)
            pol = value["polarity"]
        if pol is None:
            raise _invalid("kind", "일시 선호는 좋아함/싫어함만 넣을 수 있어요")
        key = (key or "").strip()
        if not key:
            raise _invalid("key", "이름을 넣어 주세요")
        row = _insert(conn, user_id, "recent_preference", key, {"polarity": pol}, source="llm_inferred", status="unconfirmed",
                      by_user_id=None, actor_type="llm", expires_at=clock.after(timedelta(hours=hours)), evidence=evidence)
        return {"item": serialize(row), "recent": None, "needs_confirmation": False, "superseded": 0}

    key, value = validate(conn, kind, key, value)
    if kind in OPPOSITE:
        clash = conn.execute(
            """SELECT * FROM profile_items WHERE user_id = ? AND kind = ? AND key = ? AND deleted_at IS NULL
               AND confirm_status IN ('confirmed','self_corrected')""", (user_id, OPPOSITE[kind], key)).fetchone()
        if clash:
            # 최근 우선: 오늘부터 바로 반영하되 장기 선호 변경은 확인 질문을 기다린다
            recent = _insert(conn, user_id, "recent_preference", key,
                             {"polarity": "like" if kind == "food_like" else "dislike"}, source="llm_inferred",
                             status="unconfirmed", by_user_id=None, actor_type="llm",
                             expires_at=clock.after(timedelta(hours=hours)), evidence=evidence)
            row = _insert(conn, user_id, kind, key, value, source="llm_inferred", status="pending_confirmation",
                          by_user_id=None, actor_type="llm", evidence={**(evidence or {}), "conflicts_with": clash["id"]})
            _notify_pending(conn, row)
            return {"item": serialize(row), "recent": serialize(recent), "needs_confirmation": True, "superseded": 0}
    row = _insert(conn, user_id, kind, key, value, source="llm_inferred", status="unconfirmed", by_user_id=None,
                  actor_type="llm", evidence=evidence)
    n = 0
    old = conn.execute("""SELECT 1 FROM profile_items WHERE user_id = ? AND kind = ? AND key = ? AND id <> ? AND deleted_at IS NULL
                          AND confirm_status IN ('confirmed','self_corrected')""", (user_id, kind, key, row["id"])).fetchone()
    if old:
        # 이미 확정된 같은 항목이 있으면 새 추정은 겹쳐 둘 필요가 없다 — 확정된 것을 그대로 쓴다
        conn.execute("UPDATE profile_items SET confirm_status = 'superseded', superseded_by_id = NULL, updated_at = ? WHERE id = ?",
                     (clock.now_iso(), row["id"]))
    else:
        n = _supersede_older(conn, row, actor_type="llm", by_user_id=None)
    return {"item": serialize(_row(conn, row["id"])), "recent": None, "needs_confirmation": False, "superseded": n}


def llm_confirm(conn, user_id: int, item_id: int):
    """LLM 은 민감 항목을 확정할 수 없다(원문 10.4). 일반 항목도 확인은 사람이 화면에서 한다."""
    raise errors.forbidden("confirmation_required", "이 정보는 본인이나 보호자가 화면에서 확인해야 바뀌어요")


def llm_delete(conn, user_id: int, item_id: int) -> None:
    """대화에서 "그거 잊어 줘". 민감 항목은 지울 수 없다(403 confirmation_required) — 해제 제안은 llm_propose(value=False)."""
    row = _row(conn, item_id)
    if not row or row["deleted_at"] or row["user_id"] != user_id:
        raise errors.not_found("항목을 찾을 수 없어요")
    if row["is_sensitive"]:
        raise errors.forbidden("confirmation_required", "건강·알레르기 정보는 본인이나 보호자가 화면에서 확인해야 바뀌어요")
    _scrub_and_delete(conn, row, actor_type="llm", actor_user_id=None)


def prompt_profile(conn, user_id: int) -> list[dict]:
    """음성 프롬프트에 넣을 항목(지운 것·철회·대체된 것·만료된 것 제외)."""
    now = clock.now_iso()
    return [{"kind": r["kind"], "key": r["key"], "value": _value(r), "confirm_status": r["confirm_status"], "source": r["source"]}
            for r in items_of(conn, user_id) if is_effective(r, now) or r["confirm_status"] == "pending_confirmation"]


# ---------------------------------------------------------------- 행동 기반(반복 기준)
def refresh_behavior_items(conn, user_id: int) -> dict:
    """주문·거절·취소를 세어, 반복 기준 이상인 것만 source=behavior / unconfirmed 항목으로 만든다(원문 10.2).
    기준 미만은 아무것도 만들지 않는다. 사람이 지운(또는 철회한) 행동 항목은 다시 만들지 않는다. 쓰기 트랜잭션 안에서 부른다."""
    n = int(setting(conn, "behavior_repeat_threshold"))
    since = clock.after(timedelta(days=-int(setting(conn, "behavior_window_days"))))
    made = {"category_pref": [], "food_dislike": [], "time_pattern": []}
    done_statuses = "('canceled','approval_rejected','approval_expired','payment_failed','store_rejected')"
    cats = conn.execute(
        f"""SELECT oi.food_category AS k, count(DISTINCT o.id) AS c FROM orders o JOIN order_items oi ON oi.order_id = o.id
            WHERE o.user_id = ? AND o.created_at >= ? AND o.status NOT IN {done_statuses} AND oi.food_category IS NOT NULL
            GROUP BY oi.food_category HAVING c >= ?""", (user_id, since, n)).fetchall()
    slots = conn.execute(
        f"""SELECT o.created_at AS at, oi.food_category AS k FROM orders o JOIN order_items oi ON oi.order_id = o.id
            WHERE o.user_id = ? AND o.created_at >= ? AND o.status NOT IN {done_statuses} AND oi.food_category IS NOT NULL""",
        (user_id, since)).fetchall()
    slot_count: dict = {}
    for r in slots:
        k = f"{time_slot(clock.kst(clock.parse(r['at'])).hour)}:{r['k']}"
        slot_count[k] = slot_count.get(k, 0) + 1
    rejects = conn.execute(
        """SELECT m.name AS k, count(*) AS c FROM recommendation_feedback f JOIN menus m ON m.id = f.menu_id
           WHERE f.user_id = ? AND f.created_at >= ? AND f.action IN ('rejected','canceled') GROUP BY m.name HAVING c >= ?""",
        (user_id, since, n)).fetchall()
    wanted = [("category_pref", r["k"], r["c"]) for r in cats] + [("food_dislike", r["k"], r["c"]) for r in rejects] \
        + [("time_pattern", k, c) for k, c in slot_count.items() if c >= n]
    for kind, key, count in wanted:
        if len(key) > MAX_KEY:
            continue
        ex = conn.execute("SELECT * FROM profile_items WHERE user_id = ? AND kind = ? AND key = ? ORDER BY id DESC LIMIT 1",
                          (user_id, kind, key)).fetchone()
        if ex and (ex["deleted_at"] or ex["confirm_status"] in INACTIVE_STATUSES or ex["source"] != "behavior"):
            continue        # 사람이 지웠거나 철회했거나, 이미 사람이 넣은 항목이 있다
        if ex:
            conn.execute("UPDATE profile_items SET evidence_json = ?, updated_at = ? WHERE id = ?",
                         (json.dumps({"count": count, "threshold": n}), clock.now_iso(), ex["id"]))
            continue
        if kind == "food_dislike" and conn.execute(
                """SELECT 1 FROM profile_items WHERE user_id = ? AND kind = 'food_like' AND key = ? AND deleted_at IS NULL
                   AND confirm_status IN ('confirmed','self_corrected')""", (user_id, key)).fetchone():
            continue        # 본인이 좋아한다고 확정한 것을 행동만으로 뒤집지 않는다
        _insert(conn, user_id, kind, key, True, source="behavior", status="unconfirmed", by_user_id=None, actor_type="system",
                evidence={"count": count, "threshold": n})
        made[kind].append(key)
    return made


def time_slot(hour_kst: int) -> str:
    if 5 <= hour_kst < 10:
        return "breakfast"
    if 10 <= hour_kst < 15:
        return "lunch"
    if 15 <= hour_kst < 21:
        return "dinner"
    return "late"
