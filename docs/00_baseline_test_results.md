# 00. 기준선 테스트 결과 (고도화 전 밥마중 v5)

- 작업: T002 (Phase 0) · 담당: developer · 실행일: 2026-12-04 13:58~14:10 KST
- 이 문서의 숫자는 전부 **직접 실행한 명령의 실제 출력**이다. 로그는 `tests/_runs/baseline/logs/`에 있다(이 폴더는 `.gitignore` 대상이라 커밋되지 않는다 — 6절 재현 방법으로 다시 만들 수 있다).

## 1. 실행 환경과 원칙

| 항목 | 값 |
|---|---|
| 서버 | 서버13 (`nlp-server-13`, Linux 6.8.0-60) |
| Python | conda base `python3` 3.13.9 (기본) / 프로젝트 `.venv` 3.12.12 (백엔드 테스트 재확인용) |
| node | v24.13.0 |
| 브라우저 | Playwright headless Chromium (이미 설치돼 있던 것, 새로 설치하지 않음) |
| GPU | 쓰지 않음 |

원칙:
1. **`legacy/`는 건드리지 않았다.** 테스트는 사본에서 돌렸다. 실행 앞뒤로 `legacy/` 파일 262개의 SHA-1 합이 같다(`bf5722f3…`, `logs/legacy_tree_sha1_before.txt`).
2. 사본 두 벌:
   - `tests/_runs/baseline/v5/` = `legacy/agent-company/{product,scripts}` (v5 원본)
   - `tests/_runs/baseline/r1116/` = 위와 같되 `product/app`만 `legacy/running_app_1116`(서버13에서 실행 중인 11/16 수정본)으로 바꾼 것
3. **포트 8601~8609만 썼다.** 기존 테스트는 서버를 "빈 포트(port=0)"에 띄우게 돼 있어, 테스트 파일은 고치지 않고 실행 도우미 `tests/_runs/baseline/portpin.py`가 port=0 요청을 8601~8609 중 빈 포트로 바꿔 주게 했다. 실제로 쓴 포트는 전부 **8601**이다(로그의 `[portpin] bind 127.0.0.1:8601`). 서버는 모두 테스트 안에서 뜨고 꺼졌고, 끝난 뒤 86xx 포트에 남은 프로세스가 없음을 `ss -ltnp`로 확인했다. 내가 따로 띄워 둔 서버는 없다.
4. 임시 파일은 `TMPDIR=tests/_runs/baseline/tmp`로 돌렸다(끝난 뒤 비어 있음).

## 2. 결과 요약 — v5 원본 (`v5/` 사본)

| # | 테스트 | 명령 (`tests/_runs/baseline/` 기준) | 통과 / 실패 | 걸린 시간 | 판정 |
|---|---|---|---|---|---|
| 1 | 로직 (node) | `node v5/product/tests/logic_test.js` | 54 / 0 | 0.10초 | PASS |
| 2 | UI (node) | `node v5/product/tests/ui_test.js` | 6 / 0 | 0.06초 | PASS |
| 3 | v4 기능 (node) | `node v5/product/tests/v4_test.js` | 34 / 0 | 0.15초 | PASS |
| 4 | Dev 진입점 | `cd v5 && python3 product/tests/run_tests.py` | **160 / 0** (수용 기준 126종. 위 1~3의 94개 + 정적 검사 66개) | 0.50초 | PASS |
| 5 | 고령자 UI 정적 점검 | `cd v5 && python3 scripts/ui_lint.py` | 검사 141항목, 문제 0 | 0.05초 | PASS |
| 6 | 백엔드 unittest | `python3 portpin.py v5/product/server/tests/run_server_tests.py` | **20 / 0** (건너뜀 0) | 15.90초 | PASS |
| 6' | 같은 테스트, 프로젝트 `.venv`(3.12.12) | `../../../.venv/bin/python portpin.py v5/product/server/tests/run_server_tests.py` | 20 / 0 | 15.34초 | PASS |
| 7 | 백엔드 통합 (Playwright) | `python3 portpin.py v5/product/tests/test_backend_integration.py` | **13 / 0** 단계 | 16.73초 | PASS |
| 8 | e2e A안 (Playwright) | `python3 portpin.py v5/scripts/e2e.py --variant a --out $PWD/e2e_v5_a` | **S1~S9 9 / 9**, 캡처 34장, 콘솔 오류 0 | 55.35초 | PASS |
| 9 | e2e B안 (Playwright) | `python3 portpin.py v5/scripts/e2e.py --variant b --out $PWD/e2e_v5_b` | **S1~S9 9 / 9**, 캡처 35장, 콘솔 오류 0 | 55.15초 | PASS |

