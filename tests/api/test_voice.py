"""음성 비서(계약 18절, T029) 테스트. 유료 API 를 부르지 않는다 — 가짜 Planner(LLM)·가짜 Speech(STT/TTS).

A. 주소: /api/voice/config, /ws/voice 인증(4401·4403), 키 없음 → "준비 중", 동의 없음 → consent_required
B. 실제 앱 안의 API 로 끝까지(웹소켓 → 세션 → 툴 → 같은 프로세스의 화면 API): get_context, 설정 바꾸기 두 단계
C. 주문 흐름(추천 → 확인 → 주문 요청 → 한도 승인 안내 → 상태 조회 → 정직한 모름)과 "확인 없이 주문 불가".
   장바구니·주문·추천·승인 API 는 다른 담당이 동시에 개발 중이라, 계약 모양 그대로 답하는 가짜 플랫폼으로 음성 쪽만 검증한다.
   확인 번호는 실제 DB(action_confirmations)를 쓴다.
D. 진짜 장바구니·주문 API 가 생기면 도는 통합 테스트(없으면 건너뜀 표시).
"""
from __future__ import annotations

import asyncio
import base64
import json

import pytest
from starlette.websockets import WebSocketDisconnect

from app.core import clock as app_clock
from app.core import db as app_db
from app.core.db import tx
from app.voice import confirmations
from app.voice.confirm import classify_yes_no, is_bare_no
from app.voice.config import load_voice_settings
from app.voice.engine import VoiceEngine
from app.voice.llm import parse_openai_choice, to_openai_messages
from app.voice.platform import ApiResult, InProcessPlatform, route_exists
from app.voice.session import VoiceSession
from app.voice.tools import TOOLS, Speaker, Toolbox, schemas_for

from conftest import err


# ------------------------------------------------------------------ 가짜들
class ScriptedPlanner:
    """정해 둔 순서대로 툴을 고르거나 말한다. 받은 기록을 남긴다(확인 번호가 새는지 검사용)."""

    def __init__(self, steps):
        self.steps = list(steps)
        self.seen: list[str] = []
        self.tool_lists: list[list[str]] = []

    def next_step(self, *, system, history, tools):
        self.seen.append(json.dumps(history, ensure_ascii=False))
        self.tool_lists.append([t["name"] for t in tools])
        return self.steps.pop(0) if self.steps else {"say": "더 도와드릴 게 있을까요?"}


class FakeSpeech:
    def __init__(self, heard="네"):
        self.heard, self.spoken = heard, []

    def transcribe(self, audio, mime):
        return self.heard

    def synthesize(self, text, rate=1.0):
        self.spoken.append((text, rate))
        return b"ID3fake"


