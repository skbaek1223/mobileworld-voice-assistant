#!/usr/bin/env bash
# 공개 베타 실행 (서버13): FastAPI 1워커 + Cloudflare 임시 터널(quick tunnel).
#  사용: deploy/run_beta.sh start | stop | status
#  - 포트 8670(127.0.0.1에만). DB var/beta.db. 비밀값은 var/beta_secret(600)에 한 번 만들어 둔다.
#  - 운영자 계정은 var/beta_admin(600)의 아이디·비밀번호로 만든다(문서·커밋에 적지 않음).
#  - 데모 가족·데모 가게·안암 후보 음식점 시드, 데모로 둘러보기 켬. 데모 운영자(demoadmin)는 끔.
#  - 결제는 내부 테스트 PG(mock). OpenAI 키를 넣지 않아 음성은 "준비 중" 안내.
#  - 임시 터널은 재시작마다 주소가 바뀌고 가동 보장이 없다(고정 주소는 C04).
set -euo pipefail
cd "$(dirname "$0")/.."
PORT=8670; CF=/mnt/raid6/jiminj0420/bin/cloudflared
mkdir -p var
case "${1:-status}" in
server)  # 터널(주소)은 그대로 두고 서버만 다시 켠다
  [ -f var/beta_server.pid ] && kill "$(cat var/beta_server.pid)" 2>/dev/null; sleep 1
  U=$(cat var/beta_url)
  SKIP_TUNNEL=1 "$0" _serve;;
_serve) U=$(cat var/beta_url);&
start)
  [ -f var/beta_secret ] || (umask 077; python3 -c "import secrets;print(secrets.token_urlsafe(64))" > var/beta_secret)
  [ -f var/beta_admin ] || (umask 077; python3 -c "import secrets;print('opsadmin');print(secrets.token_urlsafe(12))" > var/beta_admin)
  if [ -z "${SKIP_TUNNEL:-}" ]; then
  setsid nohup "$CF" tunnel --no-autoupdate --url "http://127.0.0.1:$PORT" > var/beta_tunnel.log 2>&1 < /dev/null & echo $! > var/beta_tunnel.pid
  for i in $(seq 60); do U=$(grep -o 'https://[a-z0-9-]*\.trycloudflare\.com' var/beta_tunnel.log | grep -v '//api\.' | head -1 || true); [ -n "$U" ] && break; sleep 1; done
  echo "$U" > var/beta_url
  fi
  ( export BM_ENV=prod BM_SECRET_KEY="$(cat var/beta_secret)" BM_DB_PATH=var/beta.db BM_LOG_DIR=var/log_beta \
      BM_COOKIE_SECURE=1 BM_TRUST_PROXY_HEADERS=1 BM_DEMO_SEED=1 BM_DEMO_LOGIN=1 BM_DEMO_ADMIN=0 \
      BM_ADMIN_LOGIN_ID="$(sed -n 1p var/beta_admin)" BM_ADMIN_PASSWORD="$(sed -n 2p var/beta_admin)" \
      PAYMENT_PROVIDER=mock PAYMENT_RETURN_BASE_URL="$U" BM_ALLOWED_ORIGINS="$U" \
      OPENAI_API_KEY="$( [ -f var/beta_openai ] && cat var/beta_openai )"   # 음성: 옛 시연 서버와 같은 키(파일 600, var/ 는 git 제외)
    setsid nohup .venv/bin/python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port $PORT --workers 1 --proxy-headers --no-access-log \
      > var/beta_server.log 2>&1 < /dev/null & echo $! > var/beta_server.pid )
  for i in $(seq 40); do curl -s -o /dev/null -w "%{http_code}" "http://127.0.0.1:$PORT/healthz" 2>/dev/null | grep -q 200 && break; sleep 0.5; done
  echo "server pid $(cat var/beta_server.pid), tunnel pid $(cat var/beta_tunnel.pid)"; echo "URL $U";;
stop)
  for f in var/beta_server.pid var/beta_tunnel.pid; do [ -f $f ] && kill "$(cat $f)" 2>/dev/null || true; done; echo stopped;;
status)
  for f in var/beta_server.pid var/beta_tunnel.pid; do [ -f $f ] && ps -p "$(cat $f)" -o pid=,etime=,comm= || echo "$f 없음"; done
  [ -f var/beta_url ] && echo "URL $(cat var/beta_url)"; curl -s -m 5 "http://127.0.0.1:$PORT/healthz"; echo;;
esac
