"""D32(T037): 음성 별점 — review.prompt 를 받은 세션이 먼저 묻고, 숫자를 들으면 확인 없이 rate_order 로 저장.
유료 API 없음: 가짜 Planner(정해 둔 순서) + 같은 프로세스의 진짜 리뷰 API(InProcessPlatform).
"""
from __future__ import annotations

import asyncio
import json

from app.core import db as app_db
from app.core import jobs
from app.voice.platform import InProcessPlatform
from app.voice.session import VoiceSession
from app.voice.stars import is_later, parse_stars
from app.voice.tools import Speaker, Toolbox, schemas_for


class ScriptedPlanner:
    def __init__(self, steps=()):
        self.steps, self.calls = list(steps), 0

    def next_step(self, *, system, history, tools):
        self.calls += 1
        return self.steps.pop(0) if self.steps else {"say": "더 도와드릴 게 있을까요?"}


def run(coro):
    return asyncio.run(coro)


def setup(app, api, settings, planner):
    fam = api.family(seniors=1)
    s = fam.seniors[0]
    rid = api.restaurant(name="데모 죽집")
    mid = api.menu(rid, "전복죽", 9000, allergens=[])
    o = api.order(s.user_id, rid, [(mid, 1)], status="delivered")
    p = InProcessPlatform(app, "bm_sid", s.cookies.get("bm_sid"))
    tb = Toolbox(p, Speaker(s.user_id, "senior", "어르신"), lambda: app_db.connect(settings.db_path))
    return s, o, VoiceSession(tb, planner)


async def talk(session, *texts, prompt=None, ask=False):
    out = []

    async def emit(m):
        out.append(m)
    if ask:
        await session.ask_review(emit, prompt)
    for t in texts:
        await session.handle_text(t, emit)
    return out


def says(msgs):
    return [m["text"] for m in msgs if m["type"] == "say"]


def test_parse_stars_rules():
    assert parse_stars("별 네 개 줄게요") == 4 and parse_stars("4개") == 4 and parse_stars("다섯") == 5
    assert parse_stars("0점이요") == 0 and parse_stars("영 개") == 0 and parse_stars("만점이에요") == 5
    assert parse_stars("다섯 개 중에 세 개") == 3 and parse_stars("한 개") == 1
    assert parse_stars("네") is None and parse_stars("10점") is None and parse_stars("맛있었어요") is None
    assert is_later("나중에 할게요") and not is_later("맛있었어요")


def test_rate_order_tool_is_offered_to_llm():
    for role in ("senior", "guardian"):
        assert "rate_order" in {t["name"] for t in schemas_for(role)}


def test_review_prompt_event_then_voice_asks_and_saves_without_confirmation(app, api, settings, clock):
    planner = ScriptedPlanner()
    s, o, session = setup(app, api, settings, planner)
    clock.advance(seconds=61)
    jobs.run_once("reviews.prompt", api.conn)
    ev = api.events(s, types=("review.prompt",))
    assert len(ev) == 1
    msgs = run(talk(session, "음… 별 네 개 줄게요", prompt=ev[0]["payload"], ask=True))
    said = says(msgs)
    assert said[0] == "방금 드신 전복죽 어떠셨어요? 별 0개에서 5개 중에 몇 개 주실래요?"
    assert said[-1].startswith("별 4개") and planner.calls == 0          # LLM 없이, 확인 질문 없이 저장
    rv = api.row("SELECT rating, user_id FROM reviews WHERE order_id = ?", (o["id"],))
    assert rv["rating"] == 4 and rv["user_id"] == s.user_id
    assert s.ok("GET", "/api/reviews/pending")["orders"] == []


def test_voice_zero_stars_unclear_twice_and_later(app, api, settings):
    planner = ScriptedPlanner([{"say": "네, 말씀하세요"}])
    s, o, session = setup(app, api, settings, planner)
    msgs = run(talk(session, "글쎄요", "0개요", ask=True))           # prompt 없이 → 서버의 '아직 평가 안 한 주문'에서 찾는다
    said = says(msgs)
    assert "숫자로 말씀해 주세요" in said[1] and said[-1].startswith("별 0개")
    assert api.row("SELECT rating FROM reviews WHERE order_id = ?", (o["id"],))["rating"] == 0
    # 평가할 주문이 더 없으면 묻지 않는다
    out = run(talk(session, ask=True))
    assert out == [] and session.rating_ask is None
    # 나중에 → 저장 안 함
    rid = api.restaurant()
    mid = api.menu(rid, "흰죽", 6000, allergens=[])
    o2 = api.order(s.user_id, rid, [(mid, 1)], status="delivered")
    said = says(run(talk(session, "나중에 할게요", ask=True)))
    assert said[-1] == "알겠어요. 나중에 화면에서 별점을 주셔도 돼요"
    assert api.row("SELECT id FROM reviews WHERE order_id = ?", (o2["id"],)) is None


def test_llm_rate_order_tool_and_others_order_blocked(app, api, settings):
    planner = ScriptedPlanner([{"tool": "rate_order", "args": {"stars": 5}}, {"say": "고맙습니다"}])
    s, o, session = setup(app, api, settings, planner)
    run(talk(session, "아까 먹은 죽 별 다섯 개 줘"))
    assert api.row("SELECT rating FROM reviews WHERE order_id = ?", (o["id"],))["rating"] == 5
    # 남의 주문 id 로는 저장되지 않는다(서버가 404)
    other = api.general()
    rid = api.restaurant()
    mid = api.menu(rid, "흰죽", 6000, allergens=[])
    o2 = api.order(other.user_id, rid, [(mid, 1)], status="delivered")
    res = run(session.toolbox.call("rate_order", {"order_id": o2["public_id"], "stars": 1}))
    assert res["ok"] is False and res["error"]["code"] == "not_found"
    assert run(session.toolbox.call("rate_order", {"stars": 9}))["error"]["code"] == "invalid_argument"
    assert json.dumps(res, ensure_ascii=False)
