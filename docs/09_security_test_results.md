# 09. 보안 점검 결과 (T028)

- 작성: privacy-security-engineer · 2026-12-05 · 대상: 서버13 `coursework/bapmajung-platform` 작업 폴더(커밋 전 상태, 다른 담당 11명이 동시에 개발 중)
- 방법: **공격자 관점 자동 테스트**(`tests/api/test_security.py`)와 개발 서버(포트 8647) 직접 호출. 가짜 결과 없음 — 아래 숫자는 실제 명령 출력이다.
- 기준: `docs/07_privacy_requirements.md` PR-01~37, 계약 `docs/03_api_contract.md` 1.2·5·6·17절, 결정 D27(공유 범위 설정 없음).
- 이 점검은 **고치지 않고 재현만** 한다. 다른 담당 파일의 문제는 아래 "발견한 문제"에 재현 방법과 함께 적었다.

## 1. 돌린 명령과 결과

| 명령 | 결과 |
|---|---|
| `.venv/bin/python -m pytest tests/api/test_security.py tests/api/test_privacy.py -q -p no:cacheprovider -rxs` | **43 passed, 2 xfailed**(xfail = 아래 S-05·S-06 재현, 다른 담당이 고치면 통과로 바뀐다) |
| `.venv/bin/python -m pytest tests/api -q -p no:cacheprovider` (전체) | **340 passed, 1 skipped, 2 xfailed, 1 failed** — 실패 1건은 `test_system.py::test_unimplemented_domains_are_404_not_fake`(backend-engineer 의 옛 테스트: 이제 주문·장바구니 등이 구현돼 404 가 아님. 이 작업과 무관) |
| `scripts/run_dev.sh 8647` 후 curl 13회 | `/api/legal/documents` 3건, 법률 문서 3쪽 200, 동의·철회·요청·내보내기 정상, 다른 Origin 쓰기 403 `csrf_origin`, 데모 보호자 계정 삭제 409 `family_members_remain`. `var/log_8647/app.log`·서버 출력에서 데모 비밀번호 문자열 0회. 끝난 뒤 pid 로 종료 |

## 2. 점검 항목별 결과