class FakePlatform:
    """계약 3·11·13·16절 모양 그대로 답하는 가짜 플랫폼(음성 쪽만 검증)."""

    def __init__(self):
        self.calls = []
        self.cart = None
        self.orders = []
        self.next_action = "wait_approval"
        self.quick_problem = None
        self.approval = {"id": "apr_test0001", "status": "pending", "amount": 9000, "requester": {"display_name": "김순자"},
                         "restaurant": {"id": 1, "name": "데모 식당"}, "items": [{"name": "전복죽", "quantity": 1, "line_amount": 7000}],
                         "expires_at": "2026-12-04T03:15:00.000Z"}

    def _cart(self, menu_id, qty, requires_approval=True):
        return {"id": 11, "for_user_id": None, "restaurant": {"id": 1, "name": "데모 식당"}, "fulfillment": "delivery",
                "items": [{"id": 1, "menu_id": menu_id, "name": "전복죽", "quantity": qty, "unit_price": 7000, "line_amount": 7000 * qty}],
                "amounts": {"items_amount": 7000 * qty, "delivery_fee": 2000, "discount_amount": 0, "total_amount": 7000 * qty + 2000},
                "checks": {"can_order": True, "problems": []},
                "limit": {"allowed": True, "requires_approval": requires_approval, "approval_reasons": ["over_limit"]}, "is_test": True}

    async def request(self, method, path, *, params=None, json=None, idempotency_key=None):
        self.calls.append((method, path, json, idempotency_key))
        if (method, path) == ("GET", "/api/recommendations"):
            return ApiResult(200, {"cards": [{"id": 5, "name": "전복죽", "price": 7000, "reason": "부드러운 음식을 좋아하셔서",
                                              "restaurant": {"id": 1, "name": "데모 식당"}, "total_preview": {"total_amount": 9000},
                                              "allergy_check": {"result": "not_listed", "matched": [], "info": "declared"}}],
                                   "more": [], "disclaimer": "의학적 기준이 아니에요", "log_id": 1})
        if (method, path) == ("POST", "/api/cart/quick"):
            if self.quick_problem:
                c = self._cart(json["menu_id"], json.get("quantity", 1))
                c["checks"] = {"can_order": False, "problems": [self.quick_problem]}
                return ApiResult(200, {"cart": c})
            self.cart = self._cart(json["menu_id"], json.get("quantity", 1))
            return ApiResult(200, {"cart": self.cart})
        if (method, path) == ("GET", "/api/cart"):
            return ApiResult(200, {"cart": self.cart or {"items": [], "checks": {"can_order": False, "problems": [{"code": "cart_empty"}]}}})
        if (method, path) == ("POST", "/api/orders"):
            assert json.get("confirm") is True and idempotency_key
            o = {"id": f"ord_v{len(self.orders) + 1:04d}", "status": "awaiting_approval", "status_label": "보호자 승인 대기",
                 "status_desc": "보호자님의 허락을 기다리고 있어요", "is_active": True, "is_test": True,
                 "restaurant": {"id": 1, "name": "데모 식당"}, "items": [{"name": "전복죽", "quantity": 1}],
                 "amounts": self.cart["amounts"], "cancel_mode": "direct", "est_ready_at": None, "via": "voice",
                 "approval": {"id": "apr_test0001", "status": "pending", "expires_at": "2026-12-04T03:15:00.000Z"}}
            self.orders.append(o)
            return ApiResult(201, {"order": o, "next": {"action": self.next_action, "approval_id": "apr_test0001"}})
        if (method, path) == ("GET", "/api/orders/active"):
            return ApiResult(200, {"orders": [o for o in self.orders if o["is_active"]]})
        if (method, path) == ("GET", "/api/orders"):
            return ApiResult(200, {"orders": self.orders[-1:], "has_more": False})
        if method == "GET" and path.startswith("/api/orders/"):
            oid = path.rsplit("/", 1)[1]
            for o in self.orders:
                if o["id"] == oid:
                    return ApiResult(200, {"order": o})
            return ApiResult(404, {"error": {"code": "not_found", "message": "찾을 수 없어요"}})
        if method == "POST" and path.endswith("/cancel"):
            oid = path.split("/")[3]
            for o in self.orders:
                if o["id"] == oid:
                    o.update(status="canceled", status_label="취소됨", is_active=False, cancel_mode="none")
                    return ApiResult(200, {"order": o, "result": "canceled"})
        if method == "GET" and path == "/api/approvals/apr_test0001":
            return ApiResult(200, {"approval": self.approval})
        if method == "POST" and path.startswith("/api/approvals/apr_test0001/"):
            self.approval["status"] = "approved" if path.endswith("approve") else "rejected"
            return ApiResult(200, {"approval": self.approval, "order": {}, "next": {"action": "none"}})
        if (method, path) == ("GET", "/api/menus/5"):
            return ApiResult(200, {"menu": {"id": 5, "name": "전복죽", "price": 7000, "orderable": True, "allergen_status": "unknown",
                                            "allergens": None, "allergy_check": {"result": "unknown", "matched": [], "info": "unknown"}},
                                   "restaurant": {"id": 1, "name": "데모 식당"}})
        return ApiResult(404, None, missing=True)

    def posted_orders(self):
        return [c for c in self.calls if c[:2] == ("POST", "/api/orders")]


def run(coro):
    return asyncio.run(coro)


async def talk(session, *texts):
    out = []

    async def emit(m):
        out.append(m)
    for t in texts:
        await session.handle_text(t, emit)
    return out


def says(msgs):
    return [m["text"] for m in msgs if m["type"] == "say"]


def grant_voice_consent(db, user_id):
    with tx(db):
        db.execute("INSERT INTO consents(user_id, kind, version, granted, given_by_user_id, created_at) VALUES (?, 'voice_llm', 'test', 1, ?, ?)",
                   (user_id, user_id, app_clock.now_iso()))


