"""음성 툴 계약 v1.0 (docs/voice/tool_contract.md) 의 실행부.

- 툴은 LLM 이 고르고, 여기서는 **로그인한 사용자의 세션으로 계약 API 를 부르기만** 한다(platform.py).
  권한·금액·한도·알레르기·주문 상태는 서버가 정하고, 여기서는 그 값을 쉬운 문장으로 읽어 줄 뿐이다.
- 쓰기는 두 단계: `prepare_*` 가 서버 확인 번호를 받고 확인 질문을 만든다 → 사용자가 "네" → 세션이 짝 툴(`commit`)을 부른다.
  짝 툴(place_order, cancel_order, respond_approval, apply_settings_change)은 **LLM 에게 보이지 않는다**. 세션만 부를 수 있다.
- 툴 결과 봉투: 성공 `{"ok": true, "data": {...}, "say": "..."}` / 실패 `{"ok": false, "error": {"code", "message"}}`.
  세션 전용 칸: `confirm`(확인 번호 — LLM 에게 넘기기 전에 뺀다), `changed`, `ui`.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any, Callable

from ..core import errors
from . import confirmations
from .platform import ApiResult, Platform

CONTRACT_VERSION = "1.0.0"
NO_INFO = "확인된 정보가 없어요"

# ------------------------------------------------------------------ 툴 정의(역할별)
_ID = {"type": "integer", "minimum": 1}
_ORDER_ID = {"type": "string", "pattern": "^ord_[A-Za-z0-9_-]{4,64}$", "description": "주문 id(ord_…). 없으면 진행 중인 주문"}
_FOR = {"type": "integer", "minimum": 1, "description": "보호자가 가족 구성원 대신 할 때 그 구성원의 user_id(get_context 의 members)"}
SCREENS = ("home", "recommendations", "order_status", "orders", "approvals", "notifications", "settings", "help")

TOOLS: list[dict] = [
    {"name": "get_context", "roles": ["senior", "guardian"], "kind": "read",
     "description": "지금 말하는 사람(역할·이름), 가족 구성원, 진행 중인 주문, 음성 안내 속도를 읽는다. 대화를 시작할 때 먼저 부른다.",
     "parameters": {"type": "object", "properties": {}, "additionalProperties": False}},
    {"name": "get_recommendations", "roles": ["senior", "guardian"], "kind": "read",
     "description": "서버가 고른 추천 메뉴(최대 3개, include_more 면 더). 알레르기·한도·영업·지역 검사를 서버가 이미 했다.",
     "parameters": {"type": "object", "properties": {"include_more": {"type": "boolean"}, "for_user_id": _FOR},
                    "additionalProperties": False}},
    {"name": "search_restaurants", "roles": ["guardian"], "kind": "read",
     "description": "음식점 검색(보호자만 — 어르신은 추천만 쓴다, D28). 입점 준비 중(candidate) 가게는 주문할 수 없다.",
     "parameters": {"type": "object", "properties": {"q": {"type": "string", "maxLength": 40},
                                                     "orderable_only": {"type": "boolean"}}, "additionalProperties": False}},
    {"name": "search_menus", "roles": ["guardian"], "kind": "read",
     "description": "메뉴 검색(보호자만). 메뉴마다 서버가 판단한 주문 가능 여부와 이유가 있다.",
     "parameters": {"type": "object", "properties": {"q": {"type": "string", "minLength": 1, "maxLength": 40}},
                    "required": ["q"], "additionalProperties": False}},
    {"name": "get_menu_detail", "roles": ["senior", "guardian"], "kind": "read",
     "description": "메뉴 하나의 가격·설명·알레르기 정보·주문 가능 여부. 정보가 없으면 없다고 말한다.",
     "parameters": {"type": "object", "properties": {"menu_id": _ID, "for_user_id": _FOR}, "required": ["menu_id"],
                    "additionalProperties": False}},
    {"name": "get_spending_limit", "roles": ["senior", "guardian"], "kind": "read",
     "description": "남은 결제 한도와 승인 기준(서버 계산). 보호자는 for_user_id 로 구성원 것을 본다.",
     "parameters": {"type": "object", "properties": {"for_user_id": _FOR}, "additionalProperties": False}},
    {"name": "prepare_order", "roles": ["senior", "guardian"], "kind": "prepare", "commit": "place_order",
     "description": "주문 준비: 메뉴를 담고 서버가 계산한 합계·한도·승인 필요 여부로 확인 질문을 만든다. 주문은 사용자가 '네'라고 한 뒤에만 들어간다.",
     "parameters": {"type": "object", "properties": {"menu_id": _ID, "quantity": {"type": "integer", "minimum": 1, "maximum": 20},
                                                     "for_user_id": _FOR}, "required": ["menu_id"], "additionalProperties": False}},
    {"name": "get_order_status", "roles": ["senior", "guardian"], "kind": "read",
     "description": "주문의 지금 상태(서버에 저장된 상태). order_id 가 없으면 진행 중인 주문, 없으면 가장 최근 주문.",
     "parameters": {"type": "object", "properties": {"order_id": _ORDER_ID, "for_user_id": _FOR}, "additionalProperties": False}},
    {"name": "prepare_cancel", "roles": ["senior", "guardian"], "kind": "prepare", "commit": "cancel_order",
     "description": "주문 취소 준비: 취소할 수 있는 단계인지 서버 값으로 보고 확인 질문을 만든다.",
     "parameters": {"type": "object", "properties": {"order_id": _ORDER_ID, "for_user_id": _FOR}, "additionalProperties": False}},
    {"name": "acknowledge_arrival", "roles": ["senior"], "kind": "write",
     "description": "도착한 음식을 받았다고 알린다(\"받았어요\").",
     "parameters": {"type": "object", "properties": {"order_id": _ORDER_ID}, "additionalProperties": False}},
    {"name": "rate_order", "roles": ["senior", "guardian"], "kind": "write",
     "description": "드신 주문에 별점(0~5개, 0도 됨)을 남긴다. 돈이 오가지 않아 확인 질문 없이 바로 저장한다(D32). "
                    "order_id 가 없으면 아직 별점을 안 준 가장 최근 주문. 사용자가 숫자를 말했을 때만 부른다.",
     "parameters": {"type": "object", "properties": {"order_id": _ORDER_ID, "stars": {"type": "integer", "minimum": 0, "maximum": 5}},
                    "required": ["stars"], "additionalProperties": False}},
    {"name": "list_orders", "roles": ["senior", "guardian"], "kind": "read",
     "description": "최근 주문 목록.",
     "parameters": {"type": "object", "properties": {"limit": {"type": "integer", "minimum": 1, "maximum": 10},
                                                     "for_user_id": _FOR}, "additionalProperties": False}},
    {"name": "list_notifications", "roles": ["senior", "guardian"], "kind": "read",
     "description": "최근 알림.",
     "parameters": {"type": "object", "properties": {"limit": {"type": "integer", "minimum": 1, "maximum": 10}},
                    "additionalProperties": False}},
    {"name": "get_approval_status", "roles": ["senior", "guardian"], "kind": "read",
     "description": "보호자 승인 요청의 상태. 보호자는 대기 중인 요청 목록, 어르신은 진행 중인 주문의 승인 상태.",
     "parameters": {"type": "object", "properties": {"approval_id": {"type": "string", "pattern": "^apr_[A-Za-z0-9_-]{4,64}$"}},
                    "additionalProperties": False}},
    {"name": "prepare_approval_response", "roles": ["guardian"], "kind": "prepare", "commit": "respond_approval",
     "description": "보호자: 승인 요청에 허락/거절 준비. 확인 질문을 만든다.",
     "parameters": {"type": "object", "properties": {
         "approval_id": {"type": "string", "pattern": "^apr_[A-Za-z0-9_-]{4,64}$"},
         "decision": {"type": "string", "enum": ["approve", "reject"]},
         "reason_code": {"type": "string", "enum": ["not_meal_time", "already_ate", "too_expensive", "etc"]}},
         "required": ["approval_id", "decision"], "additionalProperties": False}},
    {"name": "get_settings", "roles": ["senior", "guardian"], "kind": "read",
     "description": "화면·음성 설정(글자 크기, 버튼 크기, 음성 안내 속도).",
     "parameters": {"type": "object", "properties": {"for_user_id": _FOR}, "additionalProperties": False}},
    {"name": "prepare_settings_change", "roles": ["senior", "guardian"], "kind": "prepare", "commit": "apply_settings_change",
     "description": "화면·음성 설정 바꾸기 준비. 건강·알레르기 정보는 음성으로 바꾸지 않는다(화면에서 본인·보호자가 확인).",
     "parameters": {"type": "object", "properties": {
         "voice_rate": {"type": "number", "enum": [0.8, 1.0, 1.2]},
         "font_scale": {"type": "number", "enum": [1.0, 1.25, 1.5]},
         "button_scale": {"type": "number", "enum": [1.0, 1.2, 1.47]},
         "for_user_id": _FOR}, "additionalProperties": False}},
    {"name": "open_screen", "roles": ["senior", "guardian"], "kind": "ui",
     "description": "휴대폰 화면을 옮기자고 제안한다(서버를 바꾸지 않음).",
     "parameters": {"type": "object", "properties": {"screen": {"type": "string", "enum": list(SCREENS)}, "order_id": _ORDER_ID},
                    "required": ["screen"], "additionalProperties": False}},
    # ---- 세션 전용(확인 뒤 실행). LLM 에게 보이지 않는다.
    {"name": "place_order", "roles": ["senior", "guardian"], "kind": "commit", "description": "확인된 주문 넣기",
     "parameters": {"type": "object", "properties": {}, "additionalProperties": False}},
    {"name": "cancel_order", "roles": ["senior", "guardian"], "kind": "commit", "description": "확인된 취소",
     "parameters": {"type": "object", "properties": {}, "additionalProperties": False}},
    {"name": "respond_approval", "roles": ["guardian"], "kind": "commit", "description": "확인된 승인 응답",
     "parameters": {"type": "object", "properties": {}, "additionalProperties": False}},
    {"name": "apply_settings_change", "roles": ["senior", "guardian"], "kind": "commit", "description": "확인된 설정 변경",
     "parameters": {"type": "object", "properties": {}, "additionalProperties": False}},
]
TOOL_BY_NAME = {t["name"]: t for t in TOOLS}
COMMIT_KIND = {"place_order": "order", "cancel_order": "cancel", "respond_approval": "approval_response",
               "apply_settings_change": "settings_change"}

# 오류 코드 → 읽어 줄 말(서버 message 가 없을 때만). 코드는 API 계약의 것을 그대로 쓴다.
ERROR_SAY = {
    "backend_unavailable": "그 기능은 아직 준비 중이에요. 화면을 눌러 주세요",
    "invalid_argument": "말씀을 잘 알아듣지 못했어요. 다시 한 번 말씀해 주세요",
    "unknown_tool": "그건 제가 도와드릴 수 없는 일이에요",
    "wrong_role": "그건 이 계정으로는 할 수 없는 일이에요",
    "forbidden_role": "그건 이 계정으로는 할 수 없는 일이에요",
    "not_found": "찾을 수 없어요",
    "no_order": "진행 중이거나 최근에 한 주문이 없어요",
    "no_member": "어느 가족분 것인지 알려 주세요",
    "confirmation_invalid": "확인 시간이 지났거나 이미 처리했어요. 처음부터 다시 말씀해 주세요",
    "confirmation_stale": "그 사이에 내용이 바뀌었어요. 다시 말씀해 주세요",
    "cannot_cancel": "음식을 만들기 시작해서 앱에서는 취소할 수 없어요. 문의를 남기거나 보호자에게 도움을 요청해 주세요",
    "approval_not_pending": "이미 처리했거나 시간이 지난 요청이에요",
    "settings_health_not_by_voice": "건강·알레르기 정보는 말로 바꾸지 않아요. 화면에서 확인하고 바꿔 주세요",
    "link_not_active": "아직 가족 연결이 끝나지 않았어요",
    "review_exists": "이 주문에는 이미 별점을 주셨어요",
    "no_pending_review": "별점을 드릴 주문이 없어요",
    "order_not_completed": "음식을 받은 뒤에 별점을 줄 수 있어요",
}


def schemas_for(role: str, *, include_commit: bool = False) -> list[dict]:
    """역할에 열린 툴(LLM 에게 줄 것). 짝 툴(commit)은 기본으로 빠진다."""
    return [{"name": t["name"], "description": t["description"], "parameters": t["parameters"]}
            for t in TOOLS if role in t["roles"] and (include_commit or t["kind"] != "commit")]


# ------------------------------------------------------------------ 말 만들기 도우미
def won(n) -> str:
    return f"{int(n):,}원" if isinstance(n, (int, float)) and not isinstance(n, bool) else "가격 확인 안 됨"


def allergy_text(menu: dict) -> str:
    """서버의 AllergyCheck 를 그대로 읽는다. '안전해요'라고 하지 않는다(헌장 2-5)."""
    ac = menu.get("allergy_check") or {}
    res = ac.get("result")
    if res == "blocked":
        matched = ", ".join(ac.get("matched") or []) or "등록된 알레르기"
        return f"등록된 알레르기({matched})와 겹쳐서 드실 수 없어요"
    if res == "not_listed":
        return "가게가 알린 재료 기준으로는 등록된 알레르기와 겹치지 않아요"
    return "알레르기 정보가 확인되지 않았어요"


def _items_text(items) -> str:
    parts = []
    for it in items or []:
        q = it.get("quantity") or 1
        parts.append(f"{it.get('name') or '메뉴'} {q}개")
    return ", ".join(parts) or "메뉴"


def _short_menu(m: dict) -> dict:
    r = m.get("restaurant") or {}
    tp = m.get("total_preview") or {}
    return {"menu_id": m.get("id"), "name": m.get("name"), "restaurant_name": r.get("name") or m.get("restaurant_name"),
            "price": m.get("price"), "total_with_delivery": tp.get("total_amount"), "reason": m.get("reason"),
            "orderable": m.get("orderable"), "not_orderable_reason": m.get("not_orderable_reason"),
            "allergy": allergy_text(m)}


def _short_order(o: dict) -> dict:
    return {"order_id": o.get("id"), "status": o.get("status"), "status_label": o.get("status_label"),
            "restaurant_name": (o.get("restaurant") or {}).get("name"), "items": _items_text(o.get("items")),
            "total": (o.get("amounts") or {}).get("total_amount"), "via": o.get("via"),
            "is_active": o.get("is_active"), "created_at": o.get("created_at")}


def _cart_fingerprint(cart: dict) -> dict:
    """장바구니에서 '확인한 내용'에 해당하는 것(바뀌면 다시 확인)."""
    return {"id": cart.get("id"), "for_user_id": cart.get("for_user_id"),
            "restaurant": (cart.get("restaurant") or {}).get("id"),
            "items": [(i.get("menu_id"), i.get("quantity"), i.get("line_amount")) for i in cart.get("items") or []],
            "amounts": cart.get("amounts"), "fulfillment": cart.get("fulfillment"),
            "requires_approval": (cart.get("limit") or {}).get("requires_approval")}


def ok(data: dict | None = None, say: str = "", **extra) -> dict:
    env = {"ok": True, "data": data or {}, "say": say}
    env.update({k: v for k, v in extra.items() if v is not None})
    return env


def fail(code: str, message: str | None = None, **extra) -> dict:
    env = {"ok": False, "error": {"code": code, "message": message or ERROR_SAY.get(code) or "요청을 처리하지 못했어요"}}
    env.update(extra)
    return env


def from_api(res: ApiResult) -> dict:
    code = res.error_code or "error"
    msg = None if res.missing else res.error_message
    return fail(code, msg or ERROR_SAY.get(code))


@dataclass
class Speaker:
    """말하는 사람(서버 세션에서 읽은 값 — 브라우저가 보낸 값이 아니다)."""
    user_id: int
    role: str
    display_name: str


class Toolbox:
    def __init__(self, platform: Platform, speaker: Speaker, conn_factory: Callable[[], Any], *, confirm_ttl_sec: int = 120):
        self.p, self.me, self.conn_factory, self.ttl = platform, speaker, conn_factory, confirm_ttl_sec

    # -------------------------------------------------------------- 공통
    def schemas(self) -> list[dict]:
        return schemas_for(self.me.role)

    def allowed(self, name: str) -> bool:
        t = TOOL_BY_NAME.get(name)
        return bool(t and self.me.role in t["roles"])

    async def call(self, name: str, args: dict | None = None) -> dict:
        """LLM 이 고른 툴. 짝 툴(commit)은 여기서 부를 수 없다."""
        t = TOOL_BY_NAME.get(name)
        if not t or t["kind"] == "commit":
            return fail("unknown_tool")
        if self.me.role not in t["roles"]:
            return fail("wrong_role")
        args = dict(args or {})
        bad = _validate(t["parameters"], args)
        if bad:
            return fail("invalid_argument", detail=bad)
        if "for_user_id" in args and self.me.role != "guardian":
            return fail("wrong_role")
        try:
            return await getattr(self, "_t_" + name)(**args)
        except errors.ApiError as exc:
            return fail(exc.code, exc.message)

    async def commit(self, name: str, token: str) -> dict:
        """세션이 사용자의 '네'를 받은 뒤에만 부른다. 확인 번호는 서버(DB)가 검증한다."""
        t = TOOL_BY_NAME.get(name)
        if not t or t["kind"] != "commit" or self.me.role not in t["roles"]:
            return fail("unknown_tool")
        try:
            return await getattr(self, "_c_" + name)(token)
        except errors.ApiError as exc:
            return fail(exc.code, exc.message)

    def _prepare(self, kind: str, payload: dict, state: dict) -> str:
        conn = self.conn_factory()
        try:
            return confirmations.prepare(conn, self.me.user_id, kind, payload, confirmations.state_hash(state), "voice", self.ttl)
        finally:
            conn.close()

    def _consume(self, token: str, kind: str, state: dict | None) -> dict:
        conn = self.conn_factory()
        try:
            return confirmations.consume(conn, self.me.user_id, token, kind,
                                         state_hash=None if state is None else confirmations.state_hash(state))
        finally:
            conn.close()

    def _pending(self, token: str, kind: str) -> dict:
        """확인 번호가 준비 때 묶어 둔 내용(쓰지 않고 읽기만). 없거나 남의 것이면 409 confirmation_invalid."""
        conn = self.conn_factory()
        try:
            row = conn.execute("SELECT payload_json FROM action_confirmations WHERE token_hash = ? AND user_id = ? AND kind = ?",
                               (hashlib.sha256((token or "").encode()).hexdigest(), self.me.user_id, kind)).fetchone()
        finally:
            conn.close()
        if not row:
            raise confirmations.invalid()
        return json.loads(row["payload_json"])

    @staticmethod
    def _idem(token: str, what: str) -> str:
        return "voice-" + what + "-" + hashlib.sha256(token.encode()).hexdigest()[:40]

    def _for(self, for_user_id) -> dict:
        return {"for_user_id": for_user_id} if for_user_id else {}

    async def _member_id(self, user_id: int) -> int | None:
        r = await self.p.request("GET", "/api/family")
        if not r.ok:
            return None
        for m in (r.body or {}).get("members") or []:
            if m.get("user_id") == user_id:
                return m.get("id")
        return None

    async def _find_order(self, order_id: str | None, for_user_id: int | None = None):
        """(주문 dict, 오류 봉투). order_id 가 없으면 진행 중인 주문 → 없으면 가장 최근 주문."""
        if order_id:
            r = await self.p.request("GET", f"/api/orders/{order_id}")
            return ((r.body or {}).get("order"), None) if r.ok else (None, from_api(r))
        r = await self.p.request("GET", "/api/orders/active", params=self._for(for_user_id))
        if not r.ok:
            return None, from_api(r)
        orders = (r.body or {}).get("orders") or []
        if not orders:
            r = await self.p.request("GET", "/api/orders", params={"limit": 1, **self._for(for_user_id)})
            if not r.ok:
                return None, from_api(r)
            orders = (r.body or {}).get("orders") or []
            if not orders:
                return None, fail("no_order")
            r = await self.p.request("GET", f"/api/orders/{orders[0]['id']}")
            return ((r.body or {}).get("order"), None) if r.ok else (None, from_api(r))
        return orders[0], None

    # -------------------------------------------------------------- 읽기
    async def _t_get_context(self) -> dict:
        me = await self.p.request("GET", "/api/me")
        if not me.ok:
            return from_api(me)
        body = me.body or {}
        data = {"role": body["user"]["role"], "display_name": body["user"]["display_name"],
                "voice_rate": (body.get("ui_settings") or {}).get("voice_rate"),
                "family_linked": bool(body.get("family") and (body["family"].get("link_status") in (None, "active"))),
                "contract_version": CONTRACT_VERSION, "is_test": True}
        if self.me.role == "guardian":
            fam = await self.p.request("GET", "/api/family")
            data["members"] = [{"user_id": m.get("user_id"), "display_name": m.get("display_name"), "member_role": m.get("member_role"),
                                "status": m.get("status")} for m in ((fam.body or {}).get("members") or [])] if fam.ok else None
        act = await self.p.request("GET", "/api/orders/active")
        data["active_orders"] = [_short_order(o) for o in (act.body or {}).get("orders") or []] if act.ok else None
        return ok(data)

    async def _t_get_recommendations(self, include_more: bool = False, for_user_id: int | None = None) -> dict:
        params = self._for(for_user_id)
        if include_more:
            params["include_more"] = "true"
        r = await self.p.request("GET", "/api/recommendations", params=params)
        if not r.ok:
            return from_api(r)
        b = r.body or {}
        cards = [_short_menu(m) for m in b.get("cards") or []]
        more = [_short_menu(m) for m in b.get("more") or []] if include_more else []
        data = {"menus": cards, "more_menus": more, "health_note": b.get("health_note"), "disclaimer": b.get("disclaimer"),
                "zero_result_reason": b.get("zero_result_reason")}
        if not cards:
            return ok(data, "지금 추천할 수 있는 메뉴가 없어요")
        names = ", ".join(f"{c['restaurant_name'] or ''} {c['name']}".strip() for c in cards)
        return ok(data, f"추천 메뉴는 {names}예요")

    async def _t_search_restaurants(self, q: str = "", orderable_only: bool = False) -> dict:
        params = {"limit": 10}
        if q:
            params["q"] = q
        if orderable_only:
            params["orderable"] = "true"
        r = await self.p.request("GET", "/api/restaurants", params=params)
        if not r.ok:
            return from_api(r)
        rs = [{"restaurant_id": x.get("id"), "name": x.get("name"), "status_label": x.get("status_label"),
               "orderable": x.get("orderable"), "not_orderable_reason": x.get("not_orderable_reason"),
               "delivery_fee": x.get("delivery_fee")} for x in (r.body or {}).get("restaurants") or []]
        return ok({"restaurants": rs}, "" if rs else "찾는 음식점이 없어요")

    async def _t_search_menus(self, q: str) -> dict:
        r = await self.p.request("GET", "/api/search", params={"q": q, "limit": 10})
        if not r.ok:
            return from_api(r)
        ms = [_short_menu(m) for m in (r.body or {}).get("menus") or []]
        return ok({"menus": ms}, "" if ms else "찾는 메뉴가 없어요")

    async def _t_get_menu_detail(self, menu_id: int, for_user_id: int | None = None) -> dict:
        r = await self.p.request("GET", f"/api/menus/{menu_id}", params=self._for(for_user_id))
        if not r.ok:
            return from_api(r)
        m = (r.body or {}).get("menu") or {}
        rest = (r.body or {}).get("restaurant") or {}
        data = {"menu_id": m.get("id"), "name": m.get("name"), "restaurant_name": rest.get("name"),
                "price": m.get("price"), "description": m.get("description"), "orderable": m.get("orderable"),
                "not_orderable_reason": m.get("not_orderable_reason"), "allergy": allergy_text(m),
                "nutrition": m.get("nutrition"), "health_check": m.get("health_check")}
        parts = [f"{m.get('name')}은 {won(m.get('price'))}이에요" if m.get("price") is not None else f"{m.get('name')}은 가격이 확인되지 않았어요",
                 allergy_text(m)]
        if m.get("orderable") is False:
            parts.append("지금은 주문할 수 없어요")
        return ok(data, ". ".join(parts))

    async def _t_get_spending_limit(self, for_user_id: int | None = None) -> dict:
        if self.me.role == "guardian":
            if not for_user_id:
                return fail("no_member")
            mid = await self._member_id(for_user_id)
            if not mid:
                return fail("not_found")
            r = await self.p.request("GET", f"/api/family/members/{mid}/limits")
        else:
            r = await self.p.request("GET", "/api/limits/me")
        if not r.ok:
            return from_api(r)
        st = (r.body or {}).get("status")
        if not st:
            return ok({"status": None}, "정해진 결제 한도 정보가 없어요")
        parts = []
        for key, label in (("daily", "오늘"), ("weekly", "이번 주"), ("monthly", "이번 달")):
            v = st.get(key)
            if isinstance(v, dict) and v.get("remaining") is not None:
                parts.append(f"{label} 남은 한도는 {won(v['remaining'])}")
        if st.get("per_order_max") is not None:
            parts.append(f"한 번에 {won(st['per_order_max'])}까지")
        if st.get("paused"):
            parts.append("지금은 보호자님이 결제를 잠시 멈춰 두셨어요")
        return ok({"status": st}, (", ".join(parts) + "예요") if parts else "정해진 결제 한도가 없어요")

    async def _t_get_order_status(self, order_id: str | None = None, for_user_id: int | None = None) -> dict:
        o, err = await self._find_order(order_id, for_user_id)
        if err:
            return err
        data = _short_order(o)
        data.update({"status_desc": o.get("status_desc"), "est_ready_at": o.get("est_ready_at"), "cancel_mode": o.get("cancel_mode"),
                     "approval": o.get("approval"), "acknowledged_at": o.get("acknowledged_at"), "is_test": o.get("is_test", True)})
        say = f"{data['restaurant_name'] or ''} {data['items']} 주문은 지금 '{o.get('status_label') or o.get('status')}' 상태예요".strip()
        if o.get("status_desc"):
            say += ". " + o["status_desc"]
        if o.get("is_active") and not o.get("est_ready_at") and not o.get("est_arrival_at"):
            say += ". 도착 예상 시각은 " + NO_INFO
        return ok(data, say + ". 테스트 주문이에요")

    async def _t_list_orders(self, limit: int = 5, for_user_id: int | None = None) -> dict:
        r = await self.p.request("GET", "/api/orders", params={"limit": limit, **self._for(for_user_id)})
        if not r.ok:
            return from_api(r)
        orders = [_short_order(o) for o in (r.body or {}).get("orders") or []]
        return ok({"orders": orders}, "" if orders else "주문 기록이 없어요")

    async def _t_list_notifications(self, limit: int = 5) -> dict:
        r = await self.p.request("GET", "/api/notifications", params={"limit": limit})
        if not r.ok:
            return from_api(r)
        b = r.body or {}
        ns = [{"title": n.get("title"), "body": n.get("body"), "type": n.get("type"), "created_at": n.get("created_at"),
               "read": n.get("read")} for n in b.get("notifications") or []]
        return ok({"notifications": ns, "unread_count": b.get("unread_count")}, "" if ns else "새 알림이 없어요")

    async def _t_get_approval_status(self, approval_id: str | None = None) -> dict:
        if approval_id:
            r = await self.p.request("GET", f"/api/approvals/{approval_id}")
            if not r.ok:
                return from_api(r)
            a = (r.body or {}).get("approval") or {}
            return ok({"approvals": [a]}, _approval_say(a))
        if self.me.role == "guardian":
            r = await self.p.request("GET", "/api/approvals", params={"status": "pending"})
            if not r.ok:
                return from_api(r)
            aps = (r.body or {}).get("approvals") or []
            data = {"approvals": [{"approval_id": a.get("id"), "requester": (a.get("requester") or {}).get("display_name"),
                                   "restaurant": (a.get("restaurant") or {}).get("name"), "items": _items_text(a.get("items")),
                                   "amount": a.get("amount"), "expires_at": a.get("expires_at"), "status": a.get("status")} for a in aps]}
            if not aps:
                return ok(data, "기다리는 승인 요청이 없어요")
            return ok(data, f"기다리는 승인 요청이 {len(aps)}건 있어요. " + _approval_say(aps[0]))
        o, err = await self._find_order(None)
        if err:
            return err
        a = o.get("approval")
        if not a:
            return ok({"approval": None}, "보호자 승인이 필요한 주문이 없어요")
        label = {"pending": "보호자님의 허락을 기다리고 있어요", "approved": "보호자님이 허락하셨어요",
                 "rejected": "보호자님이 이번 주문은 허락하지 않으셨어요", "expired": "허락을 기다리는 시간이 지났어요"}
        return ok({"approval": a}, label.get(a.get("status"), NO_INFO))

    async def _t_get_settings(self, for_user_id: int | None = None) -> dict:
        r = await self._settings_get(for_user_id)
        if not r.ok:
            return from_api(r)
        s = (r.body or {}).get("ui_settings") or {}
        rate = {0.8: "느리게", 1.0: "보통", 1.2: "빠르게"}.get(s.get("voice_rate"), "보통")
        font = {1.0: "보통", 1.25: "크게", 1.5: "아주 크게"}.get(s.get("font_scale"), "보통")
        return ok({"ui_settings": s}, f"음성 안내 속도는 '{rate}', 글자 크기는 '{font}'예요")

    async def _settings_get(self, for_user_id):
        if for_user_id and for_user_id != self.me.user_id:
            mid = await self._member_id(for_user_id)
            if not mid:
                return ApiResult(404, {"error": {"code": "not_found", "message": "가족 구성원을 찾을 수 없어요"}})
            return await self.p.request("GET", f"/api/family/members/{mid}/ui-settings")
        return await self.p.request("GET", "/api/ui-settings")

    async def _t_open_screen(self, screen: str, order_id: str | None = None) -> dict:
        ui = {"type": "ui", "screen": screen}
        if order_id:
            ui["order_id"] = order_id
        return ok({"screen": screen}, "", ui=ui)

    # -------------------------------------------------------------- 쓰기(확인 없음): 도착 확인
    async def _t_acknowledge_arrival(self, order_id: str | None = None) -> dict:
        o, err = await self._find_order(order_id)
        if err:
            return err
        r = await self.p.request("POST", f"/api/orders/{o['id']}/ack")
        if not r.ok:
            return from_api(r)
        return ok({"order_id": o["id"], "acknowledged": True}, "받으신 걸 확인했어요. 맛있게 드세요", changed="orders")

    # -------------------------------------------------------------- 쓰기(확인 없음): 별점(D32 — 돈이 오가지 않는다)
    async def pending_reviews(self) -> list[dict]:
        """아직 별점을 안 준 내 완료 주문(최신이 앞). 못 읽으면 빈 목록."""
        r = await self.p.request("GET", "/api/reviews/pending")
        return ((r.body or {}).get("orders") or []) if r.ok else []

    async def _t_rate_order(self, stars: int, order_id: str | None = None) -> dict:
        if not order_id:
            pend = await self.pending_reviews()
            if not pend:
                return fail("no_pending_review")
            order_id = pend[0]["order_id"]
        r = await self.p.request("POST", f"/api/orders/{order_id}/review", json={"rating": stars})
        if not r.ok:
            return from_api(r)
        rv = (r.body or {}).get("review") or {}
        say = f"별 {stars}개, 잘 받았어요. 고맙습니다" if stars else "별 0개로 남겼어요. 더 나아지도록 전할게요"
        return ok({"order_id": order_id, "rating": rv.get("rating", stars), "review_id": rv.get("id")}, say)

    # -------------------------------------------------------------- 준비(prepare) → 확인 질문
    async def _t_prepare_order(self, menu_id: int, quantity: int = 1, for_user_id: int | None = None) -> dict:
        body = {"menu_id": menu_id, "quantity": quantity, **self._for(for_user_id)}
        r = await self.p.request("POST", "/api/cart/quick", json=body)
        if not r.ok:
            return from_api(r)
        cart = (r.body or {}).get("cart") or {}
        checks = cart.get("checks") or {}
        if not checks.get("can_order"):
            probs = checks.get("problems") or [{}]
            return fail(probs[0].get("code") or "cannot_order", probs[0].get("message") or "지금은 주문할 수 없어요")
        amounts = cart.get("amounts") or {}
        limit = cart.get("limit") or {}
        rest = (cart.get("restaurant") or {}).get("name") or ""
        q = f"{rest} {_items_text(cart.get('items'))}, 배달비 포함 {won(amounts.get('total_amount'))}이에요. ".lstrip()
        if limit.get("requires_approval"):
            q += "보호자님 허락이 필요해서, 주문하면 먼저 허락을 구해요. "
        q += "주문할까요?"
        token = self._prepare("order", {"for_user_id": for_user_id, "cart_id": cart.get("id")}, _cart_fingerprint(cart))
        data = {"restaurant_name": rest, "items": _items_text(cart.get("items")), "amounts": amounts,
                "requires_approval": bool(limit.get("requires_approval")), "confirm_question": q, "is_test": True}
        return ok(data, q, confirm={"token": token, "commit": "place_order", "question": q})

    async def _t_prepare_cancel(self, order_id: str | None = None, for_user_id: int | None = None) -> dict:
        o, err = await self._find_order(order_id, for_user_id)
        if err:
            return err
        mode = o.get("cancel_mode")
        what = f"{(o.get('restaurant') or {}).get('name') or ''} {_items_text(o.get('items'))}".strip()
        if mode == "direct":
            q = f"{what} 주문을 취소할까요? 결제했다면 전액 환불돼요(테스트 결제)."
        elif mode == "request":
            q = f"가게가 이미 주문을 받아서, 취소 요청을 보내야 해요. 가게가 받아들이면 취소돼요. {what} 주문 취소를 요청할까요?"
        else:
            return fail("cannot_cancel")
        token = self._prepare("cancel", {"order_id": o["id"]}, {"id": o["id"], "status": o.get("status"), "mode": mode})
        return ok({"order_id": o["id"], "cancel_mode": mode, "confirm_question": q}, q,
                  confirm={"token": token, "commit": "cancel_order", "question": q})

    async def _t_prepare_approval_response(self, approval_id: str, decision: str, reason_code: str | None = None) -> dict:
        r = await self.p.request("GET", f"/api/approvals/{approval_id}")
        if not r.ok:
            return from_api(r)
        a = (r.body or {}).get("approval") or {}
        if a.get("status") != "pending":
            return fail("approval_not_pending")
        who = (a.get("requester") or {}).get("display_name") or "가족"
        what = f"{(a.get('restaurant') or {}).get('name') or ''} {_items_text(a.get('items'))} {won(a.get('amount'))}".strip()
        q = f"{who}님의 {what} 주문을 " + ("허락할까요?" if decision == "approve" else "이번에는 거절할까요?")
        token = self._prepare("approval_response", {"approval_id": approval_id, "decision": decision, "reason_code": reason_code},
                              {"id": approval_id, "status": "pending", "amount": a.get("amount")})
        return ok({"approval_id": approval_id, "decision": decision, "confirm_question": q}, q,
                  confirm={"token": token, "commit": "respond_approval", "question": q})

    async def _t_prepare_settings_change(self, for_user_id: int | None = None, **patch) -> dict:
        if not patch:
            return fail("invalid_argument")
        from ..services import ui_settings as uis          # 허용 값 검사는 화면 API 와 같은 함수
        uis.validate(patch)
        r = await self._settings_get(for_user_id)
        if not r.ok:
            return from_api(r)
        cur = (r.body or {}).get("ui_settings") or {}
        labels = {"voice_rate": ("음성 안내 속도", {0.8: "느리게", 1.0: "보통", 1.2: "빠르게"}),
                  "font_scale": ("글자 크기", {1.0: "보통", 1.25: "크게", 1.5: "아주 크게"}),
                  "button_scale": ("버튼 크기", {1.0: "보통", 1.2: "크게", 1.47: "아주 크게"})}
        changes = []
        for k, v in patch.items():
            label, names = labels[k]
            changes.append(f"{label}를 '{names.get(cur.get(k), cur.get(k))}'에서 '{names.get(v, v)}'(으)로")
        q = ", ".join(changes) + " 바꿀까요?"
        state = {k: cur.get(k) for k in labels}
        token = self._prepare("settings_change", {"for_user_id": for_user_id, "patch": patch}, state)
        return ok({"changes": patch, "confirm_question": q}, q, confirm={"token": token, "commit": "apply_settings_change", "question": q})

    # -------------------------------------------------------------- 실행(commit) — 확인 번호가 있어야만
    async def _c_place_order(self, token: str) -> dict:
        payload = self._pending(token, "order")
        for_user_id = payload.get("for_user_id")
        r = await self.p.request("GET", "/api/cart", params=self._for(for_user_id))
        if not r.ok:
            return from_api(r)
        self._consume(token, "order", _cart_fingerprint((r.body or {}).get("cart") or {}))
        if hasattr(self.p, "create_order"):           # 주문 서비스 함수 직접(via='voice')
            r = await self.p.create_order(for_user_id=for_user_id, idempotency_key=self._idem(token, "order"))
        else:
            r = await self.p.request("POST", "/api/orders", json={"confirm": True, **self._for(for_user_id)},
                                     idempotency_key=self._idem(token, "order"))
        if not r.ok:
            return from_api(r)
        o = (r.body or {}).get("order") or {}
        nxt = ((r.body or {}).get("next") or {}).get("action")
        say = {"none": "주문했어요. 가게에서 주문을 받으면 알려 드릴게요",
               "wait_approval": "보호자님께 허락을 구했어요. 허락하시면 주문이 들어가요",
               "wait_guardian_payment": "보호자님이 결제하시면 주문이 들어가요",
               "open_checkout": "주문을 만들었어요. 결제는 화면에서 해 주세요"}.get(nxt, "주문을 보냈어요")
        ui = {"type": "ui", "screen": "order_status", "order_id": o.get("id")}
        return ok({"order": _short_order(o), "next_action": nxt, "is_test": True}, say + ". 테스트 주문이에요", changed="orders", ui=ui)

    async def _c_cancel_order(self, token: str) -> dict:
        payload = self._pending(token, "cancel")
        oid = payload["order_id"]
        r = await self.p.request("GET", f"/api/orders/{oid}")
        if not r.ok:
            return from_api(r)
        o = (r.body or {}).get("order") or {}
        self._consume(token, "cancel", {"id": o.get("id"), "status": o.get("status"), "mode": o.get("cancel_mode")})
        r = await self.p.request("POST", f"/api/orders/{oid}/cancel", json={"reason_code": "changed_mind"},
                                 idempotency_key=self._idem(token, "cancel"))
        if not r.ok:
            return from_api(r)
        res = (r.body or {}).get("result")
        say = "취소했어요" if res == "canceled" else "취소 요청을 보냈어요. 가게가 받아들이면 알려 드릴게요"
        return ok({"order_id": oid, "result": res}, say, changed="orders")

    async def _c_respond_approval(self, token: str) -> dict:
        payload = self._pending(token, "approval_response")
        p = payload
        r = await self.p.request("GET", f"/api/approvals/{p['approval_id']}")
        if not r.ok:
            return from_api(r)
        a = (r.body or {}).get("approval") or {}
        self._consume(token, "approval_response", {"id": p["approval_id"], "status": a.get("status"), "amount": a.get("amount")})
        path = f"/api/approvals/{p['approval_id']}/" + ("approve" if p["decision"] == "approve" else "reject")
        body = {"reason_code": p["reason_code"]} if p["decision"] == "reject" and p.get("reason_code") else None
        r = await self.p.request("POST", path, json=body, idempotency_key=self._idem(token, "approval"))
        if not r.ok:
            return from_api(r)
        return ok({"approval_id": p["approval_id"], "decision": p["decision"]},
                  "허락했어요" if p["decision"] == "approve" else "거절했어요", changed="orders")

    async def _c_apply_settings_change(self, token: str) -> dict:
        payload = self._pending(token, "settings_change")
        p = payload
        r = await self._settings_get(p.get("for_user_id"))
        if not r.ok:
            return from_api(r)
        cur = (r.body or {}).get("ui_settings") or {}
        self._consume(token, "settings_change", {k: cur.get(k) for k in ("voice_rate", "font_scale", "button_scale")})
        fid = p.get("for_user_id")
        if fid and fid != self.me.user_id:
            mid = await self._member_id(fid)
            r = await self.p.request("PUT", f"/api/family/members/{mid}/ui-settings", json=p["patch"])
        else:
            r = await self.p.request("PUT", "/api/ui-settings", json=p["patch"])
        if not r.ok:
            return from_api(r)
        return ok({"ui_settings": (r.body or {}).get("ui_settings")}, "바꿨어요", changed="settings")


def _approval_say(a: dict) -> str:
    who = (a.get("requester") or {}).get("display_name") or "가족"
    what = f"{(a.get('restaurant') or {}).get('name') or ''} {_items_text(a.get('items'))}".strip()
    st = {"pending": "허락을 기다리고 있어요", "approved": "허락했어요", "rejected": "거절했어요", "expired": "시간이 지났어요",
          "canceled": "취소됐어요", "superseded": "주문 내용이 바뀌어 다시 확인이 필요해요"}.get(a.get("status"), NO_INFO)
    return f"{who}님의 {what} {won(a.get('amount'))} 주문은 {st}"


def _validate(schema: dict, args: dict) -> str | None:
    try:
        import jsonschema
    except ImportError:                                    # 없으면 최소 검사만(모르는 칸 거부)
        allowed = set(schema.get("properties", {}))
        extra = set(args) - allowed
        missing = set(schema.get("required", [])) - set(args)
        return f"모르는 칸 {sorted(extra)}" if extra else (f"빠진 칸 {sorted(missing)}" if missing else None)
    try:
        jsonschema.validate(args, schema)
    except jsonschema.ValidationError as exc:
        return exc.message[:200]
    return None
