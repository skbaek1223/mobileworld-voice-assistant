# T011 — Phase 10 준비: 배포 환경 조사 (담당: devops-engineer)
## 목표
"기존 배포 환경을 우선 재사용"하되 한계를 정확히 알고, 대안을 공식 문서로 비교한다.
## 기존 환경 (읽기만, 건드리지 말 것)
서버13에서 시연 서버가 `127.0.0.1:8443`에 떠 있고, `cloudflared` 임시 터널(trycloudflare quick tunnel)로 공개 주소를 받는다.
재시작하면 주소가 바뀐다. 실행 방법은 `/mnt/raid6/jiminj0420/coursework/bapmajung_web/` 의 server.log·tunnel.log 로 확인(.env 는 읽지 않는다).
## 조사할 것 (공식 문서 URL·확인 날짜 필수)
1. Cloudflare quick tunnel 의 공식 제약: 동시 요청 한도, **SSE(Server-Sent Events) 지원 여부**, WebSocket 지원, 가동 보장, 약관상 용도.
   → 실시간 주문 알림을 SSE/WebSocket/폴링 중 무엇으로 해야 하는지 결론.
2. 계정이 있을 때의 Cloudflare 이름 있는 터널(고정 주소) 조건.
3. Render, Railway, Fly.io, Vercel, Supabase: 무료·최저 요금, 서버 실행 방식(상시 프로세스 가능 여부), **영구 디스크(SQLite 가능 여부)**,
   WebSocket, 잠자기 정책, 외부 API 호출, HTTPS. FastAPI + SQLite 단일 서버에 맞는지.
4. SQLite 유지 vs PostgreSQL 전환: 이 서비스 규모(베타, 단일 서버)에서의 근거(WAL, 쓰기 직렬화)와 전환이 필요한 조건.
## 산출물 (쓸 수 있는 파일)
`docs/research/deployment_options.md` — 비교표, 권고안(1순위·대안), 각 안에서 **CEO 가 준비해야 하는 계정·권한·비용**, 백업·복구·상태 확인·로그 방법 초안
## 완료 조건
비교표의 각 칸에 출처가 있고, 확인 못 한 칸은 "미확인". 계정을 만들거나 무엇도 배포하지 않는다(조사만).