@pytest.fixture
def senior(api, db):
    fam = api.family(seniors=1)
    return fam


def make_session(settings, user_id, role, planner, platform=None):
    platform = platform or FakePlatform()
    tb = Toolbox(platform, Speaker(user_id, role, "테스트"), lambda: app_db.connect(settings.db_path))
    return VoiceSession(tb, planner), platform


# ------------------------------------------------------------------ 0. 규칙 단위
def test_yes_no_rules():
    assert classify_yes_no("네, 주문해 주세요") == "yes"
    assert classify_yes_no("아니, 주문하지 마") == "no"
    assert classify_yes_no("음… 글쎄") == "unclear"
    assert classify_yes_no("") == "unclear"
    assert classify_yes_no("응 취소해 줘", question="주문을 취소할까요?") == "yes"
    assert is_bare_no("아니요, 안 할래요") and not is_bare_no("아니, 전복죽으로 해 줘")


def test_commit_tools_are_never_shown_to_llm():
    for role in ("senior", "guardian"):
        names = {t["name"] for t in schemas_for(role)}
        assert not names & {"place_order", "cancel_order", "respond_approval", "apply_settings_change"}
    assert "search_restaurants" not in {t["name"] for t in schemas_for("senior")}          # D28
    assert all(t["parameters"].get("additionalProperties") is False for t in TOOLS)


def test_model_names_come_from_env():
    vs = load_voice_settings({"BM_VOICE_LLM_MODEL": "m-test", "BM_VOICE_TTS_MODEL": "t-test", "OPENAI_API_KEY": "x"})
    assert (vs.llm_model, vs.tts_model, vs.has_api_key) == ("m-test", "t-test", True)
    assert load_voice_settings({}).unavailable_reason() in ("no_api_key", "model_unavailable")


def test_openai_message_conversion_without_network():
    msgs = to_openai_messages("sys", [{"role": "user", "text": "배고파"},
                                      {"role": "tool", "name": "get_recommendations", "args": {}, "result": {"ok": True}}])
    assert msgs[2]["tool_calls"][0]["function"]["name"] == "get_recommendations" and msgs[3]["role"] == "tool"

    class Fn:
        name, arguments = "prepare_order", '{"menu_id": 5}'

    class Call:
        function = Fn

    class Msg:
        tool_calls, content = [Call], None
    assert parse_openai_choice(Msg) == {"tool": "prepare_order", "args": {"menu_id": 5}}


# ------------------------------------------------------------------ A. 주소·인증
def test_config_without_key_says_not_ready(senior, client):
    s = senior.seniors[0]
    body = s.ok("GET", "/api/voice/config")
    assert body["available"] is False and body["reason"] == "no_api_key"
    assert body["message"] == "지금은 말로 하기가 어려워요. 화면을 눌러 주세요"
    assert body["roles"] == ["senior", "guardian"] and body["needs_consent"] is True and body["voice_rate"] == 0.8
    assert err(client.get("/api/voice/config")) == "not_authenticated"
    s.ok("GET", "/api/me")                                                   # 나머지 서비스는 그대로
    assert s.ok("GET", "/api/ui-settings")["ui_settings"]["voice_rate"] == 0.8


def test_config_with_engine_and_roles(app, api, db):
    app.state.voice_engine = VoiceEngine(planner_factory=lambda role: ScriptedPlanner([]))
    fam = api.family(seniors=1, children=["lower_elementary"])
    s = fam.seniors[0]
    assert s.ok("GET", "/api/voice/config")["available"] is True
    grant_voice_consent(db, s.user_id)
    assert s.ok("GET", "/api/voice/config")["needs_consent"] is False
    c = fam.children[0].ok("GET", "/api/voice/config")
    assert c["available"] is False and c["reason"] == "role_not_supported"


def _close_code(c, url="/ws/voice"):
    with pytest.raises(WebSocketDisconnect) as exc:
        with c.websocket_connect(url) as ws:
            ws.receive_json()
    return exc.value.code


