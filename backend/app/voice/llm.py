"""툴 고르기(Planner). LLM 은 의도를 알아듣고 툴을 고르거나 대답할 말을 정할 뿐이다.

    planner.next_step(system=..., history=[...], tools=[...]) -> {"tool": 이름, "args": {...}} | {"say": "..."}

- history 항목: {"role": "user", "text"} / {"role": "assistant", "text"} / {"role": "tool", "name", "args", "result"}.
  result 에는 확인 번호가 들어가지 않는다(세션이 빼고 넘긴다).
- OpenAIPlanner 는 키가 있을 때만 만든다(유료 호출). 테스트는 가짜 Planner 를 쓴다.
"""
from __future__ import annotations

import json
from typing import Protocol

from .config import VoiceSettings

ROLE_TEXT = {
    "senior": "지금 말하는 분은 어르신 본인이에요. 존댓말로, 한 번에 한두 문장으로 짧고 쉽게 말해요. 음식점 목록 탐색은 하지 않고 추천 메뉴에서 고르게 도와요.",
    "guardian": "지금 말하는 분은 보호자예요. 가족 구성원 대신 할 때는 for_user_id 에 그 구성원의 user_id 를 넣어요(get_context 의 members).",
}

SYSTEM_PROMPT = """너는 '밥마중' 앱 안의 음성 비서다. 이 앱의 툴로만 돕는다. 앱 밖의 일(전화, 다른 앱, 일반 상식 검색)은 할 수 없다고 말한다.
규칙:
1. 가격·합계·남은 한도·주문 상태·알레르기 판단은 툴 결과에 있는 값만 말한다. 값이 없거나 null 이면 "확인된 정보가 없어요"라고 말하고 지어내지 않는다.
2. 알레르기·건강 정보가 없으면 "안전하다"고 말하지 않는다. 의학적 조언을 하지 않는다.
3. 주문·취소·승인·설정 변경은 prepare_* 툴만 부른다. 실제 실행은 사용자가 확인 질문에 '네'라고 답한 뒤 앱이 한다. 네가 주문됐다고 말하지 않는다.
4. 이 서비스는 테스트 모드다. 실제 결제·실제 배달이 되는 것처럼 말하지 않는다.
5. 툴이 오류를 주면 그 message 를 쉬운 말로 전한다.
6. 대답은 한국어, 화면에 그대로 읽어 줄 짧은 문장으로.
7. 사용자가 드신 음식에 별 개수(0~5개)를 말하면 rate_order 를 부른다. 별점은 돈이 오가지 않아 확인 없이 저장된다. 숫자를 지어내지 않는다.
{role_text}"""


def system_prompt(role: str) -> str:
    return SYSTEM_PROMPT.format(role_text=ROLE_TEXT.get(role, ""))


class Planner(Protocol):
    def next_step(self, *, system: str, history: list[dict], tools: list[dict]) -> dict: ...


def to_openai_messages(system: str, history: list[dict]) -> list[dict]:
    """세션 기록 → Chat Completions 메시지(툴 호출 짝 맞추기)."""
    msgs = [{"role": "system", "content": system}]
    for i, h in enumerate(history):
        if h["role"] == "tool":
            call_id = f"call_{i}"
            msgs.append({"role": "assistant", "content": None, "tool_calls": [
                {"id": call_id, "type": "function", "function": {"name": h["name"], "arguments": json.dumps(h.get("args") or {}, ensure_ascii=False)}}]})
            msgs.append({"role": "tool", "tool_call_id": call_id, "content": json.dumps(h.get("result"), ensure_ascii=False)[:6000]})
        else:
            msgs.append({"role": h["role"], "content": h.get("text") or ""})
    return msgs


def to_openai_tools(tools: list[dict]) -> list[dict]:
    return [{"type": "function", "function": {"name": t["name"], "description": t["description"], "parameters": t["parameters"]}}
            for t in tools]


def parse_openai_choice(message) -> dict:
    calls = getattr(message, "tool_calls", None) or []
    if calls:
        fn = calls[0].function
        try:
            args = json.loads(fn.arguments or "{}")
        except ValueError:
            args = {"__invalid__": fn.arguments}
        return {"tool": fn.name, "args": args if isinstance(args, dict) else {}}
    return {"say": (getattr(message, "content", None) or "").strip()}


class OpenAIPlanner:
    """OpenAI Chat Completions 의 함수 호출로 툴을 고른다. 모델 이름은 환경 변수(config.py). 테스트에서는 부르지 않는다."""

    def __init__(self, vs: VoiceSettings, api_key: str, client=None):
        if client is None:
            from openai import OpenAI
            client = OpenAI(api_key=api_key, base_url=vs.llm_base_url, timeout=60.0)
        self.client, self.vs = client, vs

    def next_step(self, *, system, history, tools) -> dict:
        kw = {}
        if self.vs.llm_reasoning_effort:
            kw["reasoning_effort"] = self.vs.llm_reasoning_effort
        r = self.client.chat.completions.create(model=self.vs.llm_model, messages=to_openai_messages(system, history),
                                                tools=to_openai_tools(tools), **kw)
        return parse_openai_choice(r.choices[0].message)