이 숫자는 v5 보고서(`legacy/agent-company/company_records/report.md` 3·4절)에 적힌 값 — Dev 160/160, 서버 20/20, 통합 13/13, e2e A·B 9/9 — 과 **같다**. 즉 가져온 사본에서 기존 결과가 재현된다.

### 2.1 e2e가 화면에서 잰 값 (S6 고령자 UI 수치, A·B 공통)

| 항목 | 기준 | 잰 최솟값 (A 34화면 / B 35화면) |
|---|---|---|
| 글자 크기 | 22px 이상 | 22px |
| 터치 영역 | 60px 이상 | 64px |
| 버튼·카드 간격 | 24px 이상 | 24px |
| 명암 대비 | 4.5:1 이상 | 7.22:1 |
| 줄바꿈 | `keep-all` | 전 화면 `keep-all` |
| 막다른 길(S4) | 모든 화면에 "처음으로" | A 25화면, B 26화면 모두 있음 |
| 건강 맞춤(S7) | 보이는 카드가 전부 기준 충족 | 조건 4개 × 카드 A 10개 / B 8개 모두 충족 |
| 플랫폼(S8) | 주문 기록·화면 표시 | 3개 플랫폼 모두 확인 |

시나리오: S1 어르신 추천 주문 후 메인 복귀 / S2 어르신 주문이 보호자 화면에 표시 / S3 보호자 대리 주문 알림 / S4 막다른 길 / S5 상태가 도착까지 바뀜 + 배너 / S6 UI 수치 / S7 건강 맞춤 / S8 플랫폼 어댑터 / S9 로그인(접근 막기·틀린 비밀번호·키패드·유지·로그아웃).
캡처와 `result.json`·`summary.md`: `tests/_runs/baseline/e2e_v5_a/`, `e2e_v5_b/`. 캡처 2장(어르신 첫 화면, 보호자 도착 화면)을 직접 열어 화면이 정상으로 그려진 것을 확인했다.

### 2.2 백엔드 통합 테스트가 확인한 13단계 (서로 다른 브라우저 컨텍스트 2개 = 다른 기기)
서버 모드 감지 → 틀린 비밀번호 거절 → 보호자 데모 로그인·토큰 → 서버 설정으로 홈 열림 → 어르신 가족 번호 로그인·추천 카드 → 주문이 서버 DB에 저장(orderedBy·platform·platformOrderId) → 어르신 기기 주문 번호가 서버 번호로 맞춰짐 → **보호자 화면(다른 기기)에 새로고침 없이 표시** → 플랫폼 표시 → 조리중으로 바뀌고 배너 → 서버 알림함 → `file://`에서는 서버 모드 아님 → 브라우저 스크립트 오류 없음.

## 3. 결과 요약 — 11/16 실행본 (`r1116/` 사본)

| # | 테스트 | 통과 / 실패 | 걸린 시간 | 판정 |
|---|---|---|---|---|
| 1~3 | node 로직·UI·v4 | 54/0, 6/0, 34/0 | 0.07·0.05·0.08초 | PASS |
| 4 | `run_tests.py` | **154 / 6** | 0.49초 | **FAIL** |
| 5 | `ui_lint.py` | 검사 143항목, **문제 1** | — | **FAIL** |
| 6 | 백엔드 unittest | 20 / 0 | 15.97초 | PASS |
| 7 | 백엔드 통합 | 13 / 0 | 16.75초 | PASS |
| 8 | e2e A안 | 9 / 9 (34장) | 55.60초 | PASS |
| 9 | e2e B안 | 9 / 9 (35장) | 55.79초 | PASS |