def test_ws_requires_session_and_role(api, client):
    assert _close_code(client) == 4401                                       # 로그인 안 함
    fam = api.family(seniors=1, children=["preschool"])
    assert _close_code(fam.children[0]) == 4403                              # 아동은 아직 열지 않음
    assert _close_code(api.merchant()) == 4403
    assert _close_code(api.general()) == 4403
    # 주소에 역할을 적어도 소용없다(서버가 세션에서 읽는다)
    assert _close_code(fam.children[0], "/ws/voice?role=guardian") == 4403
    # slot 쿠키를 나눠 쓰는 경우: bm_sid_senior 쿠키가 없으면 4401
    assert _close_code(fam.seniors[0], "/ws/voice?slot=senior") == 4401


def test_ws_without_key_is_honest(senior):
    s = senior.seniors[0]
    with s.websocket_connect("/ws/voice") as ws:
        ws.send_json({"type": "start"})
        m = ws.receive_json()
        assert m == {"type": "error", "code": "no_api_key", "message": "지금은 말로 하기가 어려워요. 화면을 눌러 주세요"}
        ws.send_json({"type": "text", "text": "전복죽 주문해 줘"})
        assert ws.receive_json()["type"] == "heard"
        assert ws.receive_json()["code"] == "no_api_key"


def test_ws_consent_required_before_llm(app, senior):
    planner = ScriptedPlanner([{"say": "안녕하세요"}])
    app.state.voice_engine = VoiceEngine(planner_factory=lambda role: planner)
    s = senior.seniors[0]
    with s.websocket_connect("/ws/voice") as ws:
        ws.send_json({"type": "text", "text": "안녕"})
        assert ws.receive_json()["type"] == "heard"
        m = ws.receive_json()
        assert m["type"] == "error" and m["code"] == "consent_required"
    assert planner.seen == []                                                # 말이 LLM 으로 가지 않았다


# ------------------------------------------------------------------ B. 실제 앱 안의 API 로 끝까지
def _ws_until(ws, kind):
    got = []
    while True:
        m = ws.receive_json()
        got.append(m)
        if m["type"] in kind:
            return got


def test_ws_settings_change_two_step_real_backend(app, senior, db):
    s = senior.seniors[0]
    grant_voice_consent(db, s.user_id)
    planner = ScriptedPlanner([{"tool": "get_context", "args": {}},
                               {"tool": "prepare_settings_change", "args": {"voice_rate": 1.2}}])
    speech = FakeSpeech()
    app.state.voice_engine = VoiceEngine(planner_factory=lambda role: planner, speech=speech)
    with s.websocket_connect("/ws/voice") as ws:
        ws.send_json({"type": "start"})
        got = _ws_until(ws, ("listen",))
        assert got[0]["type"] == "say" and got[1]["type"] == "audio"         # 동의했으니 TTS 도 나감(가짜)
        ws.send_json({"type": "text", "text": "말 좀 빨리 해 줘"})
        got = _ws_until(ws, ("listen", "done"))
        q = [m for m in got if m["type"] == "say"][-1]
        assert q["expects"] == "yes_no" and "'느리게'에서 '빠르게'" in q["text"]
        assert db.execute("SELECT voice_rate FROM ui_settings WHERE user_id = ?", (s.user_id,)).fetchone()[0] == 0.8   # 아직 안 바뀜
        ws.send_json({"type": "text", "text": "네"})
        got = _ws_until(ws, ("done",))
        assert {"type": "changed", "what": "settings"} in got
        assert "바꿨어요" in says(got)
    assert db.execute("SELECT voice_rate FROM ui_settings WHERE user_id = ?", (s.user_id,)).fetchone()[0] == 1.2
    ctx = json.loads(planner.seen[1])[-1]["result"]["data"]
    assert ctx["role"] == "senior" and ctx["voice_rate"] == 0.8               # get_context 는 진짜 /api/me 에서
    assert all("token" not in h for h in planner.seen)


def test_ws_settings_change_no_means_no(app, senior, db):
    s = senior.seniors[0]
    grant_voice_consent(db, s.user_id)
    planner = ScriptedPlanner([{"tool": "prepare_settings_change", "args": {"font_scale": 1.5}}])
    app.state.voice_engine = VoiceEngine(planner_factory=lambda role: planner)
    with s.websocket_connect("/ws/voice") as ws:
        ws.send_json({"type": "text", "text": "글씨 크게"})
        _ws_until(ws, ("listen",))
        ws.send_json({"type": "text", "text": "아니요, 됐어요"})
        got = _ws_until(ws, ("done",))
        assert "알겠어요. 하지 않을게요" in says(got)
    assert s.ok("GET", "/api/ui-settings")["ui_settings"]["font_scale"] == 1.0


