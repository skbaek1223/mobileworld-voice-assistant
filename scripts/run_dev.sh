#!/usr/bin/env bash
# 개발 서버 실행:  scripts/run_dev.sh [포트]        (기본 8610, backend-engineer 포트 대역 8610~8619)
#
# - 워커 1개(SQLite 쓰기를 한 프로세스에서만 — D11). --reload 를 쓰려면 BM_RELOAD=1.
# - 포트마다 DB 파일이 따로다(var/dev_<포트>.db) → 여럿이 동시에 띄워도 서로의 데이터가 섞이지 않는다.
#   다른 파일을 쓰려면 BM_DB_PATH 를 준다. 처음부터 다시 하려면 그 파일을 지운다.
# - 데모 데이터(데모 가족·데모 음식점·조사 음식점)와 데모 운영자(demoadmin)는 기본으로 넣는다. 끄려면 BM_DEMO_SEED=0, BM_DEMO_ADMIN=0.
# - .env 가 있으면 읽는다(값은 출력하지 않는다). 읽지 않으려면 BM_NO_DOTENV=1.
# - 끄기: kill "$(cat var/run_dev_<포트>.pid)"   ← 이름으로 죽이지 않는다(pkill -f 금지)
set -euo pipefail
cd "$(dirname "$0")/.."
PORT="${1:-8610}"
if [ -f .env ] && [ "${BM_NO_DOTENV:-0}" != "1" ]; then set -a; . ./.env; set +a; fi
mkdir -p var
export BM_ENV="${BM_ENV:-dev}"
export BM_DEMO_SEED="${BM_DEMO_SEED:-1}"
export BM_DEMO_ADMIN="${BM_DEMO_ADMIN:-1}"      # 개발 서버(127.0.0.1)에서는 데모 운영자도 만든다. 공개 배포에서는 0
export BM_DB_PATH="${BM_DB_PATH:-var/dev_${PORT}.db}"
export BM_LOG_DIR="${BM_LOG_DIR:-var/log}"
echo $$ > "var/run_dev_${PORT}.pid"
RELOAD=()
if [ "${BM_RELOAD:-0}" = "1" ]; then RELOAD=(--reload --reload-dir backend); fi
echo "밥마중 개발 서버: http://127.0.0.1:${PORT}  (DB ${BM_DB_PATH}, 데모 시드 ${BM_DEMO_SEED}, pid $$)"
exec .venv/bin/python -m uvicorn app.main:app --app-dir backend --host "${BM_HOST:-127.0.0.1}" --port "${PORT}" --workers 1 "${RELOAD[@]}"