### 3.1 실패 7건의 원인 — 전부 `split.html`(나란히 보기 시연 도구) 한 파일

11/16에 시연용으로 `split.html`을 직접 고치면서 v5 정적 규칙을 벗어났다. **어르신·보호자 화면의 기능에는 영향이 없다**(기능 테스트 6~9는 모두 통과).

| 수용 기준 | 검사 내용 | 실패 이유 (`logs/r1116_run_tests.log`) |
|---|---|---|
| AC-4 | 앱 파일에 `fetch` 없음 | `split.html`이 `/api/reset`을 `fetch`로 부름(음성 서버 초기화용) |
| AC-53 | 외부 네트워크 호출 없음 | 같은 `fetch(` |
| AC-42 | 색은 `tokens.css` 변수만 | `#B6461A`, `#2F6B3F` 등 색을 직접 적음 |
| AC-V3-11 | 인라인 스타일 없음 | `<style>` 안 직접 값·인라인 스타일 |
| AC-V4-L03 | 모든 화면이 `<head>`에서 `runGuard`를 동기 실행 | `runGuard("split")` 호출을 뺌(자동 데모 로그인을 없애려고) |
| AC-38 | `ui_lint.py` PASS | 아래 한 건 때문 |
| ui_lint | 버튼 높이 60px 이상 | `.tools a, .tools button` `min-height: 48px` |

처리 제안: v6에서 `split.html`을 유지한다면 이 7건을 고친다(색은 토큰으로, 버튼 60px, 초기화는 새 백엔드 API로). 시연 도구라 고령자 화면 기준을 그대로 적용할지는 Manager·디자인 담당이 정한다.

## 4. 추가로 돌린 것

### 4.1 QA 자체 동작 테스트 (원본 `agent-company/company/artifacts/qa/tests/`를 사본에 복사해 실행)

| 테스트 | 명령 (`v5/` 또는 `r1116/`에서) | v5 사본 | r1116 사본 |
|---|---|---|---|
| v3 동작 | `node -r ./company/artifacts/qa/tests/preload_adapters.js company/artifacts/qa/tests/qa_behavior_v3_test.js` | 52 / 0 | 52 / 0 |
| T50 수정 확인 | `node company/artifacts/qa/tests/qa_behavior_t50_test.js` | 18 / 0 | 18 / 0 |
| v4 동작 | `node company/artifacts/qa/tests/test_v4_behavior.js` | 211 / 0 | 211 / 0 |
| v5 서버 연결 | `node company/artifacts/qa/tests/qa_behavior_v5_test.js` | 28 / 0 | 28 / 0 |
| (v2용, 폐기) | `node company/artifacts/qa/tests/qa_behavior_test.js` | 실행 오류 | 실행 오류 |

합계 309 / 0 — v5 QA 보고서(`qa_5.md`)의 "자체 동작 테스트 309"와 같다. 각 0.05~0.06초.
v2용 테스트는 `TypeError: api.categoriesFor is not a function`으로 멈춘다. v3에서 카테고리 단계를 없애면서 그 함수가 사라졌기 때문이고, `qa_5.md`에 이미 "폐기 대상, 판정 제외"로 적혀 있다(제품 결함 아님).

### 4.2 기존 추천 규칙의 기준선 숫자
`python3 reco_baseline.py` (v5 사본의 `rules.py`와 `data/*.json`을 읽기만 함, 결과 `logs/reco_baseline.json`)

| 항목 | 값 |
|---|---|
| 메뉴 수 / 판매 중 | 12 / 10 |
| 영양 수치 칸(메뉴 12 × 5종) 중 null | 17 / 60 |
| 영양 신뢰도 | low 9, medium 2, none 1 |
| 조건 없이 통과 | 10 |
| 혈압만 / 혈당만 / 콩팥만 / 씹기만 | 3 / 5 / 3 / 5 |
| 조건 2개 조합(6가지) | 1~3 |
| 조건 4개 전부 | 1 (m01) |
| 예시 설정의 추천 3개 | m01 들깨미역국 정식, m06 가자미조림 정식, m02 고등어구이 정식 |
| 예시 설정의 다른 메뉴 | m04 전복죽, m08 닭가슴살 채소찜 |
| m01을 1시간 전 주문한 뒤 추천 | m06, m02, m04 (같은 메뉴 −5점으로 밀림) |

