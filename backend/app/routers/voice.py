"""음성 비서 주소(계약 18절). 소유: voice-lead.

GET /api/voice/config   음성을 쓸 수 있는지(키·모델·역할·동의). 못 쓰면 화면은 버튼을 숨기지 않고 안내 문구를 보인다.
WS  /ws/voice?slot=..   쿠키 세션으로 인증. 세션 없음 → 닫기 4401, 역할이 안 됨 → 4403.

올림: start / text {text} / audio {data(base64), mime} / speak {text} / silence
내림: say {text, expects?} / audio {data, mime} / heard / thinking / listen / done / busy / error {code, message}
      changed {what} / ui {screen, order_id?}
"""
from __future__ import annotations

import asyncio
import base64
import binascii
import json
import logging

from fastapi import APIRouter, Depends, Request, WebSocket, WebSocketDisconnect
from starlette.concurrency import run_in_threadpool

from ..core import db, deps
from ..core.deps import Actor
from ..services import ui_settings
from ..voice.config import UNAVAILABLE_MESSAGE, VOICE_ROLES
from ..voice.engine import VoiceEngine, get_engine, has_voice_consent
from ..voice.platform import InProcessPlatform
from ..voice.session import VoiceSession
from ..voice.tools import Speaker, Toolbox

router = APIRouter(tags=["voice"])
log = logging.getLogger("bapmajung.voice")
CONSENT_MESSAGE = "음성 비서를 쓰려면 말한 내용을 외부 AI 로 보내는 것에 동의가 필요해요. 화면에서 동의해 주세요"
GREETING = {"senior": "밥마중 비서예요. 드시고 싶은 걸 말씀해 주세요.",
            "guardian": "밥마중 보호자 비서예요. 무엇을 도와드릴까요?"}
MAX_MESSAGE_CHARS = 8_000_000           # 녹음 base64 (약 5MB)
MAX_SPEAK_CHARS = 400


def voice_config_for(conn, actor: Actor, engine: VoiceEngine) -> dict:
    reason = engine.unavailable_reason(actor.role)
    s = ui_settings.get(conn, actor.user_id) or {}
    out = {"available": reason is None, "roles": list(VOICE_ROLES), "voice_rate": s.get("voice_rate", 1.0),
           "needs_consent": not has_voice_consent(conn, actor.user_id)}
    if reason:
        out["reason"] = reason
        out["message"] = UNAVAILABLE_MESSAGE
    return out


@router.get("/api/voice/config")
def voice_config(request: Request, conn=Depends(deps.get_db), actor: Actor = Depends(deps.current_actor)):
    return voice_config_for(conn, actor, get_engine(request.app))


def _load(st, token: str | None):
    conn = db.connect(st.db_path)
    try:
        actor = deps.load_actor(conn, st, token)
        if not actor:
            return None, None, False
        rate = (ui_settings.get(conn, actor.user_id) or {}).get("voice_rate", 1.0)
        return actor, rate, has_voice_consent(conn, actor.user_id)
    finally:
        conn.close()


def _consent(st, user_id: int) -> bool:
    conn = db.connect(st.db_path)
    try:
        return has_voice_consent(conn, user_id)
    finally:
        conn.close()