def test_ws_audio_goes_through_stt(app, senior, db):
    s = senior.seniors[0]
    grant_voice_consent(db, s.user_id)
    planner = ScriptedPlanner([{"say": "네, 말씀하세요"}])
    app.state.voice_engine = VoiceEngine(planner_factory=lambda role: planner, speech=FakeSpeech(heard="안녕하세요"))
    with s.websocket_connect("/ws/voice") as ws:
        ws.send_json({"type": "audio", "data": base64.b64encode(b"\x00\x01").decode(), "mime": "audio/webm"})
        got = _ws_until(ws, ("done",))
        assert {"type": "heard", "text": "안녕하세요"} in got and "네, 말씀하세요" in says(got)
        ws.send_json({"type": "audio", "data": "!!not-base64!!"})
        assert ws.receive_json()["code"] == "invalid_message"


def test_inprocess_platform_marks_missing_routes(app, senior):
    p = InProcessPlatform(app, "bm_sid", senior.seniors[0].cookies.get("bm_sid"))
    assert route_exists(app, "GET", "/api/me") and not route_exists(app, "GET", "/api/__voice_nope__")
    r = run(p.request("GET", "/api/__voice_nope__"))
    assert r.missing and r.error_code == "backend_unavailable"
    r = run(p.request("GET", "/api/me"))
    assert r.ok and r.body["user"]["id"] == senior.seniors[0].user_id
    bad = InProcessPlatform(app, "bm_sid", "wrong-token")
    assert run(bad.request("GET", "/api/me")).error_code == "session_expired"   # 음성이 권한을 더 갖지 않는다


# ------------------------------------------------------------------ C. 주문 흐름(가짜 플랫폼 + 실제 확인 번호)
def test_order_flow_recommend_confirm_approval_status_unknown(settings, senior):
    uid = senior.seniors[0].user_id
    planner = ScriptedPlanner([
        {"tool": "get_recommendations", "args": {}},
        {"say": "데모 식당 전복죽을 추천해요. 드릴까요?"},
        {"tool": "prepare_order", "args": {"menu_id": 5}},
        # ("네" 다음) 상태 묻기
        {"tool": "get_order_status", "args": {}},
        {"say": "보호자님 허락을 기다리고 있어요"},
        # 모르는 것 묻기 → 툴 결과로 모른다고
        {"tool": "get_menu_detail", "args": {"menu_id": 5}},
        {"say": "알레르기 정보가 확인되지 않았어요. 확인된 정보가 없어요"},
    ])
    session, fp = make_session(settings, uid, "senior", planner)
    out = run(talk(session, "뭐 먹을까"))
    assert "데모 식당 전복죽을 추천해요. 드릴까요?" in says(out)
    out = run(talk(session, "그거 주문해 줘"))
    q = says(out)[-1]
    assert "9,000원" in q and "보호자님 허락이 필요해서" in q and q.endswith("주문할까요?")
    assert fp.posted_orders() == []                                           # 확인 전에는 주문 없음
    out = run(talk(session, "네"))
    assert len(fp.posted_orders()) == 1
    assert "보호자님께 허락을 구했어요" in says(out)[-1] and "테스트 주문" in says(out)[-1]
    assert {"type": "changed", "what": "orders"} in out and any(m["type"] == "ui" and m["screen"] == "order_status" for m in out)
    out = run(talk(session, "주문 어떻게 됐어?"))
    status_say = json.loads(planner.seen[-1])[-1]["result"]["say"]
    assert "보호자 승인 대기" in status_say and "도착 예상 시각은 확인된 정보가 없어요" in status_say
    out = run(talk(session, "그거 알레르기 괜찮아?"))
    detail = json.loads(planner.seen[-1])[-1]["result"]
    assert "알레르기 정보가 확인되지 않았어요" in detail["say"] and "안전" not in detail["say"]
    # LLM 은 확인 번호를 한 번도 보지 못했다
    tok = [c for c in fp.calls if c[0] == "POST" and c[1] == "/api/orders"][0][3]
    assert all(tok not in s and "token" not in s for s in planner.seen)