v6 개인화 추천과 비교할 때(원문 10.3, 13.4) 이 값이 "기존 방식"의 출발점이다. 기존 방식에는 추천 품질을 재는 평가 데이터가 없다(규칙이 맞게 동작하는지만 검사).

### 4.3 실행 중인 시연 서버(127.0.0.1:8443) 읽기 전용 확인
GET 요청만 보냈고 접속 코드는 넣지 않았다(코드 없는 웹소켓은 서버가 거절하므로 서버 상태가 바뀌지 않는다). 확인 뒤 `state/family.json` 수정 시각이 11/19 그대로임을 확인했다.

| 주소 | 응답 |
|---|---|
| `/` | 307 → `/login.html` |
| `/login.html`, `/parent.html` | 200 (HTML) |
| `/mock_api.js`, `/manifest.webmanifest` | 200 |
| `/voice/` | 200 |
| `/api/check` | 200 (JSON) |
| `/api/health` | **404** → v5 SQLite 백엔드는 배포돼 있지 않다 |

headless 브라우저로 연 화면(`python3 capture_deployed.py`, 캡처 `deployed_8443/`): 디자인 변형 `b`, 테마색 `#C2410C`, 어르신·보호자 화면에 음성 위젯 있음, `server_sync.js` 서버 모드 꺼짐, 스크립트 오류 0. 어르신 화면은 음식 사진 카드 + "눌러서 시작하기" 음성 안내 창으로 열린다 — v5 원본 화면(SVG 그림, 감색 `#8E3210`)과 겉모습이 다르다.

## 5. 돌리지 않은 것

| 항목 | 상태 | 이유 |
|---|---|---|
| 음성 비서 테스트(`legacy/voice/tests/assistant/`) | 미실행 | T003(voice-lead) 담당 |
| 가상 사용자(페르소나) 테스트, SUS | 미실행 | LLM 시뮬레이션이라 다시 돌리면 값이 달라지고, Phase 9 평가 설계 담당이 같은 조건으로 다시 잡아야 한다. 기존 기록값(A 78.3 / B 82.1, 6명, 가상)은 `report.md` 4절에 있다 — **실제 사람 결과가 아니다** |
| 과제 완료 시간·클릭 횟수 | 미실행 | 기존 e2e는 통과 여부와 화면 수치만 잰다. e2e 시나리오상 어르신 추천 주문은 로그인 뒤 탭 2번(카드 → 주문하기)이지만, 시간·오입력 횟수 같은 비교 지표는 Experiment Designer가 정한 과제로 따로 재야 한다 |
| 랜딩 페이지(`product/landing/`) | 미실행 | 기존에도 자동 테스트 대상이 아님 |
| 외부 주소(임시 터널)로의 접속 확인 | 미실행 | 외부 요청을 보내지 않음. 로컬 8443만 확인 |
| 동시 주문·부하·보안 침투 | 미실행 | 기존에 그런 테스트가 없다(기준선 없음) |
| 실제 휴대폰 확인 | 미실행 | 사람이 해야 함 |

## 6. 다시 돌리는 방법

