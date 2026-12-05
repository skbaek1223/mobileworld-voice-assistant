# 배포 환경 조사 (T011)

확인 날짜: 2026-12-04. 조사만 했고 계정 생성·배포·프로세스 변경은 하지 않았다. 공식 문서 페이지를 읽어 확인한 것만 적고, 페이지에 없던 것은 `미확인`이다.
가격·한도는 바뀔 수 있으니 계정을 만들기 직전에 같은 페이지를 다시 확인할 것.

## 1. 기존 환경(서버13 + trycloudflare 임시 터널)

직접 확인한 것(로그·pid 파일, 2026-12-04):
- 앱: `.venv/bin/python -m mobile_world.assistant.webapp --host 127.0.0.1 --port 8443 ...` (서버 pid 파일 기준 실행 중).
- 터널: `cloudflared tunnel --no-autoupdate --url http://127.0.0.1:8443`, 버전 2025.8.1, 2026-11-18 12:06Z 에 생성(`tunnel.log`).
- `tunnel.log` 81줄 중 `ERR` 가 26줄. 12-03 15:32Z 에도 "failed to serve tunnel connection" 후 재연결(`Registered tunnel connection`)이 기록돼 있다. 즉 연결이 끊겼다 다시 붙는 일이 실제로 있었다.
- 기존 앱은 WebSocket(`ws_endpoint`)을 쓴다(`server.log`에 connected/disconnected). 다만 그것이 터널을 거친 연결인지는 로그만으로는 **미확인**.

