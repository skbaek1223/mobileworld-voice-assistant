"""음성 설정. 모델 이름은 전부 환경 변수(D10). 교체는 CEO 결정(C01) 뒤라 기본값은 옛 음성 서버 그대로다.

키 값은 읽어서 '있는지'만 본다. 값을 로그·응답에 넣지 않는다. `.env` 파일을 직접 읽지 않는다(run_dev.sh 가 환경 변수로 넘긴다).
"""
from __future__ import annotations

import importlib.util
import os
from dataclasses import dataclass

VOICE_ROLES = ("senior", "guardian")          # 아동은 미정(계약 18절) — child-ux-specialist 결정 전까지 열지 않는다
UNAVAILABLE_MESSAGE = "지금은 말로 하기가 어려워요. 화면을 눌러 주세요"


@dataclass(frozen=True)
class VoiceSettings:
    enabled: bool = True
    has_api_key: bool = False
    openai_installed: bool = False
    llm_base_url: str | None = None
    llm_model: str = "gpt-5"                       # 옛 음성 서버 기본값(webapp/server.py WebConfig). 2026-12-11 종료 예정 — C01
    llm_reasoning_effort: str | None = "minimal"
    stt_model: str = "gpt-4o-mini-transcribe"
    stt_fallback_model: str = "whisper-1"
    tts_model: str = "gpt-4o-mini-tts"
    tts_fallback_model: str = "tts-1"
    tts_voice: str = "cedar"
    confirm_ttl_sec: int = 120                     # 확인 번호 유효 시간(옛 모의 앱과 같음)
    max_tool_steps: int = 6                        # 한 번 말할 때 툴을 부를 수 있는 최대 횟수

    def unavailable_reason(self) -> str | None:
        if not self.enabled or not self.openai_installed:
            return "model_unavailable"
        if not self.has_api_key:
            return "no_api_key"
        return None


def load_voice_settings(env=None) -> VoiceSettings:
    e = os.environ if env is None else env
    effort = (e.get("BM_VOICE_REASONING_EFFORT") or "minimal").strip()
    return VoiceSettings(
        enabled=(e.get("BM_VOICE_ENABLED") or "1").strip().lower() not in ("0", "false", "no", "off"),
        has_api_key=bool((e.get("OPENAI_API_KEY") or "").strip()),
        openai_installed=importlib.util.find_spec("openai") is not None,
        llm_base_url=(e.get("BM_VOICE_LLM_BASE_URL") or "").strip() or None,
        llm_model=(e.get("BM_VOICE_LLM_MODEL") or VoiceSettings.llm_model).strip(),
        llm_reasoning_effort=None if effort.lower() in ("", "none") else effort,
        stt_model=(e.get("BM_VOICE_STT_MODEL") or VoiceSettings.stt_model).strip(),
        stt_fallback_model=(e.get("BM_VOICE_STT_FALLBACK_MODEL") or VoiceSettings.stt_fallback_model).strip(),
        tts_model=(e.get("BM_VOICE_TTS_MODEL") or VoiceSettings.tts_model).strip(),
        tts_fallback_model=(e.get("BM_VOICE_TTS_FALLBACK_MODEL") or VoiceSettings.tts_fallback_model).strip(),
        tts_voice=(e.get("BM_VOICE_TTS_VOICE") or VoiceSettings.tts_voice).strip(),
    )