```bash
cd /mnt/raid6/jiminj0420/coursework/bapmajung-platform
B=tests/_runs/baseline; mkdir -p $B/logs $B/tmp $B/v5 $B/r1116
cp -a legacy/agent-company/product legacy/agent-company/scripts $B/v5/
cp -a legacy/agent-company/product legacy/agent-company/scripts $B/r1116/
rm -rf $B/r1116/product/app && cp -a legacy/running_app_1116 $B/r1116/product/app
# portpin.py, reco_baseline.py, capture_deployed.py 는 $B 에 있다(없으면 이 문서 1절 설명대로 다시 만든다)
cd $B && export TMPDIR=$PWD/tmp
node v5/product/tests/logic_test.js; node v5/product/tests/ui_test.js; node v5/product/tests/v4_test.js
(cd v5 && python3 product/tests/run_tests.py && python3 scripts/ui_lint.py)
python3 portpin.py v5/product/server/tests/run_server_tests.py
python3 portpin.py v5/product/tests/test_backend_integration.py
python3 portpin.py v5/scripts/e2e.py --variant a --out $PWD/e2e_v5_a
python3 portpin.py v5/scripts/e2e.py --variant b --out $PWD/e2e_v5_b
# r1116 은 v5 를 r1116 으로 바꿔 같은 명령
```
전체를 한 번 도는 데 약 5분이다(e2e 4회가 대부분).

주의: `tests/_runs/`는 `.gitignore` 대상이라 도우미 3개(`portpin.py`, `reco_baseline.py`, `capture_deployed.py`)도 커밋되지 않는다. 포트 규칙을 지키는 데 꼭 필요한 `portpin.py`는 아래에 전문을 남긴다. 오래 보존하려면 Manager가 `tests/` 아래 커밋되는 위치로 옮겨야 한다(내 쓰기 범위 밖).

```python
#!/usr/bin/env python3
"""port=0 으로 여는 127.0.0.1 TCP 서버를 8601~8609 중 빈 포트로 바꿔 준다. 사용: python3 portpin.py <스크립트> [인자...]"""
import os, runpy, socket, socketserver, sys

PORTS = range(8601, 8610)
_orig_bind = socketserver.TCPServer.server_bind

def _bind(self):
    host, port = self.server_address[:2]
    if port == 0 and host in ("127.0.0.1", "localhost"):
        last = None
        for p in PORTS:
            try:
                self.server_address = (host, p)
                _orig_bind(self)
                sys.stderr.write("[portpin] bind %s:%d\n" % (host, p))
                return
            except OSError as e:            # 이미 쓰는 중이면 다음 포트
                last = e
                self.socket.close()
                self.socket = socket.socket(self.address_family, self.socket_type)
        raise OSError("8601~8609 포트가 모두 사용 중: %s" % last)
    return _orig_bind(self)

socketserver.TCPServer.server_bind = _bind

if __name__ == "__main__":
    script = os.path.abspath(sys.argv[1])
    sys.argv = [script] + sys.argv[2:]
    sys.path.insert(0, os.path.dirname(script))
    runpy.run_path(script, run_name="__main__")
```
- `reco_baseline.py`: v5 사본의 `rules.py`로 4.2절 표의 값을 계산해 JSON으로 출력한다.
- `capture_deployed.py`: 8443 화면 4장(로그인·어르신·보호자·나란히 보기)을 GET만으로 캡처한다.

## 7. v6에서 이 기준선을 쓰는 법 (제안)

- 원문 18절 "기존 밥마중 기능의 정상 동작 유지"의 판정 기준으로 쓴다. v6에서 유지하는 기능(어르신 추천 주문, 다른 메뉴, 취소, 대리 주문, 상태 표시, 건강 필터, 로그인 유지 등)은 e2e S1~S9에 해당하는 시나리오를 새 화면에 맞춰 옮기고 **같은 9개가 통과**해야 한다.
- S6 수치(22px·64px·24px·7.22:1)는 고령자 모드의 최소 기준선이다. v6 고령자 화면이 이보다 나빠지면 퇴보다.
- 규칙 테스트(로직 54, v4 34, QA 309) 중 추천·건강 필터·조사 처리 부분은 규칙을 서버로 옮길 때 pytest로 옮겨 같은 입력에 같은 결과가 나오는지 본다. 단 7.4절(분석 문서)의 문제(저염 태그 불일치, 알레르기 정보 없음 처리)를 고치면 일부 기대값이 **의도적으로** 바뀐다 — 바꾼 항목과 이유를 기록한다.
- 배포본(8443)은 v6 검증이 끝날 때까지 그대로 두고 "개선 전" 비교 대상으로 쓴다.
