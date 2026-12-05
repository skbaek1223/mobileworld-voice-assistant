"""말소리 ↔ 글(STT/TTS). 옛 legacy/voice/assistant/webapp/voice.py 를 가져와 모델 이름을 환경 변수로 뺐다(D10).

    transcribe(audio: bytes, mime: str) -> str
    synthesize(text: str, rate: float = 1.0) -> bytes (mp3)

키가 없으면 만들지 않는다(라우터가 "지금은 말로 하기가 어려워요"로 안내). 테스트는 가짜 Speech 를 쓴다.
속도(voice_rate)는 지시문으로 전한다 — 모델이 실제로 따르는지는 유료 호출이 필요해 미확인.
"""
from __future__ import annotations

import logging
import threading
from collections import OrderedDict
from typing import Protocol

from .config import VoiceSettings

log = logging.getLogger("bapmajung.voice")
ELDER_VOICE = ("Speak Korean in a soft, gentle, smiling voice, like a caring granddaughter talking to her grandmother. "
               "Clear pronunciation and small natural pauses between sentences. Never sound robotic or like an announcement.")
RATE_TEXT = {0.8: " Speak slowly.", 1.0: "", 1.2: " Speak a little faster than normal."}
MIME_EXT = {"audio/webm": "webm", "audio/ogg": "ogg", "audio/mp4": "mp4", "audio/aac": "m4a", "audio/x-m4a": "m4a",
            "audio/mpeg": "mp3", "audio/wav": "wav"}
MAX_AUDIO_BYTES = 5 * 1024 * 1024


class Speech(Protocol):
    def transcribe(self, audio: bytes, mime: str) -> str: ...
    def synthesize(self, text: str, rate: float = 1.0) -> bytes: ...


def extension_for(mime: str) -> str:
    return MIME_EXT.get((mime or "").split(";")[0].strip().lower(), "webm")


class OpenAISpeech:
    def __init__(self, vs: VoiceSettings, api_key: str, client=None):
        if client is None:
            from openai import OpenAI
            client = OpenAI(api_key=api_key, base_url=vs.llm_base_url, timeout=60.0)
        self.client, self.vs = client, vs
        self._cache: OrderedDict[tuple, bytes] = OrderedDict()
        self._lock = threading.Lock()

    def transcribe(self, audio: bytes, mime: str) -> str:
        if not audio or len(audio) > MAX_AUDIO_BYTES:
            return ""
        name = f"speech.{extension_for(mime)}"
        for model in (self.vs.stt_model, self.vs.stt_fallback_model):
            try:
                r = self.client.audio.transcriptions.create(model=model, file=(name, audio), language="ko")
                return (r.text or "").strip()
            except Exception as exc:
                log.warning("STT 실패(%s): %s", model, type(exc).__name__)
        return ""

    def synthesize(self, text: str, rate: float = 1.0) -> bytes:
        key = (text, rate)
        with self._lock:
            if key in self._cache:
                self._cache.move_to_end(key)
                return self._cache[key]
        audio = b""
        try:
            audio = self.client.audio.speech.create(model=self.vs.tts_model, voice=self.vs.tts_voice, input=text,
                                                    instructions=ELDER_VOICE + RATE_TEXT.get(rate, ""), response_format="mp3").content
        except Exception as exc:
            log.warning("TTS 실패(%s): %s — 대체 모델로", self.vs.tts_model, type(exc).__name__)
            try:
                audio = self.client.audio.speech.create(model=self.vs.tts_fallback_model, voice=self.vs.tts_voice, input=text,
                                                        response_format="mp3", speed=rate).content
            except Exception as exc2:
                log.error("TTS 실패: %s", type(exc2).__name__)
                return b""
        with self._lock:
            self._cache[key] = audio
            while len(self._cache) > 200:
                self._cache.popitem(last=False)
        return audio
