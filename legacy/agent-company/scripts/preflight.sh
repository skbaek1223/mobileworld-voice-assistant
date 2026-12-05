#!/usr/bin/env bash
# 실행 전 점검: 이 서버에서 밤샘 실행이 가능한지 확인한다.
cd "$(dirname "$0")/.." || exit 1
ok=1

echo "[1] 서버: $(hostname)"

if command -v claude >/dev/null 2>&1; then
  echo "[2] claude 설치됨: $(claude --version 2>/dev/null)"
else
  echo "[2] ✗ claude 명령이 없어요. 이 서버에 Claude Code를 설치하세요."; ok=0
fi

if command -v python3 >/dev/null 2>&1; then
  echo "[3] python3: $(python3 --version)"
else
  echo "[3] ✗ python3가 없어요."; ok=0
fi

code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 8 https://api.anthropic.com || true)
if [ -n "$code" ] && [ "$code" != "000" ]; then
  echo "[4] Anthropic 서버 연결 OK (HTTP $code)"
else
  echo "[4] ✗ api.anthropic.com에 연결할 수 없어요."
  echo "    외부 접속이 막힌 서버예요 (오늘 기준 9번 서버가 이 상태). 13번처럼 외부 접속이 되는 서버에서 실행하세요."
  ok=0
fi

if command -v claude >/dev/null 2>&1; then
  if claude auth status >/dev/null 2>&1; then
    echo "[5] 로그인 OK"
  else
    echo "[5] ✗ 로그인 안 됨. 'claude'를 한 번 실행해서 로그인하세요 (SSH면 'claude auth login')."; ok=0
  fi
fi

if python3 -c "from playwright.sync_api import sync_playwright
with sync_playwright() as p: p.chromium.launch().close()" >/dev/null 2>&1; then
  echo "[6] Playwright + headless Chromium OK (scripts/e2e.py 사용 가능)"
else
  echo "[6] ✗ Playwright/Chromium 실행 불가. 사람이 'python3 -m pip install playwright && python3 -m playwright install chromium' 실행 (밤샘 중 에이전트 설치 금지)"; ok=0
fi

if [ -f .claude/overnight.settings.json ] && python3 -c "import json;json.load(open('.claude/overnight.settings.json'))" 2>/dev/null; then
  echo "[7] 밤샘 설정 .claude/overnight.settings.json OK"
else
  echo "[7] ✗ .claude/overnight.settings.json 이 없거나 JSON 오류"; ok=0
fi

if python3 -c "import pptx" 2>/dev/null && command -v soffice >/dev/null 2>&1 && command -v pdftoppm >/dev/null 2>&1; then
  echo "[9] (v4) python-pptx + LibreOffice + pdftoppm OK (피치덱 생성·렌더링 가능)"
else
  echo "[9] ✗ (v4) python-pptx/soffice/pdftoppm 중 없는 것이 있음. 사람이 'python3 -m pip install python-pptx' 실행"; ok=0
fi

echo "[8] GPU 제한: CUDA_VISIBLE_DEVICES=${CUDA_VISIBLE_DEVICES:-설정 안 됨} (이 실험은 GPU를 쓰지 않아요)"

if [ "$ok" = 1 ]; then echo "→ 점검 통과"; exit 0; else echo "→ 점검 실패: 위 ✗ 항목을 먼저 해결하세요"; exit 1; fi
