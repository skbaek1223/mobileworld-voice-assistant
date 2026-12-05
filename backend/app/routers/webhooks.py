"""PG 웹훅 수신 (계약 14절, 결제 설계 8-4). 소유: payment-engineer.

서명 검증(원문 그대로) → 5분 넘은 전송 거부(401) → 중복이면 바로 200 → 저장 후 200 → 처리는 응답 뒤(BackgroundTasks).
처리는 웹훅 본문이 아니라 PG 를 다시 조회한 현재 상태를 기준으로 한다. CSRF 검사 대상이 아니다(main.py 의 CSRF_EXEMPT_PREFIXES).
"""
from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Depends, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from ..core import deps
from ..services import payments
from ..services.pg import WebhookRejected

router = APIRouter(prefix="/api/webhooks", tags=["webhooks"])
MAX_BODY = 64 * 1024


@router.post("/pg/{provider}")
async def pg_webhook(provider: str, request: Request, background: BackgroundTasks, conn=Depends(deps.get_db)):
    raw = await request.body()
    if len(raw) > MAX_BODY:
        return JSONResponse({"error": {"code": "too_large", "message": "본문이 너무 커요"}}, status_code=413)
    try:
        event_id = await run_in_threadpool(payments.receive_webhook, conn, provider, dict(request.headers), raw)
    except WebhookRejected:
        return JSONResponse({"error": {"code": "invalid_signature", "message": "서명을 확인할 수 없어요"}}, status_code=401)
    if event_id is not None:
        background.add_task(payments.process_webhook_bg, payments._db_path(conn), event_id)
    return {"ok": True, "duplicate": event_id is None}