| # | 항목(요구사항) | 공격·확인 방법 | 결과 | 테스트 |
|---|---|---|---|---|
| 1 | 다른 가족 구성원 조회·수정·삭제·초대·기기·화면 설정(PR-15) | 보호자 B 가 보호자 A 의 `member_id` 로 8개 API 호출 | 전부 **404**, 없는 id(999999)와 응답 본문까지 같음 → 존재 여부 안 새어 나감 | `test_other_family_cannot_see_or_touch_members` |
| 2 | 다른 가족 주문·건강·메모리·지출(PR-15) | `core.access.require_view` 를 4개 scope × (다른 보호자, 다른 어르신, 음식점) | 전부 404 | `test_require_view_other_family_404_for_every_scope`(4건) |
| 3 | 다른 가족 주문·개인화 API | `GET /api/orders/{남의 ord_}`, `?for_user_id=` 로 주문·profile·memory·spending·limits·추천 | 등록된 경로 전부 **404 not_found** | `test_other_family_order_and_health_endpoints_404` |
| 4 | 연결 전 403·해제 즉시 차단(PR-12·14) | 어르신 동의 전 보호자 조회 → 동의 → 해제 | 동의 전 403 `link_not_active`, 해제 직후 차단(404) | `test_pending_link_is_403_and_unlinked_is_blocked_immediately` |
| 5 | 아동 세션의 설정·가족·동의·삭제(PR-16) | 아동 기기 세션으로 7개 쓰기 API | 전부 403(`child_cannot_change`/`forbidden_role`) | `test_child_session_is_refused_for_settings_and_family` |
| 6 | 아동 세션의 결제·승인·한도(T-1, T-2) | 아동 세션으로 결제 만들기·승인·거절·승인 목록·한도 변경·결제 재개·무인 결제 동의 | 등록된 경로 전부 **403** | `test_child_session_cannot_pay_approve_or_change_limits` |
| 7 | 권한 높이기 | 가입 `role=admin/merchant/child`, 로그인에 `role` 칸 | 400(`invalid_signup` / 모르는 칸 `invalid_request`) | `test_signup_cannot_pick_privileged_roles` |
| 8 | 데모 운영자 | `BM_DEMO_ADMIN` 기본값에서 데모 계정 목록 | 운영자 없음 | `test_demo_admin_is_closed_by_default` |
| 9 | 초대 번호 무작위 대입(PR-32) | 한 주소에서 틀린 번호 6회 | 5회 401 → 6회째 **429** + `Retry-After`. 막힌 동안 맞는 번호도 429 | `test_invite_bruteforce_per_ip_is_429` |
| 10 | 주소를 바꿔 가며 대입 | `X-Forwarded-For` 를 매번 바꿔 70회 | 61번째(60회 실패 뒤) **429**(서비스 전체 한도). 프록시를 믿지 않는 설정에서는 헤더를 바꿔도 6번째 429 | `test_invite_global_limit_holds_even_when_ip_rotates`, `test_forwarded_for_ignored_when_not_trusted` |
| 11 | 초대 번호 성질 | 5회 발급 | 서로 다른 8자리 숫자(`secrets.choice`), DB 에는 HMAC 만, 1회용(두 번째 사용 401) | `test_invite_code_is_random_8_digits_and_single_use` |
| 12 | 로그인 대입·계정 존재 노출(PR-31) | 틀린 비밀번호 5회 후 맞는 비밀번호 / 있는 아이디 vs 없는 아이디 | 6번째는 맞아도 **429**. 있는·없는 아이디의 응답(코드·본문) 동일 | `test_login_bruteforce_and_no_account_enumeration` |
| 13 | 세션 만료·로그아웃·비밀번호 변경(PR-33) | 비밀번호 변경, 로그아웃한 토큰 재사용, 14일+1분 | 다른 기기 401 `session_expired`, 재사용 401, 14일 뒤 401 | `test_session_expiry_logout_and_password_change` |
| 14 | 기기 세션(D19) | 29일 뒤 사용 → 30일+1분 미사용 / 보호자가 기기 끊기 | 쓰면 연장, 30일 미사용 401, 보호자가 끊으면 즉시 401 | `test_device_session_idle_expiry_and_guardian_revoke` |
| 15 | 쿠키 속성·토큰 저장(PR-33) | `Set-Cookie` 검사, DB 의 토큰 | HttpOnly·SameSite=Lax·Path=/, `BM_COOKIE_SECURE=1` 이면 Secure. DB 에는 SHA-256 만 | `test_session_cookie_flags_and_token_storage` |
| 16 | 남의 세션 끊기 | 사용자 A 가 B 의 세션 id 로 DELETE | 404, B 는 그대로 로그인 | `test_cannot_revoke_someone_elses_session` |
| 17 | 비밀번호 해시(PR-30) | 같은 비밀번호 두 계정, DB 전체 덤프 | `scrypt$` 접두어, 두 해시 다름(salt), 덤프에 원문 0회 | `test_passwords_are_salted_scrypt_and_never_plain` |
| 18 | 로그·DB 에 비밀번호·카드·번호·건강 정보(PR-34·36) | 가입·로그인 실패·초대 사용·계정 삭제를 하며 로그 전부 잡기 + 일부러 `password=…, card …, code=…, 010-…` 로그 한 줄 + 카드번호를 요청에 몰래 실음 + 알레르기 저장 | 잡힌 로그에 비밀번호·카드·번호·전화 0회. DB 덤프에 비밀번호·카드·초대 번호·건강 단어 0회. 카드 칸 실은 요청 400. 결제 관련 표에 카드번호·CVC 칸 없음 | `test_logs_and_db_do_not_keep_password_card_code_or_health` |
| 19 | 감사·오류 기록 가리기(PR-34) | `audit()` 에 비밀번호·알레르기·주소·카드, 예외 메시지에 비밀번호·카드 | 모두 가려짐(한계는 S-04) | `test_audit_and_error_records_are_masked` |
| 20 | CSRF(1.2절) | 다른 Origin(`evil.example`, `null`, 비슷한 호스트)으로 동의·계정 삭제·전체 로그아웃·화면 설정 | 전부 403 `csrf_origin`, 아무것도 안 바뀜. 같은 Origin 은 통과 | `test_cross_site_writes_are_refused` |
| 21 | CSRF — 폼으로 보내는 단순 요청 | `Content-Type: text/plain`·`form` 본문 | Origin 있으면 403, 없어도 서버가 JSON 아닌 본문을 **400** 으로 거절(두 겹) | `test_csrf_simple_request_without_json_content_type` |
| 22 | 보안 헤더 | `/api/meta` | `nosniff`, `X-Frame-Options: SAMEORIGIN`, `Cache-Control: no-store` | `test_security_headers_on_api` |

