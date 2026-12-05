"""대화 흐름(연결 1개 = 로그인한 사용자 1명). 옛 assistant/session.py 의 규칙을 v6 에 맞게 줄여 가져왔다.

한 번 말할 때(handle_text):
1. 확인 질문을 기다리는 중이면 예/아니요 판별(confirm.py, LLM 없음).
   - 네 → 짝 툴(commit)을 서버 확인 번호로 실행. 아니요 → 하지 않음. 애매 → 한 번 더 묻고, 또 애매하면 하지 않음.
   - "아니, ○○로 해 줘"처럼 새 요청이 섞인 거절은 확인을 버리고 새 요청으로 처리한다.
2. 아니면 Planner 가 툴을 고르는 것을 최대 N번 반복한다. prepare_* 가 성공하면 확인 질문을 읽고 대답을 기다린다.
3. 범위 차단: 등록되지 않은 툴·역할에 없는 툴·짝 툴은 실행하지 않는다.

LLM 은 확인 번호를 보지 못하고, 짝 툴을 부를 수 없다 → **사용자의 '네' 없이 주문·취소·승인·설정 변경이 나갈 길이 없다.**

별점 묻기(D32, T037): `review.prompt` 이벤트를 받은 화면이 음성 세션에 알리면 `ask_review` 가 먼저 묻는다
("방금 드신 ○○ 어떠셨어요? 별 0개에서 5개 중에 몇 개 주실래요?"). 다음 말에서 숫자를 규칙으로 알아들으면(stars.py, LLM 없음)
확인 질문 없이 `rate_order` 로 저장한다(돈이 오가지 않음). "나중에"면 묻지 않고, 두 번 못 알아들으면 평소 대화로 넘긴다.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Awaitable, Callable

from anyio import to_thread

from .confirm import classify_yes_no, is_bare_no
from .llm import Planner, system_prompt
from .stars import is_later, parse_stars
from .tools import ERROR_SAY, Toolbox

log = logging.getLogger("bapmajung.voice")
Emit = Callable[[dict], Awaitable[None]]

FALLBACK = "죄송해요, 잘 모르겠어요. 화면을 눌러 주세요"
CANCELED = "알겠어요. 하지 않을게요"
ASK_AGAIN = "'네' 또는 '아니요'로 말씀해 주세요. "
STARS_AGAIN = "별 0개에서 5개 중에 숫자로 말씀해 주세요. 예를 들어 '별 네 개'처럼요"
STARS_LATER = "알겠어요. 나중에 화면에서 별점을 주셔도 돼요"
MAX_HISTORY = 30


@dataclass
class Pending:
    token: str
    commit: str
    question: str
    asked_again: bool = False


@dataclass
class RatingAsk:
    order_id: str
    question: str
    asked_again: bool = False


@dataclass
class VoiceSession:
    toolbox: Toolbox
    planner: Planner
    max_steps: int = 6
    history: list = field(default_factory=list)
    pending: Pending | None = None
    rating_ask: RatingAsk | None = None

    async def say(self, emit: Emit, text: str, **extra) -> None:
        msg = {"type": "say", "text": text}
        msg.update(extra)
        await emit(msg)
        self.history.append({"role": "assistant", "text": text})

    async def handle_text(self, text: str, emit: Emit) -> None:
        text = (text or "").strip()[:500]
        try:
            if self.pending:
                if await self._answer(text, emit):
                    return
            elif self.rating_ask:
                if await self._answer_rating(text, emit):
                    return
            if not text:
                await emit({"type": "done"})
                return
            self.history.append({"role": "user", "text": text})
            await self._plan(emit)
        finally:
            del self.history[:-MAX_HISTORY]

    async def _answer(self, text: str, emit: Emit) -> bool:
        """확인 대기 중의 대답. 처리했으면 True(새 요청이 섞인 거절이면 False — 이어서 Planner 로)."""
        p = self.pending
        verdict = classify_yes_no(text, "ko", p.question)
        if verdict == "yes":
            self.pending = None
            self.history.append({"role": "user", "text": text})
            await emit({"type": "thinking"})
            res = await self.toolbox.commit(p.commit, p.token)
            self.history.append({"role": "tool", "name": p.commit, "args": {}, "result": _for_llm(res)})
            await self._after_tool(res, emit)
            await self.say(emit, res["say"] if res.get("ok") else res["error"]["message"])
            await emit({"type": "done"})
            return True
        if verdict == "no":
            self.pending = None
            if is_bare_no(text):
                self.history.append({"role": "user", "text": text})
                await self.say(emit, CANCELED)
                await emit({"type": "done"})
                return True
            return False
        if not p.asked_again and text:
            p.asked_again = True
            await self.say(emit, ASK_AGAIN + p.question, expects="yes_no")
            await emit({"type": "listen"})
            return True
        self.pending = None
        await self.say(emit, CANCELED)
        await emit({"type": "done"})
        return True

    async def ask_review(self, emit: Emit, prompt: dict | None = None) -> bool:
        """별점을 먼저 묻는다. prompt = review.prompt 이벤트 payload({order_id, question, ...}). 없으면 서버의 '아직 평가 안 한 주문' 중
        가장 최근 것. 확인 질문을 기다리는 중이면 끼어들지 않는다. 물었으면 True."""
        if self.pending is not None:
            return False
        p = prompt or {}
        if not p.get("order_id"):
            pend = await self.toolbox.pending_reviews()
            if not pend:
                return False
            p = pend[0]
        from ..services.reviews import prompt_text
        q = p.get("question") or prompt_text((p.get("restaurant") or {}).get("name"), p.get("menu_names") or [])
        self.rating_ask = RatingAsk(p["order_id"], q)
        await self.say(emit, q, expects="stars")
        await emit({"type": "listen"})
        return True

    async def _answer_rating(self, text: str, emit: Emit) -> bool:
        """별점 질문의 대답. 처리했으면 True(두 번 못 알아들으면 False — 이어서 Planner 로)."""
        ask = self.rating_ask
        stars = parse_stars(text)
        if stars is not None:
            self.rating_ask = None
            self.history.append({"role": "user", "text": text})
            args = {"order_id": ask.order_id, "stars": stars}
            res = await self.toolbox.call("rate_order", args)
            self.history.append({"role": "tool", "name": "rate_order", "args": args, "result": _for_llm(res)})
            await self.say(emit, res["say"] if res.get("ok") else res["error"]["message"])
            await emit({"type": "done"})
            return True
        if is_later(text) or not text:
            self.rating_ask = None
            self.history.append({"role": "user", "text": text})
            await self.say(emit, STARS_LATER)
            await emit({"type": "done"})
            return True
        if not ask.asked_again:
            ask.asked_again = True
            self.history.append({"role": "user", "text": text})
            await self.say(emit, STARS_AGAIN, expects="stars")
            await emit({"type": "listen"})
            return True
        self.rating_ask = None
        return False

    async def _plan(self, emit: Emit) -> None:
        tools = self.toolbox.schemas()
        names = {t["name"] for t in tools}
        system = system_prompt(self.toolbox.me.role)
        for _ in range(self.max_steps):
            await emit({"type": "thinking"})
            try:
                step = await to_thread.run_sync(lambda: self.planner.next_step(system=system, history=list(self.history), tools=tools))
            except Exception as exc:
                log.error("음성 LLM 호출 실패: %s", type(exc).__name__)
                await emit({"type": "error", "code": "model_unavailable", "message": "지금은 말로 하기가 어려워요. 화면을 눌러 주세요"})
                await self.say(emit, FALLBACK)
                await emit({"type": "done"})
                return
            if not isinstance(step, dict):
                break
            if step.get("tool"):
                name, args = step["tool"], step.get("args") or {}
                if name not in names:                                  # 범위 차단(짝 툴·다른 역할의 툴·없는 툴)
                    res = {"ok": False, "error": {"code": "unknown_tool", "message": ERROR_SAY["unknown_tool"]}}
                else:
                    res = await self.toolbox.call(name, args)
                self.history.append({"role": "tool", "name": name, "args": args, "result": _for_llm(res)})
                await self._after_tool(res, emit)
                conf = res.get("confirm") if res.get("ok") else None
                if conf:
                    self.pending = Pending(conf["token"], conf["commit"], conf["question"])
                    await self.say(emit, conf["question"], expects="yes_no")
                    await emit({"type": "listen"})
                    return
                continue
            text = (step.get("say") or "").strip()
            if text:
                await self.say(emit, text)
                await emit({"type": "done"})
                return
            break
        await self.say(emit, FALLBACK)
        await emit({"type": "done"})

    @staticmethod
    async def _after_tool(res: dict, emit: Emit) -> None:
        if res.get("changed"):
            await emit({"type": "changed", "what": res["changed"]})
        if res.get("ui"):
            await emit(res["ui"])


def _for_llm(res: dict) -> dict:
    """LLM 에게 줄 툴 결과: 확인 번호·화면 신호를 뺀다."""
    out = {k: v for k, v in res.items() if k not in ("confirm", "ui", "changed")}
    if res.get("confirm"):
        out["awaiting_user_confirmation"] = True
    return out