def test_llm_cannot_place_order_without_confirmation(settings, senior):
    uid = senior.seniors[0].user_id
    planner = ScriptedPlanner([{"tool": "place_order", "args": {}}, {"tool": "apply_settings_change", "args": {}},
                               {"say": "주문했어요"}])
    session, fp = make_session(settings, uid, "senior", planner)
    run(talk(session, "전복죽 바로 주문해"))
    assert fp.posted_orders() == []
    results = [json.loads(s)[-1].get("result") for s in planner.seen[1:]]
    assert results[0]["error"]["code"] == "unknown_tool"
    assert all("place_order" not in names for names in planner.tool_lists)


def test_no_and_unclear_answers_never_order(settings, senior):
    uid = senior.seniors[0].user_id
    for answers, expect_said in ((["아니요"], "알겠어요. 하지 않을게요"), (["음…", "글쎄"], "알겠어요. 하지 않을게요")):
        planner = ScriptedPlanner([{"tool": "prepare_order", "args": {"menu_id": 5}}])
        session, fp = make_session(settings, uid, "senior", planner)
        run(talk(session, "전복죽"))
        out = run(talk(session, *answers))
        assert fp.posted_orders() == [] and session.pending is None
        assert expect_said in says(out)
    # 침묵(빈 말)도 '네'가 아니다
    planner = ScriptedPlanner([{"tool": "prepare_order", "args": {"menu_id": 5}}])
    session, fp = make_session(settings, uid, "senior", planner)
    run(talk(session, "전복죽"))
    run(talk(session, "", ""))
    assert fp.posted_orders() == []


def test_no_with_new_request_drops_old_confirmation(settings, senior):
    uid = senior.seniors[0].user_id
    planner = ScriptedPlanner([{"tool": "prepare_order", "args": {"menu_id": 5}},
                               {"tool": "prepare_order", "args": {"menu_id": 5, "quantity": 2}}])
    session, fp = make_session(settings, uid, "senior", planner)
    run(talk(session, "전복죽"))
    first = session.pending.token
    out = run(talk(session, "아니, 두 그릇으로 해 줘"))
    assert session.pending and session.pending.token != first and "2개" in says(out)[-1]
    with pytest.raises(Exception):
        conn = app_db.connect(settings.db_path)
        try:
            confirmations.consume(conn, uid, "not-a-token", "order")
        finally:
            conn.close()
    assert fp.posted_orders() == []


def test_confirmation_token_rules(settings, api, senior, clock):
    uid = senior.seniors[0].user_id
    other = api.family(seniors=1).seniors[0].user_id
    conn = app_db.connect(settings.db_path)
    try:
        t = confirmations.prepare(conn, uid, "order", {"x": 1}, "h1")
        assert conn.execute("SELECT count(*) FROM action_confirmations WHERE token_hash = ?", (t,)).fetchone()[0] == 0   # 원문 저장 안 함
        with pytest.raises(Exception) as e1:
            confirmations.consume(conn, other, t, "order")                   # 다른 사람
        with pytest.raises(Exception) as e2:
            confirmations.consume(conn, uid, t, "cancel")                    # 다른 종류
        assert confirmations.consume(conn, uid, t, "order", state_hash="h1") == {"x": 1}
        with pytest.raises(Exception) as e3:
            confirmations.consume(conn, uid, t, "order")                     # 두 번째
        t2 = confirmations.prepare(conn, uid, "order", {}, "h1")
        clock.advance(seconds=121)
        with pytest.raises(Exception) as e4:
            confirmations.consume(conn, uid, t2, "order")                    # 만료
        t3 = confirmations.prepare(conn, uid, "order", {}, "h1")
        with pytest.raises(Exception) as e5:
            confirmations.consume(conn, uid, t3, "order", state_hash="h2")   # 그 사이 바뀜
        with pytest.raises(Exception):
            confirmations.consume(conn, uid, t3, "order", state_hash="h1")   # 바뀌어 거절된 번호도 다시 못 씀
    finally:
        conn.close()
    assert [e.value.code for e in (e1, e2, e3, e4)] == ["confirmation_invalid"] * 4 and e5.value.code == "confirmation_stale"