PR-13(항목별 공유 범위)·FR-115 는 **CEO 결정 D27 로 제외**했다(만들지 않음). 대신 연결 동의·해제·`monitoring_notice`·접근 기록 열람으로 보완한다.

## 3. 발견한 문제 (담당 파일은 고치지 않았다)

| ID | 심각도 | 담당 | 내용 | 재현 | 제안 |
|---|---|---|---|---|---|
| S-05 | **중간** | payment-engineer (`services/payments.py`, 열린 결정 5) | 결제창에서 돌아오는 `GET /api/payments/return/fail`·`/success` 가 **로그인 없이** PG 주문번호만으로 결제 상태를 바꾼다. PG 주문번호가 `주문번호 + "-1"` 이라, 주문번호(`ord_…`)를 아는 사람(가게 화면·구성원 기기·주소창 기록)이 남의 대기 중 결제를 취소시킬 수 있다. GET 이라 다른 사이트의 `<img src>` 로도 부를 수 있다 | 일반 사용자가 결제 생성 → 로그인 안 한 클라이언트가 `GET /api/payments/return/fail?orderId=<ord_…>-1&code=USER_CANCEL` → 302, 결제 `pending → canceled`(서버13 실측). 자동 재현: `test_s05_…`(xfail) | PG 주문번호를 추측할 수 없는 무작위 값으로(`secrets.token_urlsafe`), 결과 주소의 상태 변경은 PG 조회로 확인한 뒤에만. `success` 의 금액 불일치로 남의 결제를 `failed` 로 만드는 것도 같은 원인 |
| S-02 | 중간(가용성) | backend-engineer (`core/deps.client_ip`, `services/family.redeem_invite`) | ① 초대 번호 서비스 전체 한도(60회/10분)를 공격자가 채우면 10분 동안 **모든 가족의 정상 기기 연결이 429**. ② `BM_TRUST_PROXY_HEADERS=1` 에서 `CF-Connecting-IP` 가 없으면 `X-Forwarded-For` 의 **첫 값**(클라이언트가 마음대로 적는 값)을 믿어 주소별 한도를 피할 수 있다(전체 한도는 유지) | `test_invite_global_limit_holds_even_when_ip_rotates`: 주소 60개로 60회 실패 → 61번째 429 | 전체 한도는 "막기" 대신 지연·운영자 알림으로, 또는 구성원별 한도(열린 번호마다 5회 틀리면 그 번호 무효화)로 바꾸기. 프록시 헤더는 `CF-Connecting-IP` 만 믿기 |
| S-06 | 낮음(계약 불일치) | personalization-engineer (`services/personalization.py`) | 건강 정보 동의 철회 뒤 `GET /api/profile` 이 **200 빈 목록**(계약 17절·FR-139 는 403 `consent_withdrawn`). 데이터는 철회 때 실제로 파기돼 새는 것은 없다. 다시 저장하려 하면 `consent_withdrawn` 대신 `health_consent_required` | `test_s06_…`(xfail) | 자체 `has_health_consent` 대신 `app.services.privacy.consent_status / require_consent` 를 부르기 |
| S-07 | 낮음 | backend-engineer (`seed.py`) | 데모 계정에는 약관·개인정보 동의 기록이 없다(`GET /api/consents` 가 빈 목록). 가입한 계정은 있다 | 8647 서버에서 `demo` 로 로그인 후 `GET /api/consents` → `consents: []` | 데모 시드에서 `terms`·`privacy` 동의 줄을 넣기(버전은 `Settings.*_version`) |
| S-04 | 낮음 | backend-engineer (`core/audit.mask_text`) | 로그 가리기는 비밀번호·토큰·카드·전화·8자리 번호 **모양**만 가린다. 자유 글자 속 건강 정보("알레르기: 땅콩")는 그대로 둔다. 지금 코드에서 그런 글자를 로그로 남기는 경로는 찾지 못했다(테스트 18 통과) | `audit.mask_text("알레르기: …")` 가 그대로 돌려줌 | 건강·주소 값은 로그에 넣지 말고 id 만(규칙 유지). 예외 메시지에 사용자 입력을 넣지 않기 |
| S-01 | 낮음(설계 확인) | backend-engineer (`main.py`) | CSRF 검사는 `Origin` 이 **없는** 쓰기 요청을 통과시킨다. 브라우저는 다른 사이트 쓰기에 Origin 을 붙이고, 쿠키는 SameSite=Lax, 본문은 JSON 만 받으므로(항목 21) 지금은 뚫리는 길을 찾지 못했다. 단 **GET 으로 상태를 바꾸는 경로**(`/api/payments/return/*`)는 이 방어 밖이다 → S-05 | 항목 20·21 | 상태를 바꾸는 GET 을 만들지 않기(결제 돌아오는 주소만 예외로 두고 S-05 처럼 확인) |
| S-08 | 정보 | 계약 문구 | PR-14 검증 문구는 "해제 직후 403" 인데 구현은 404(해제된 연결은 "모르는 사람"과 같게). 정보가 덜 새는 쪽이라 문제 아님 | 항목 4 | 요구사항 문구를 "403 또는 404"로 |
| S-09 | 정보 | devops-engineer | 동의 철회·계정 삭제는 `PRAGMA secure_delete=ON` 으로 지운 자리를 덮어쓰지만, **WAL 파일과 백업 파일**에는 체크포인트·보관 기간 동안 옛 내용이 남는다 | — | 백업 보관 기간을 처리방침과 맞추고, 파기 뒤 `PRAGMA wal_checkpoint(TRUNCATE)` 를 정리 작업에 넣기 |