### 1-1. Quick tunnel 공식 제약
출처: https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/do-more-with-tunnels/trycloudflare/ (2026-12-04 확인)
| 항목 | 문서 내용 |
|---|---|
| 동시 요청 | 터널당 처리 중인 요청 최대 200개, 초과 시 429 |
| SSE | **지원하지 않음**(문서 명시) |
| WebSocket | 해당 페이지에 언급 없음 → **미확인**. 일반 Tunnel 개요 페이지(https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/)에도 WebSocket·SSE 언급 없음 |
| 가동 보장 | "no uptime guarantee" |
| 용도 | 테스트·개발용. 운영은 일반(이름 있는) Cloudflare Tunnel 권장 |
| 주소 | 터널을 만들 때마다 호스트명이 바뀜(재시작 = 주소 변경) |
| 약관 | 위 페이지에 약관 항목 없음. 일반 약관(https://www.cloudflare.com/website-terms/)은 터널을 따로 언급하지 않고 "호스팅 서비스가 아니라 pass-through 네트워크"라고만 함 → quick tunnel 의 약관상 허용 용도는 **미확인** |

### 1-2. 실시간 주문 알림 방식 결론
- **SSE 는 quick tunnel 에서 쓰지 않는다**(공식 미지원). WebSocket 은 공식 확인이 없어 quick tunnel 위에서 의존하지 않는다.
- 권고: **짧은 주기 폴링(예: 3~5초, 화면이 보일 때만, `If-None-Match`/`since_id` 로 가볍게)을 기본**으로 하고, 서버 쪽 알림 채널은 나중에 SSE/WebSocket 으로 바꿀 수 있게 "이벤트 목록 조회 API" 한 군데로 감싼다.
- 폴링은 요청이 짧아 200 동시 한도 안에서 안전하고, 터널이 끊겼다 붙어도 다음 폴링에서 복구된다. 베타 규모(수십 명)에서 부하는 작다(수치 추정이며 측정 전).
- 이름 있는 터널이나 PaaS 로 옮긴 뒤에는 SSE/WebSocket 으로 바꿀 수 있으나, 각 플랫폼에서 직접 시험해 확인해야 한다(아래 표 참고).

## 2. 계정이 있을 때: Cloudflare 이름 있는 터널(고정 주소)
출처: https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/get-started/create-remote-tunnel/ (2026-12-04 확인)
- Cloudflare 대시보드 계정이 필요하고, 터널은 대시보드 Networking > Tunnels 에서 만든다.
- 앱을 공개 주소로 게시하려면 **Cloudflare 에 웹사이트(도메인)를 먼저 추가**해야 한다고 문서가 말한다. 즉 고정 주소 = 도메인 필요. 도메인 구입 비용은 문서에 없음(**미확인**). 터널 자체의 요금도 이 페이지엔 없음(**미확인**).
- 서버에서 Cloudflare 로 포트 7844 아웃바운드가 열려 있어야 한다.
- 한계: 서버13 이 꺼지거나 네트워크가 끊기면 같이 내려간다(가동은 서버13 상태에 달림). 다만 주소는 고정된다.

## 3. 호스팅 비교 (FastAPI + SQLite 단일 서버 기준)
| 항목 | Render | Railway | Fly.io | Vercel | Supabase |
|---|---|---|---|---|---|
| 무료·최저 | 무료 0원(512MB). 유료 최저 $7/월(Less than 1 CPU, 512MB) | Free $0(월 $5 사용량, 카드 없음, 0.5GB RAM). Hobby $5/월 | 카드 없이 $1 크레딧. 카드 등록 시 월 $5 사용량. `shared-cpu-1x` 256MB 상시 $2.19/월 | Hobby 무료(한도 있음) | Free: 프로젝트 2개, DB 500MB |
| 상시 프로세스 | 가능(웹 서비스). 무료는 15분 무트래픽이면 spin down | 가능. 서비스가 5분 넘게 아웃바운드 패킷이 없으면 비활성(sleep 기능 켠 경우), 첫 요청에 깨움 | 가능(Machine). auto-stop 설정 시 유휴 때 정지 | **불가(서버리스 Functions)**. 요청마다 실행, 최대 300초(Hobby) | 해당 없음: 우리 FastAPI 를 올리는 곳이 아님(Postgres·Auth·Storage·Realtime·Edge Functions 제공). 커스텀 서버 실행은 페이지에서 **미확인** |
| 영구 디스크(SQLite) | **무료 불가**, 유료 서비스만 디스크(1GB당 $0.25/월) | 볼륨 지원: Free 0.5GB, Hobby 5GB, 초과 $0.15/GB/월. 서비스당 1개, 복제본 불가, 재배포 시 짧은 중단 | 볼륨 $0.15/GB/월, 스냅샷 $0.08/GB/월(10GB 무료), 새 볼륨은 일 스냅샷 5일 보관. 볼륨은 한 머신에 붙음 | **불가**(문서에서 서버리스 번들·임시 실행만 확인, 쓰기 가능한 영구 파일시스템 언급 없음 → SQLite 부적합으로 판단, 직접 확인은 **미확인**) | SQLite 아님, Postgres(500MB, Free) |
| WebSocket | 기존 연결 메시지는 트래픽으로 쳐서 깨어 있게 함 → 지원 | **미확인**(sleep 문서에 언급 없음) | **미확인**(이번에 읽은 요금 페이지에 없음) | **미확인**(이번에 읽은 페이지에 없음). 스트리밍 응답은 지원(Python) | Realtime 제공(무료 동시 접속 200, 월 메시지 200만) |
| 잠자기 | 무료 15분 후 spin down, 깨우는 데 약 1분, **로컬 파일 변경 소실** | 위 참고 | auto-stop 설정에 따름(정지 중엔 rootfs만 과금) | 요청 단위 | Free 프로젝트 일시정지 조건은 페이지에서 **미확인** |
| 외부 API 호출 | 가능(포트 25·465·587 차단) | **미확인** | **미확인** | 가능(Functions에서 외부 호출 — 문서 가이드 존재, 세부 미확인) | Edge Functions 로 가능 |
| HTTPS | **미확인**(이번에 읽은 페이지에 없음) | **미확인** | **미확인** | **미확인** | **미확인** |
| 카드 | 무료는 카드 없이 가능, 무카드면 월 한도 초과 시 정지 | Free 카드 없음 | **모든 조직 카드 필수** | **미확인** | **미확인** |
| FastAPI+SQLite 적합 | 유료($7+디스크)만 적합. 무료는 부적합(디스크 없음) | 적합(Hobby+볼륨). 재배포 시 짧은 중단 감수 | 적합(1머신+볼륨, 카드 필수) | **부적합** | **부적합**(백엔드 호스팅 아님, DB 로만 쓸 수 있음) |

출처(모두 2026-12-04 확인):
- Render: https://render.com/docs/free , https://render.com/pricing
- Railway: https://docs.railway.com/reference/pricing/plans , https://docs.railway.com/reference/app-sleeping , https://docs.railway.com/reference/volumes
- Fly.io: https://docs.fly.io/about/pricing
- Vercel: https://vercel.com/docs/functions/runtimes/python , https://vercel.com/docs/functions/limitations
- Supabase: https://supabase.com/docs/guides/platform/billing-on-supabase
- HTTPS 칸이 전부 미확인인 이유: 위 페이지들에 인증서 항목이 없었다. 각 플랫폼 "custom domains/TLS" 페이지를 계정 만들기 전에 확인할 것.

## 4. SQLite 유지 vs PostgreSQL
출처: https://www.sqlite.org/wal.html (2026-12-04 확인)
- WAL 은 **쓰는 쪽이 동시에 하나**(WAL 파일이 하나), 읽는 쪽은 쓰기에 막히지 않는다. 주문 상태 변경 같은 짧은 쓰기를 직렬로 처리하는 베타 규모(단일 서버, 수십 명)에는 충분하다. `busy_timeout` 을 두고 `SQLITE_BUSY` 를 재시도해야 한다.
- WAL 은 **네트워크 파일시스템에서 동작하지 않고** 모든 프로세스가 같은 호스트에 있어야 한다 → 서버 여러 대로 늘리거나 NFS 같은 공유 디스크에 두는 구성은 불가.
- 긴 읽기 트랜잭션이 체크포인트를 막아 WAL 이 커질 수 있으니 읽기를 짧게 유지.
- WAL-reset 버그(두 연결이 동시에 쓰기·체크포인트할 때 손상 가능, 드묾)는 3.51.3 이상에서 수정(3.44.6·3.50.7 백포트). 배포 환경의 sqlite 버전 확인 필요(우리 쪽 버전은 **미확인**).
- 권고: **베타는 SQLite(WAL) 유지.** PostgreSQL 전환 조건: ① 서버를 2대 이상으로 늘려야 할 때, ② 쓰기 대기(`SQLITE_BUSY`)가 로그에 반복될 때, ③ 디스크가 없는 무상태 호스팅(Vercel류)을 써야 할 때, ④ 동시 사용자·쓰기량이 단일 서버 한도를 넘을 때. 전환 대비로 SQL 은 표준에 가깝게 쓰고 DB 접근을 한 모듈에 모아 둔다.

## 5. 권고안
**1순위: 서버13 유지 + 이름 있는 Cloudflare 터널(고정 주소), 실시간은 폴링.**
- 이유: 기존 자산 재사용, 추가 서버 비용 없음(터널 요금은 미확인), SQLite 파일이 로컬 디스크에 그대로 있어 영구 디스크 문제 없음, 주소 고정.
- 한계: 서버13 가동·네트워크에 종속, 가동 보장 없음. 베타 시연·소규모 시험까지가 적절.
- CEO 준비: Cloudflare 계정, **Cloudflare 에 추가할 도메인**(없으면 구입 필요, 비용 미확인), 터널 생성 승인(헌장상 계정 생성은 CEO 승인 사항).

**대안 A: Railway(Hobby $5/월 + 볼륨)** — 상시 프로세스+볼륨+자동 HTTPS(미확인)로 서버13 의존을 없앤다. 재배포 때 짧은 중단. 카드 필요 여부: Hobby 는 구독이므로 결제수단 필요로 보임(**미확인**). WebSocket·SSE 는 직접 시험 필요.
**대안 B: Fly.io(1 머신 + 볼륨)** — 월 수 달러. 카드 필수. 볼륨 일 스냅샷이 기본 제공되어 백업 면에서 유리. WebSocket 지원은 미확인.
**대안 C: Render 유료($7 + 디스크 $0.25/GB)** — 무료는 디스크가 없어 SQLite 불가라 쓰지 않는다.
**제외:** Vercel(서버리스, 영구 디스크 없음), Supabase(백엔드 호스팅 아님; PostgreSQL 전환 시 DB 로만 후보).

## 6. CEO 가 준비할 것 (안별)
| 안 | 계정 | 권한·승인 | 비용 |
|---|---|---|---|
| 1순위 | Cloudflare 계정 + 도메인 | 터널 생성·DNS 변경 승인, 서버13 터널 프로세스 교체 | 터널 비용 미확인, 도메인 비용 미확인 |
| Railway | Railway 계정, 결제수단(Hobby) | 저장소·환경변수(비밀값) 등록 | $5/월 + 사용량 초과분, 볼륨 5GB 포함(Hobby), 초과 $0.15/GB |
| Fly.io | Fly 계정, 카드 필수 | 앱·볼륨 생성 | 256MB 머신 약 $2.19/월 + 볼륨 $0.15/GB + 스냅샷(10GB 무료) |
| Render | Render 계정, 결제수단 | 서비스·디스크 생성 | $7/월 + 디스크 $0.25/GB |
공통: 실결제는 켜지 않는다(테스트 모드). 비밀값은 환경변수로만 넣고 커밋하지 않는다.

## 7. 운영 초안 (백업·복구·상태 확인·로그)
- **백업:** SQLite 는 파일 복사 대신 `sqlite3 app.db ".backup /백업경로/app-YYYYmmdd-HHMM.db"`(WAL 일관성 보장)로 하루 1회 이상, 7일치 보관, 다른 디스크나 다른 서버(서버9/13 간 rsync)에 복사. Fly 를 쓰면 볼륨 스냅샷(기본 일 1회, 5일) 병행. 백업 파일에는 사용자 정보가 있으니 저장소에 넣지 않는다.
- **복구:** 서비스 중지 → 현재 DB 와 `-wal`·`-shm` 파일을 따로 보관 → 백업 파일을 복사 → 서비스 시작 → `PRAGMA integrity_check` 와 주문 건수 확인. 분기마다 복구 연습 1회(실제 수행 전엔 "미검증"으로 표기).
- **상태 확인:** `GET /healthz`(DB 에 `SELECT 1`, 버전·시각 반환; 백엔드 담당에게 요청 필요 — 변경 요청은 `docs/agents/change_requests.md`). 5분 간격 외부 curl 점검을 cron 으로, 실패 2회 연속이면 기록. 터널은 `tunnel.log` 의 마지막 `Registered tunnel connection` 시각 확인.
- **로그:** 앱 로그와 터널 로그를 날짜별 파일로 분리하고 7일 보관(logrotate 또는 시작 스크립트에서 회전). 로그에 이름·이메일·토큰·카드 정보를 남기지 않도록 마스킹. 이번 조사에서 `tunnel.log` 는 회전 없이 11/18부터 누적 중이었다(81줄, 작음).
- **프로세스:** 자기 pid 로만 시작·종료(이름 패턴 kill 금지). 서버13 재시작 시 앱+터널을 한 스크립트로 올리되, 이름 없는 터널은 주소가 바뀌므로 안내 문서의 주소를 갱신해야 한다.

## 8. 남은 미확인 목록
Quick tunnel 의 WebSocket·약관상 허용 용도 / 이름 있는 터널 요금·도메인 비용 / Railway·Fly·Render·Vercel·Supabase 의 HTTPS·WebSocket(일부)·외부 API / Vercel 파일시스템 쓰기 정책 원문 / Supabase 일시정지 조건과 Pro 요금 / 우리 서버의 sqlite 버전. 계정 없이 확인 가능한 것은 추가 문서 조사로, 나머지는 CEO 승인 후 실제 시험이 필요하다.