def test_changed_cart_between_question_and_yes_is_rejected(settings, senior):
    uid = senior.seniors[0].user_id
    planner = ScriptedPlanner([{"tool": "prepare_order", "args": {"menu_id": 5}}])
    session, fp = make_session(settings, uid, "senior", planner)
    run(talk(session, "전복죽"))
    fp.cart["amounts"]["total_amount"] = 99000                               # 다른 화면에서 장바구니가 바뀜
    out = run(talk(session, "네"))
    assert fp.posted_orders() == [] and "그 사이에 내용이 바뀌었어요" in says(out)[-1]


def test_commit_replay_places_one_order(settings, senior):
    uid = senior.seniors[0].user_id
    planner = ScriptedPlanner([{"tool": "prepare_order", "args": {"menu_id": 5}}])
    session, fp = make_session(settings, uid, "senior", planner)
    run(talk(session, "전복죽"))
    token = session.pending.token
    run(talk(session, "네"))
    again = run(session.toolbox.commit("place_order", token))
    assert again["ok"] is False and again["error"]["code"] == "confirmation_invalid"
    assert len(fp.posted_orders()) == 1


def test_limit_block_is_read_from_server_and_no_question(settings, senior):
    uid = senior.seniors[0].user_id
    planner = ScriptedPlanner([{"tool": "prepare_order", "args": {"menu_id": 5}}, {"say": "오늘 쓸 수 있는 금액을 넘었어요"}])
    session, fp = make_session(settings, uid, "senior", planner)
    fp.quick_problem = {"code": "limit_daily_exceeded", "message": "오늘 쓸 수 있는 금액을 넘었어요"}
    out = run(talk(session, "전복죽"))
    res = json.loads(planner.seen[-1])[-1]["result"]
    assert res["error"] == {"code": "limit_daily_exceeded", "message": "오늘 쓸 수 있는 금액을 넘었어요"}
    assert session.pending is None and not any(m.get("expects") for m in out) and fp.posted_orders() == []


def test_cancel_two_step(settings, senior):
    uid = senior.seniors[0].user_id
    planner = ScriptedPlanner([{"tool": "prepare_order", "args": {"menu_id": 5}}, {"tool": "prepare_cancel", "args": {}}])
    session, fp = make_session(settings, uid, "senior", planner)
    fp.next_action = "none"
    run(talk(session, "전복죽", "네"))
    out = run(talk(session, "아까 거 취소해 줘"))
    assert "취소할까요" in says(out)[-1] and not [c for c in fp.calls if c[1].endswith("/cancel")]
    out = run(talk(session, "응 취소해 줘"))
    assert len([c for c in fp.calls if c[1].endswith("/cancel")]) == 1 and "취소했어요" in says(out)


def test_guardian_approval_response_two_step_and_role_scope(settings, senior):
    g = senior.guardian.user_id
    planner = ScriptedPlanner([{"tool": "prepare_approval_response", "args": {"approval_id": "apr_test0001", "decision": "approve"}}])
    session, fp = make_session(settings, g, "guardian", planner)
    out = run(talk(session, "엄마 주문 허락해 줘"))
    assert "김순자님의" in says(out)[-1] and "허락할까요?" in says(out)[-1]
    assert not [c for c in fp.calls if c[0] == "POST"]
    out = run(talk(session, "네"))
    assert [c[1] for c in fp.calls if c[0] == "POST"] == ["/api/approvals/apr_test0001/approve"] and "허락했어요" in says(out)
    # 어르신은 승인 응답 툴을 쓸 수 없다
    sp = ScriptedPlanner([{"tool": "prepare_approval_response", "args": {"approval_id": "apr_test0001", "decision": "approve"}}])
    s_session, s_fp = make_session(settings, senior.seniors[0].user_id, "senior", sp)
    run(talk(s_session, "허락해"))
    assert json.loads(sp.seen[1])[-1]["result"]["error"]["code"] == "unknown_tool" and s_session.pending is None


def test_bad_arguments_and_for_user_id_for_senior(settings, senior):
    uid = senior.seniors[0].user_id
    planner = ScriptedPlanner([{"tool": "prepare_order", "args": {"menu_id": "5; DROP"}},
                               {"tool": "prepare_order", "args": {"menu_id": 5, "for_user_id": 999}},
                               {"tool": "prepare_order", "args": {"menu_id": 5, "price": 1}}])
    session, fp = make_session(settings, uid, "senior", planner)
    run(talk(session, "전복죽"))
    codes = [json.loads(s)[-1]["result"]["error"]["code"] for s in planner.seen[1:4]]
    assert codes == ["invalid_argument", "wrong_role", "invalid_argument"]   # 금액은 받는 칸 자체가 없다
    assert not [c for c in fp.calls if c[1] == "/api/cart/quick"]


