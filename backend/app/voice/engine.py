"""음성 기능을 켤 수 있는지와, 연결마다 쓸 Planner·Speech 를 만드는 곳.

- 운영: OPENAI_API_KEY 가 환경 변수에 있고 openai 패키지가 있으면 OpenAIPlanner·OpenAISpeech. 없으면 "준비 중"(available=false).
- 테스트: `app.state.voice_engine = VoiceEngine(settings, planner_factory=..., speech=...)` 로 가짜를 끼운다(유료 호출 없음).
- 외부 LLM 으로 말을 보내려면 그 사용자의 `voice_llm` 동의가 있어야 한다(계약 17·18절, FR-137). 동의 표는 읽기만 한다.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Callable

from .config import VOICE_ROLES, VoiceSettings, load_voice_settings
from .llm import Planner
from .speech import Speech


@dataclass
class VoiceEngine:
    settings: VoiceSettings = field(default_factory=VoiceSettings)
    planner_factory: Callable[[str], Planner] | None = None      # role -> Planner
    speech: Speech | None = None

    def unavailable_reason(self, role: str) -> str | None:
        if role not in VOICE_ROLES:
            return "role_not_supported"
        if self.planner_factory is None:
            return self.settings.unavailable_reason() or "model_unavailable"
        return None


def default_engine(env=None) -> VoiceEngine:
    vs = load_voice_settings(env)
    if vs.unavailable_reason():
        return VoiceEngine(vs)
    key = (os.environ if env is None else env).get("OPENAI_API_KEY", "").strip()
    try:
        from .llm import OpenAIPlanner
        from .speech import OpenAISpeech
        planner = OpenAIPlanner(vs, key)
        speech = OpenAISpeech(vs, key)
    except Exception:                       # 패키지·설정 문제 → 음성만 끄고 서비스는 그대로
        return VoiceEngine(vs)
    return VoiceEngine(vs, planner_factory=lambda role: planner, speech=speech)


def get_engine(app) -> VoiceEngine:
    eng = getattr(app.state, "voice_engine", None)
    if eng is None:
        st = getattr(app.state, "settings", None)
        # 테스트 환경에서는 키가 있어도 진짜 모델을 만들지 않는다(유료 호출 금지). 테스트가 가짜를 끼운다.
        eng = VoiceEngine(load_voice_settings({})) if getattr(st, "env", "") == "test" else default_engine()
        app.state.voice_engine = eng
    return eng


def has_voice_consent(conn, user_id: int) -> bool:
    r = conn.execute("SELECT granted, withdrawn_at FROM consents WHERE user_id = ? AND kind = 'voice_llm' ORDER BY id DESC LIMIT 1",
                     (user_id,)).fetchone()
    return bool(r and r["granted"] and not r["withdrawn_at"])