(S-03 "폼으로 보내는 CSRF" 는 점검해 보니 막혀 있어 문제에서 뺐다 — 항목 21.)

열린 결정 6(가게가 보는 고객 표시 `customer_label`, merchant-system-engineer 구현 확인): 지금은 "어르신 고객 / 아이 고객 / 일반 고객 (+보호자 대리 주문)" 과 배달 주소·요청 사항만 보이고 이름·연락처는 없다. **권고**: "아이 고객" 표시는 그 주소에 아이가 있다는 사실을 가게에 알리므로 "보호자 확인 주문" 같은 말로 바꾸는 것을 제안한다(결정은 CEO·담당).

## 4. 이번에 만든 개인정보 기능(계약 17절) 요약

| API | 상태 | 확인 |
|---|---|---|
| `GET/POST /api/consents`, `POST /api/consents/{kind}/withdraw` | 테스트 환경 구현 완료 | 동의 시각·버전 저장, 같은 동의 두 번 = 1줄, 철회하면 건강 항목·이력 행 삭제(`secure_delete`), 필수 동의 철회 409, 보호자는 **아동 것만** 대리 |
| `GET /api/privacy/access-log` | 테스트 환경 구현 완료 | 누가(이름·역할)·무엇(scope)·언제, `before` 넘기기, 보호자가 아동 기록을 본 일도 남음 |
| `GET /api/privacy/export` | 테스트 환경 구현 완료 | 본인 주문·주소·개인화·동의·접근 기록·요청만(다른 어르신 것 0건 확인) |
| `POST/GET /api/privacy/requests` | 테스트 환경 구현 완료 | 기한 = 접수 + 10일(`Settings.privacy_request_due_days`), 운영자에게 이벤트. 운영자 처리 API 는 backend-engineer 의 `services/admin.py` 가 이미 같은 표를 다룬다 |
| `DELETE /api/me` | 테스트 환경 구현 완료 | 확인·비밀번호·진행 중 주문 검사, 개인정보 파기, 주문은 `retained_order_records` 로 분리(이름·주소 없음), 주문 줄의 주소·요청 글 삭제, 세션 전부 종료. 보호자가 뺀 구성원은 정리 작업(`privacy.purge_removed_members`, 5분)이 파기 |
| `GET /api/legal/documents`, `/shared/legal/{privacy,terms,refund}.html` | 초안(법률 검토 필요) | 처리방침에 법 제30조 제1항·시행령 제31조 항목 제목이 모두 있음(테스트). 보호책임자·보존 기간·수탁자는 **미정/확인 필요**로 표시 |

계약과 다르게 한 점(변경 요청에 적음): 계정 삭제 때 `users` 줄은 다른 기록(주문·감사)이 가리키므로 **이름·아이디·비밀번호를 지운 '탈퇴한 사용자' 껍데기**로 남긴다. 오류 코드 `wrong_password`(400)·`family_members_remain`(409)·`forbidden_role`(403)을 더했다.