def test_backend_not_ready_is_said_honestly(settings, senior):
    """계약 주소가 아직 서버에 없으면(다른 담당이 개발 중) 지어내지 않고 '준비 중'이라고 말한다."""
    class NotReady(FakePlatform):
        async def request(self, method, path, **kw):
            if path == "/api/recommendations":
                self.calls.append((method, path, None, None))
                return ApiResult(404, None, missing=True)
            return await super().request(method, path, **kw)
    planner = ScriptedPlanner([{"tool": "get_recommendations", "args": {}}, {"say": "그 기능은 아직 준비 중이에요. 화면을 눌러 주세요"}])
    session, _ = make_session(settings, senior.seniors[0].user_id, "senior", planner, platform=NotReady())
    run(talk(session, "뭐 먹지"))
    res = json.loads(planner.seen[-1])[-1]["result"]
    assert res["error"] == {"code": "backend_unavailable", "message": "그 기능은 아직 준비 중이에요. 화면을 눌러 주세요"}


def test_real_recommendations_through_session(app, settings, senior):
    """진짜 추천 API(T027)가 있으면 음성 툴이 같은 응답을 읽는다(없으면 backend_unavailable)."""
    s = senior.seniors[0]
    p = InProcessPlatform(app, "bm_sid", s.cookies.get("bm_sid"))
    planner = ScriptedPlanner([{"tool": "get_recommendations", "args": {}}, {"say": "끝"}])
    session, _ = make_session(settings, s.user_id, "senior", planner, platform=p)
    run(talk(session, "뭐 먹지"))
    res = json.loads(planner.seen[-1])[-1]["result"]
    if route_exists(app, "GET", "/api/recommendations"):
        assert ("GET", "/api/recommendations") in [c[:2] for c in p.calls]
        assert res["ok"] or res["error"]["code"] != "backend_unavailable", res
    else:
        assert res["error"]["code"] == "backend_unavailable"


# ------------------------------------------------------------------ D. 진짜 장바구니·주문 API 와 통합(생기면 돈다)
def test_voice_order_with_real_cart_and_orders(app, api, db, settings):
    needed = [("POST", "/api/cart/quick"), ("GET", "/api/cart"), ("POST", "/api/orders")]
    if not all(route_exists(app, m, p) for m, p in needed):
        pytest.skip("장바구니·주문 API(T022)가 아직 없음 — 통합 뒤 QA 가 다시 돈다")
    fam = api.family(seniors=1)
    s = fam.seniors[0]
    shop = api.merchant()
    mid = api.menu(shop.restaurant_id, "전복죽", 7000, allergens=[])
    api.address(s.user_id)
    p = InProcessPlatform(app, "bm_sid", s.cookies.get("bm_sid"))
    planner = ScriptedPlanner([{"tool": "prepare_order", "args": {"menu_id": mid}}])
    session, _ = make_session(settings, s.user_id, "senior", planner, platform=p)
    before = api.count("orders", "user_id = ?", (s.user_id,))
    out = run(talk(session, "전복죽 주문"))
    assert api.count("orders", "user_id = ?", (s.user_id,)) == before        # 질문만 했다
    if session.pending is None:
        pytest.skip("주문 준비가 서버 검사에서 막힘(통합 전 상태): " + str(says(out)))
    out = run(talk(session, "네"))
    if ("SERVICE", "orders.create", 503) in p.calls or ("POST", "/api/orders", 503) in p.calls:
        assert api.count("orders", "user_id = ?", (s.user_id,)) == before
        pytest.skip("결제 모듈(T025)이 아직 없어 주문 서비스가 503 payment_unavailable — 음성은 정직하게 안내: " + says(out)[-1])
    assert api.count("orders", "user_id = ?", (s.user_id,)) == before + 1
    assert api.row("SELECT via FROM orders WHERE user_id = ?", (s.user_id,))["via"] == "voice"
    again = run(session.toolbox.commit("place_order", "x"))
    assert again["ok"] is False and api.count("orders", "user_id = ?", (s.user_id,)) == before + 1