@router.websocket("/ws/voice")
async def ws_voice(ws: WebSocket):
    app = ws.app
    st = app.state.settings
    slot = deps.slot_of(ws)
    cookie = deps.cookie_name(slot)
    token = ws.cookies.get(cookie)
    actor, rate, _ = await run_in_threadpool(_load, st, token)
    await ws.accept()
    if not actor:
        await ws.close(code=4401)
        return
    if actor.role not in VOICE_ROLES:
        await ws.close(code=4403)
        return

    engine = get_engine(app)
    reason = engine.unavailable_reason(actor.role)
    speaker = Speaker(actor.user_id, actor.role, actor.display_name)
    platform = InProcessPlatform(app, cookie, token, slot)
    toolbox = Toolbox(platform, speaker, lambda: db.connect(st.db_path), confirm_ttl_sec=engine.settings.confirm_ttl_sec)
    session = VoiceSession(toolbox, engine.planner_factory(actor.role), engine.settings.max_tool_steps) if reason is None else None
    send_lock = asyncio.Lock()
    turn: asyncio.Task | None = None
    tts_wanted = True

    async def send(msg: dict) -> None:
        async with send_lock:
            await ws.send_text(json.dumps(msg, ensure_ascii=False))

    async def emit(msg: dict) -> None:
        await send(msg)
        if msg.get("type") == "say" and tts_wanted and engine.speech and await run_in_threadpool(_consent, st, actor.user_id):
            audio = await run_in_threadpool(engine.speech.synthesize, msg["text"], rate)
            if audio:
                await send({"type": "audio", "data": base64.b64encode(audio).decode("ascii"), "mime": "audio/mpeg"})

    async def gate() -> bool:
        """말을 외부 모델로 보내기 전 검사: 쓸 수 있는지, 동의했는지."""
        if session is None:
            await send({"type": "error", "code": reason, "message": UNAVAILABLE_MESSAGE})
            return False
        if not await run_in_threadpool(_consent, st, actor.user_id):
            await send({"type": "error", "code": "consent_required", "message": CONSENT_MESSAGE})
            return False
        return True

    async def run_turn(text: str | None, audio: tuple | None) -> None:
        try:
            if audio is not None:
                if engine.speech is None:
                    await send({"type": "error", "code": "no_api_key", "message": UNAVAILABLE_MESSAGE})
                    return
                await send({"type": "thinking"})
                text = await run_in_threadpool(engine.speech.transcribe, audio[0], audio[1])
                await send({"type": "heard", "text": text})
            await session.handle_text(text or "", emit)
        except WebSocketDisconnect:
            return
        except Exception as exc:
            log.error("음성 처리 실패: %s", type(exc).__name__)
            await send({"type": "error", "code": "server_error", "message": "잠깐 문제가 생겼어요. 화면을 눌러 주세요"})

    def start_turn(text=None, audio=None) -> bool:
        nonlocal turn
        if turn is not None and not turn.done():
            return False
        turn = asyncio.create_task(run_turn(text, audio))
        return True

    try:
        while True:
            raw = await ws.receive_text()
            if len(raw) > MAX_MESSAGE_CHARS:
                await send({"type": "error", "code": "too_large", "message": "녹음이 너무 길어요. 짧게 말씀해 주세요"})
                continue
            try:
                msg = json.loads(raw)
                kind = msg.get("type")
            except (ValueError, AttributeError):
                await send({"type": "error", "code": "invalid_message", "message": "보낸 내용을 읽을 수 없어요"})
                continue
            if kind == "start":
                tts_wanted = msg.get("tts", True) is not False
                if session is None:
                    await send({"type": "error", "code": reason, "message": UNAVAILABLE_MESSAGE})
                    continue
                await emit({"type": "say", "text": GREETING[actor.role]})
                await send({"type": "listen"})
            elif kind in ("text", "silence"):
                text = str(msg.get("text") or "") if kind == "text" else ""
                if kind == "text":
                    await send({"type": "heard", "text": text[:500]})
                if not text.strip() and (session is None or session.pending is None):
                    await send({"type": "done"})
                    continue
                if not await gate():
                    continue
                if not start_turn(text=text):
                    await send({"type": "busy"})
            elif kind == "audio":
                if not await gate():
                    continue
                try:
                    data = base64.b64decode(str(msg.get("data") or ""), validate=True)
                except (binascii.Error, ValueError):
                    await send({"type": "error", "code": "invalid_message", "message": "녹음을 읽을 수 없어요"})
                    continue
                if not start_turn(audio=(data, str(msg.get("mime") or "audio/webm"))):
                    await send({"type": "busy"})
            elif kind == "speak":
                # 화면 글을 읽어 주기만(대화 기록·툴 없음). 외부 TTS 로 보내므로 동의가 있어야 한다.
                if engine.speech is None or not await gate():
                    continue
                text = str(msg.get("text") or "")[:MAX_SPEAK_CHARS]
                audio = await run_in_threadpool(engine.speech.synthesize, text, rate) if text else b""
                if audio:
                    await send({"type": "audio", "data": base64.b64encode(audio).decode("ascii"), "mime": "audio/mpeg"})
            else:
                await send({"type": "error", "code": "invalid_message", "message": "모르는 요청이에요"})
    except WebSocketDisconnect:
        pass
    finally:
        if turn is not None and not turn.done():
            turn.cancel()
