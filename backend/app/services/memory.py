"""대화 메모리 — 계약 16절 `/api/memory`. 소유: personalization-engineer(memory-curator 역할).

옛 음성 비서(legacy/voice/assistant/neulbab/memory.py)의 나눔을 이어 쓴다:
- 핵심 사실(profile) → profile_items 의 각 종류(services/personalization.py)
- 날짜 노트(notes) → profile_items kind='note', key = 한국 날짜(YYYY-MM-DD)
갱신은 추가/삭제/설정 연산으로만 한다(통째로 다시 쓰지 않는다). 지금 한 말이 옛 메모리보다 우선한다.

메모리 화면에 보이는 것 = 노트 + 대화(LLM)에서 온 항목(source=llm_inferred).
건강·알레르기는 보호자 설정이 기준이고, 노트에는 건강 정보를 근거 없이 넣지 않는다(llm_add_note 가 거른다).
"""
from __future__ import annotations

from ..core import audit, clock, errors
from . import personalization as P

HEALTH_WORDS = ("알레르기", "알러지", "알르레기", "당뇨", "혈압", "혈당", "신장", "콩팥", "투석", "암 ", "항암", "질환", "처방",
                "복용", "약을", "약 먹", "수술", "입원", "병원", "치매", "뇌졸중", "중풍")
MAX_NOTES_IN_PROMPT = 15        # 옛 NOTES_IN_CONTEXT


def _memory_where() -> str:
    return "(kind = 'note' OR source = 'llm_inferred')"


def list_notes(conn, user_id: int, *, limit: int = 30, before: int | None = None) -> dict:
    limit = max(1, min(int(limit or 30), 100))
    sql = f"SELECT * FROM profile_items WHERE user_id = ? AND deleted_at IS NULL AND {_memory_where()}"
    params: list = [user_id]
    if before:
        sql += " AND id < ?"
        params.append(before)
    rows = conn.execute(sql + " ORDER BY id DESC LIMIT ?", (*params, limit + 1)).fetchall()
    now = clock.now_iso()
    return {"notes": [P.serialize(r, now) for r in rows[:limit]], "has_more": len(rows) > limit}


def delete_all(conn, actor, user_id: int) -> int:
    """본인의 대화 메모리 전체 삭제. 노트와 LLM 이 낸 일반 항목을 지운다.
    LLM 이 낸 민감 항목(확인 대기 중인 알레르기 등)은 남긴다 — 막는 정보를 한 번에 풀지 않는다. 화면에서 하나씩 철회한다."""
    rows = conn.execute(f"SELECT * FROM profile_items WHERE user_id = ? AND deleted_at IS NULL AND {_memory_where()} AND is_sensitive = 0",
                        (user_id,)).fetchall()
    for r in rows:
        P._scrub_and_delete(conn, r, actor_type="self", actor_user_id=actor.user_id)
    audit.audit(conn, "memory.delete_all", actor_user_id=actor.user_id, target_type="user", target_id=user_id,
                detail={"deleted": len(rows)})
    return len(rows)


def looks_health_related(text: str) -> bool:
    t = text or ""
    return any(w in t for w in HEALTH_WORDS)


def llm_add_note(conn, user_id: int, text: str, *, evidence: dict | None = None) -> dict:
    """음성 비서가 대화에서 기억할 짧은 문장을 더한다(추가 연산). 쓰기 트랜잭션 안에서 부른다.
    건강·질환·알레르기로 보이는 문장은 노트로 넣지 않는다(400 use_profile_item) — 민감 항목 제안(personalization.llm_propose)으로
    보내야 동의 확인·보호자 확인 절차를 거친다."""
    if looks_health_related(text):
        raise errors.bad_request("use_profile_item", "건강·알레르기 이야기는 메모로 남기지 않고, 확인 절차를 거쳐 저장해요")
    key, value = P.validate(conn, "note", "", text)
    row = P._insert(conn, user_id, "note", key, value, source="llm_inferred", status="unconfirmed", by_user_id=None,
                    actor_type="llm", evidence=evidence)
    return P.serialize(row)


def prompt_notes(conn, user_id: int, n: int = MAX_NOTES_IN_PROMPT) -> list[dict]:
    """음성 프롬프트에 넣을 최근 노트(지운 것 제외, 오래된 것이 앞)."""
    rows = conn.execute("""SELECT * FROM profile_items WHERE user_id = ? AND kind = 'note' AND deleted_at IS NULL
                           AND confirm_status NOT IN ('retracted','superseded') ORDER BY id DESC LIMIT ?""", (user_id, n)).fetchall()
    return [{"date": r["key"], "text": P._value(r)} for r in reversed(rows)]
