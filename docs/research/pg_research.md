# PG 테스트 환경 조사 (T009, payment-engineer)

- 조사일: **2026-12-04** (아래 모든 URL 의 확인 날짜는 이 날이다)
- 범위: 공식 문서만 읽었다. 토스페이먼츠 문서는 공식 목차 `https://docs.tosspayments.com/llms.txt` 에 올라 있는 각 페이지의 `.md` 판(같은 주소 뒤에 `.md`)을 내려받아 원문을 직접 읽었다.
- 계정을 만들지 않았다. 실제 결제는 일어나지 않았다. 카드번호·이름·전화번호 같은 개인정보는 어디에도 넣지 않았다.
- 문서에 없거나 직접 확인하지 못한 것은 `미확인`으로 적었다.

## 0. 한눈에 보는 결론

1. 토스페이먼츠 테스트 환경은 **실제 돈이 나가지 않는다**(공식 문서). 다만 **테스트용 카드번호가 없어서**, 카드 결제를 끝까지 통과시키려면 사람이 자기 카드로 카드사 인증을 해야 한다(출금은 안 됨).
2. **가입 없이 쓰는 "문서용 테스트 키"는 사실상 없어지는 중이다.** 오늘 문서 화면에는 키 자리에 `{WIDGET_CLIENT_KEY}` 같은 빈칸만 보이고, "문서에는 시크릿 키를 보여주지 않아요"라고 적혀 있다. 공식 샘플 저장소도 2026-11-17 에 키를 지웠다. 예전에 공개돼 있던 키 2벌 중 **1벌은 아직 응답하고 1벌은 이미 막혔다**(5절에서 직접 확인).
3. 이 서버에서 계정 없이 실제로 확인한 것: 결제 UI 렌더링, 결제창 열기(카드사 인증 화면까지), 승인·조회·취소 API 의 **오류 응답**, 오류 재현 헤더, 멱등키 재전송. **확인하지 못한 것: 승인 성공(200), 취소·부분 취소 성공, 웹훅 수신.** 이유는 5절.
4. **보호자 카드 무인 결제(자동결제·빌링)는 일반 결제 연동만으로는 안 된다.** 공식 문서가 "리스크 검토 및 추가 계약 후 사용", "정기 구독형 서비스가 아니라면 정책적으로 제한"이라고 적고 있다. 3절 참고.
5. 비교한 3곳 모두 가입이 필요하다. KG이니시스 공개 데모는 **실제 승인 후 자정 전 자동 취소**라서 "돈이 나가지 않는 테스트"가 아니다. 나이스페이 샌드박스는 승인이 발생하지 않는다고 적혀 있다(가입 필요).
6. 그래서 결제 모듈은 **내부 모의 PG(`mock`)를 기본**으로 하고, `toss_test` 는 CEO 가 테스트 키를 발급해 환경 변수에 넣었을 때만 켜지게 설계한다(`docs/04_payment_design.md`).

## 1. 출처 목록 (모두 2026-12-04 확인)

| 표시 | 문서 | URL |
|---|---|---|
| T-키 | API 키 | https://docs.tosspayments.com/reference/using-api/api-keys |
| T-환경 | 환경 설정하기(테스트 환경) | https://docs.tosspayments.com/guides/v2/get-started/environment |
| T-무가입 | 회원가입, 사업자번호 없이 결제 테스트하기 | https://docs.tosspayments.com/blog/how-to-test-toss-payments |
| T-흐름 | 결제 흐름 이해하기 | https://docs.tosspayments.com/guides/v2/get-started/payment-flow |
| T-주문서형 | 주문서형 결제 연동하기 | https://docs.tosspayments.com/guides/v2/payment-widget/integration |
| T-결제창형 | 결제창형 결제 연동하기 | https://docs.tosspayments.com/guides/v2/payment-widget/integration-window |
| T-헤더 | 인증 및 기타 헤더 설정(멱등키·테스트 헤더) | https://docs.tosspayments.com/reference/using-api/authorization |
| T-취소 | 결제 취소하기 | https://docs.tosspayments.com/guides/v2/cancel-payment |
| T-웹훅 | 웹훅 연결하기 | https://docs.tosspayments.com/guides/v2/webhook |
| T-이벤트 | 웹훅 이벤트 | https://docs.tosspayments.com/reference/using-api/webhook-events |
| T-코어 | 코어 API | https://docs.tosspayments.com/reference |
| T-에러 | API 에러 코드 | https://docs.tosspayments.com/reference/error-codes |
| T-FAQ | 자주 묻는 질문 | https://docs.tosspayments.com/resources/faq |
| T-빌링 | 자동결제(빌링) 이해하기 | https://docs.tosspayments.com/guides/v2/billing |
| T-빌링창 | 자동결제 결제창 연동하기 | https://docs.tosspayments.com/guides/v2/billing/integration |
| T-빌링API | 자동결제 API 로 연동하기 | https://docs.tosspayments.com/guides/v2/billing/integration-api |
| T-빌링용어 | 용어: 자동결제(빌링) | https://docs.tosspayments.com/resources/glossary/billing |
| T-비인증 | 용어: 비인증 결제 | https://docs.tosspayments.com/resources/glossary/non-auth-payment |
| T-브랜드페이 | 브랜드페이 이해하기 | https://docs.tosspayments.com/guides/v2/brandpay |
| T-브랜드빌링 | 브랜드페이 자동결제 | https://docs.tosspayments.com/reference/brandpay/billing |
| T-제품 | 토스페이먼츠 결제제품(계약 과정) | https://docs.tosspayments.com/guides/v2/get-started/payment-products |
| T-접근정책 | API 키 접근 정책 | https://docs.tosspayments.com/reference/using-api/api-key-access-policy |
| T-보안점검 | 보안 체크리스트 | https://docs.tosspayments.com/reference/using-api/security-checklist |
| T-방화벽 | 방화벽 및 보안 프로토콜 | https://docs.tosspayments.com/reference/using-api/security |
| T-릴리즈 | 릴리즈 노트 | https://docs.tosspayments.com/resources/release-note |
| T-LLM | LLM Quick Reference | https://docs.tosspayments.com/guides/v2/get-started/llms-quick-reference |
| T-샘플 | 공식 샘플 저장소 | https://github.com/tosspayments/tosspayments-sample |
| P-준비 | 포트원: 결제 연동 준비하기 | https://developers.portone.io/opi/ko/integration/ready/readme?v=v2 |
| P-토스 | 포트원: 토스페이먼츠 채널 | https://developers.portone.io/opi/ko/integration/pg/v2/tosspayments?v=v2 |
| I-데모 | KG이니시스 웹 매뉴얼: 결제데모 | https://manual.inicis.com/pay/demo/proDemo.php |
| I-표준 | KG이니시스 웹 매뉴얼: PC 일반결제 | https://manual.inicis.com/pay/stdpay_pc.html |
| N-시작 | 나이스페이 개발자 가이드: 빠른 시작 | https://nicepayments.github.io/nicepay-manual/quickstart.html |

## 2. 토스페이먼츠

### 2-1. 테스트 키 정책

| 사실 | 출처 |
|---|---|
| 테스트 키는 `test` 로, 라이브 키는 `live` 로 시작한다. 테스트 환경에서는 실제 결제 정보를 써도 승인이 가상으로 이뤄지고 결제수단에서 금액이 차감되지 않는다. | T-키, T-환경 |
| 키는 두 종류다. **주문서형·결제창형 연동 키**(`test_gck`/`test_gsk`)와 **API 개별 연동 키**(`test_ck`/`test_sk`). 클라이언트 키는 브라우저 SDK 용, 시크릿 키는 서버 API 용이며 한 벌로만 써야 한다(섞으면 `INVALID_API_KEY`). | T-키 |
| `test_gsk`/`live_gsk` 시크릿 키의 API 버전은 `2024-06-01` 로 고정이다. 이 키로는 `orderId` 로 결제 조회를 할 수 없다(`test_sk` 필요). | T-키, T-코어 |
| **보안 키**는 API 개별 연동 키에만 발급되고, 웹훅 서명 검증에 쓴다. | T-키 |
| 이메일만으로 개발자센터에 가입하면 "개발 연동 체험 상점" 테스트 키가 나오고, API 로그·테스트 결제내역·웹훅 등록·가상계좌 모의 입금을 쓸 수 있다. 전자결제 신청 전에는 "일부 테스트 키만" 보인다. | T-무가입, T-키 |
| 문서 글에는 아직 "신청 전에는 문서에 있는 테스트 키로 결제를 연동해보세요", "로그인을 하지 않고 문서에 있는 테스트 키를 결제 연동에 사용할 수 있지만, 결제 내역을 확인할 수 없어요"라는 문장이 남아 있다. | T-키, T-FAQ |
| 그러나 **오늘 문서 화면(로그인 안 한 상태)에는 키 값이 보이지 않는다.** 코드 예시가 `clientKey = "{WIDGET_CLIENT_KEY}"`, `secretKey = "{WIDGET_SECRET_KEY}"` 로 나오고 "문서에는 시크릿 키를 보여주지 않아요"라고 적혀 있다. (headless Chromium 으로 T-결제창형, 결제창(구버전) 가이드 2쪽을 열어 확인) | T-헤더, T-주문서형, T-LLM("The docs never show a real secret key") |
| 공식 샘플 저장소도 "샘플에는 키가 들어 있지 않아요"로 바뀌었다. 커밋 `39bc448abc`(2026-11-17) 부터이고, 바로 앞 커밋 `8d0df11d14` 의 `express-javascript/server.js`, `public/widget/checkout.html`, `public/payment/checkout.html` 에는 문서용 테스트 키 2벌이 들어 있었다. | T-샘플 |
| 문서용 테스트 키의 제약(문서 글 기준): 결제 내역을 볼 수 없다, 가상계좌를 테스트할 수 없다, 카카오페이를 테스트할 수 없다. | T-FAQ, T-주문서형, T-무가입 |
| 2026-11 부터 모든 상점의 시크릿 키에 **API 키 접근 정책**(허용 IP 또는 국가)이 의무 적용된다. 허용 범위 밖 요청은 `403 API_KEY_ACCESS_DENIED`. 테스트·라이브 환경에 각각 등록한다. | T-릴리즈(2026년 11월), T-접근정책 |

테스트 환경이 라이브와 다른 점(T-환경, T-무가입):

- 카드: "테스트용 국내 카드번호는 없어요." 유효한 실제 카드로 인증해야 하고, 그래도 출금되지 않는다.
- 간편결제: 토스페이·네이버페이 등은 체험 상점 키로 연동 가능. 카카오페이는 계약 뒤 상점용 테스트 키로만. 페이코는 테스트 키로 불가.
- 가상계좌: 계좌번호 앞에 `X` 가 붙고, 실제 입금은 안 되며 개발자센터 "테스트 결제내역"에서 입금 처리를 누른다(로그인 필요).
- 자동결제(빌링): 카드번호 앞 6자리(BIN)만 유효해도 등록된다. 본인인증 번호는 `000000`.
- 테스트 환경의 각 API 는 분당 100건 제한.
- 오류 재현: 테스트 시크릿 키 + `TossPayments-Test-Code: {에러코드}` 헤더를 붙이면 그 오류가 그대로 돌아온다(라이브에서는 무시).
- 영수증 URL 은 생기지만 실제 데이터는 없다. 정산 기록은 조회되지 않는다.

### 2-2. 결제 흐름 (요청 → 인증 → 승인)

| 단계 | 내용 | 출처 |
|---|---|---|
| 준비 | 결제를 요청하기 **전에** `orderId` 와 `amount` 를 서버에 저장한다. | T-흐름, T-주문서형 |
| 요청 | 브라우저에서 SDK(`https://js.tosspayments.com/v2/standard`) 를 클라이언트 키로 초기화 → `widgets({customerKey})` → `setAmount()` → 주문서형은 `renderPaymentMethods()`+`renderAgreement()`, 결제창형은 `renderPaymentWindow()` → `requestPayment({orderId, orderName, successUrl, failUrl})`. | T-주문서형, T-결제창형 |
| 인증 | 구매자가 결제창에서 카드사 인증을 한다. 카드사가 구매자를 카드 소유자로 인증한다. | T-흐름 |
| 결과 | 성공하면 `successUrl?paymentType=…&orderId=…&paymentKey=…&amount=…` 로, 실패하면 `failUrl?code=…&message=…&orderId=…` 로 이동한다. | T-주문서형 |
| 승인 | 서버가 `POST https://api.tosspayments.com/v1/payments/confirm` 에 `{paymentKey, orderId, amount}` 를 보낸다. 인증은 `Authorization: Basic base64("시크릿키:")`. 성공하면 `200` 과 Payment 객체. | T-코어, T-헤더 |
| 시간 제한 | 결제창은 30분, 인증 뒤 승인은 **10분 안**. 넘기면 `EXPIRED` / `NOT_FOUND_PAYMENT_SESSION`. | T-이벤트, T-코어, T-주문서형 |
| 식별자 | `orderId` 는 6~64자, 영문·숫자·`-`·`_`·`=`. `customerKey` 는 22~255자(2026-10 부터), 추측 불가능한 값(UUID 권장), 비회원은 `ANONYMOUS`. `paymentKey` 는 최대 200자, 형식을 검사하지 말고 받은 그대로 저장. | T-코어, T-릴리즈, T-LLM |
| 결제 상태 | `READY` → `IN_PROGRESS` → `DONE` / `ABORTED` / `EXPIRED`, 그 뒤 `CANCELED` / `PARTIAL_CANCELED`. 가상계좌만 `WAITING_FOR_DEPOSIT`. | T-코어, T-이벤트 |

### 2-3. 금액 검증

- `successUrl` 로 돌아온 `amount` 가 처음 설정한 금액과 같은지 **반드시** 확인하고, 다르면 결제를 중단하고 구매자에게 알린다(T-주문서형, T-결제창형).
- 순서: `orderId` 로 미리 저장해 둔 값을 불러와 → 금액 비교 → 문제가 없을 때만 승인 API 호출(T-흐름 "결제 승인 전에: 승인할 데이터 검증하기").
- 웹훅 본문의 금액·주문번호도 그대로 믿지 말고 결제 조회 API 로 `orderId`·`totalAmount`·`mId`·`status` 를 대조한다(T-보안점검 4번).

### 2-4. 결제 실패 코드 (자주 쓰일 것만)

| 어디서 | 코드 | 뜻 | 출처 |
|---|---|---|---|
| failUrl / SDK | `PAY_PROCESS_CANCELED` | 구매자가 결제를 취소(이때 `orderId` 가 안 온다) | T-주문서형 |
| failUrl / SDK | `PAY_PROCESS_ABORTED` | 결제 실패 | T-주문서형 |
| failUrl, 승인 | `REJECT_CARD_COMPANY` (403) | 카드사 거절(비밀번호 오류·한도 초과 등) | T-주문서형, T-에러 |
| 승인 | `REJECT_CARD_PAYMENT` | 한도 초과 또는 잔액 부족 | T-환경(예시) |
| 승인 | `NOT_FOUND_PAYMENT_SESSION` (404) | 10분 초과, `paymentKey` 불일치, 키 짝 불일치 | T-주문서형 |
| 승인 | `ALREADY_PROCESSED_PAYMENT` (400) | 이미 처리된 결제 | T-에러 |
| 승인 | `FORBIDDEN_REQUEST` (403) | 키 또는 주문번호가 처음 요청과 다름 | T-주문서형 |
| 승인 | `EXCEED_MAX_DAILY_PAYMENT_COUNT`, `EXCEED_MAX_PAYMENT_AMOUNT` (400) | 하루 결제 횟수·금액 초과 | T-에러 |
| 승인 | `BELOW_MINIMUM_AMOUNT` (400) | 카드 100원, 계좌 200원 미만 | T-에러, T-FAQ |
| 공통 | `UNAUTHORIZED_KEY` (401), `INVALID_API_KEY` (400) | 키 오류 | T-키 |
| 공통 | `API_KEY_ACCESS_DENIED` (403) | 접근 정책 밖 IP | T-접근정책 |
| 취소 | `ALREADY_CANCELED_PAYMENT` (400), `NOT_CANCELABLE_AMOUNT` (403), `NOT_CANCELABLE_PAYMENT` (403) | 이미 취소 / 취소 불가 금액 / 취소 불가 결제 | T-에러 |
| 공통 | `FAILED_INTERNAL_SYSTEM_PROCESSING`, `FAILED_PAYMENT_INTERNAL_SYSTEM_PROCESSING` (500) | 토스 내부 / 결제 기관 오류 | T-에러 |
| 같은 `paymentKey` 로 반복 요청 | `DUPLICATED_REQUEST` | 중복 요청 | T-FAQ |

- 오류 응답 형식: `{"code": "...", "message": "..."}`. 이미 일어난 결제를 조회하면 Payment 객체의 `failure` 에 오류가 들어 있다(T-에러).
- **응답을 못 받았을 때**(타임아웃·5xx): 결과를 추측하지 말고 결제 조회 API 로 `status` 를 먼저 확인하고, 다시 보낼 때는 **처음과 같은 멱등키**를 쓴다(T-FAQ).

### 2-5. 멱등키 (`Idempotency-Key`)

| 사실 | 출처 |
|---|---|
| 모든 POST API 에 `Idempotency-Key` 헤더를 붙일 수 있다. GET 에 붙이면 무시된다. | T-헤더 |
| 값은 UUID 처럼 무작위, 최대 300자. 처음 요청한 날부터 15일간 유효. | T-헤더 |
| 같은 멱등키 + 같은 API 키 + 같은 주소 + 같은 메서드면 실제로 다시 처리하지 않고 첫 응답을 돌려준다. | T-헤더 |
| 300자 초과 → `400 INVALID_IDEMPOTENCY_KEY`. 첫 요청이 처리 중일 때 재요청 → `409 IDEMPOTENT_REQUEST_PROCESSING`(다시 요청해서 응답 확인). | T-헤더 |
| 멱등 요청에서 오류가 났을 때 멱등키를 바꿔 같은 요청을 다시 보내는 것은 위험하다. | T-헤더 |

### 2-6. 취소·부분 취소

| 사실 | 출처 |
|---|---|
| `POST /v1/payments/{paymentKey}/cancel`, 본문 `cancelReason`(필수, 200자). `cancelAmount` 를 넣으면 부분 취소, 없으면 전액 취소. 멱등키를 함께 쓰라고 권한다. | T-코어, T-취소 |
| 응답 Payment 객체의 `cancels[]` 에 취소가 쌓이고, 각각 `transactionKey`, `cancelAmount`, `refundableAmount`, `cancelStatus` 를 가진다. 상태는 `CANCELED` 또는 `PARTIAL_CANCELED`. | T-취소 |
| 요청에 `refundableAmount` 를 넣으면 현재 환불 가능 잔액과 다를 때 취소하지 않고 오류를 낸다. | T-코어 |
| 취소 기한: 카드는 기한 없음(1년 넘으면 안 될 수 있음), 계좌이체 180일, 가상계좌 보통 365일, 휴대폰은 당월. | T-취소 |
| 카드 환불 소요: 매입 전에는 취소 직후, 매입 뒤나 부분 취소는 영업일 3~4일. | T-취소 |
| 가상계좌는 입금 전에는 부분 취소 불가. 입금 뒤 취소하려면 환불 계좌(`refundReceiveAccount`)가 필요하다. | T-취소, T-코어 |

### 2-7. 웹훅

| 사실 | 출처 |
|---|---|
| 종류: `PAYMENT_STATUS_CHANGED`(모든 결제수단의 상태 변경), `DEPOSIT_CALLBACK`(가상계좌 입금·입금 취소), `CANCEL_STATUS_CHANGED`(해외 간편결제 취소 전용), `BILLING_DELETED`, 그 밖에 브랜드페이·지급대행·에스크로·링크페이·ARS 용. | T-웹훅, T-이벤트 |
| 등록: 개발자센터 웹훅 메뉴에서 상점아이디(MID)별로 등록한다(로그인 필요). 로컬 주소는 등록할 수 없고 외부에서 접근되는 주소여야 한다. | T-웹훅 |
| 형식: HTTP POST, JSON. 10초 안에 200 을 돌려줘야 한다. | T-웹훅 |
| 재전송: 실패하면 최대 7회, 간격 1·4·16·64·256·1024·4096분(처음부터 약 3일 19시간). | T-웹훅 |
| 검증: 모든 웹훅에 `tosspayments-webhook-signature` 헤더가 있다. `{본문}:{tosspayments-webhook-transmission-time}` 을 **보안 키**로 HMAC-SHA256 한 값이, 헤더의 `v1:` 뒤 값들(쉼표로 여러 개 가능)을 base64 로 푼 것 중 하나와 같으면 정상. | T-이벤트 |
| `transmission-time` 이 수신 시각과 5분 넘게 차이 나면 처리하지 않기를 권한다(재생 공격 방지). | T-이벤트, T-웹훅 |
| 중복 처리: `tosspayments-webhook-transmission-id` 는 보낼 때마다 새로 나오므로 중복 판정에 쓰지 말고, 본문에 `eventId` 가 있으면 그 값으로 한다. `eventId` 가 없는 웹훅도 있다(`PAYMENT_STATUS_CHANGED` 예시 본문에는 없다). | T-이벤트, T-보안점검 |
| `DEPOSIT_CALLBACK` 은 본문의 `secret` 이 승인 응답의 `secret` 과 같은지도 본다. | T-이벤트 |
| 웹훅이 안 오는 경우: 구매자가 결제창을 그냥 닫았을 때, 가상계좌 만료, 자동결제·키인 결제의 완료. | T-이벤트, T-FAQ |
| `PAYMENT_STATUS_CHANGED` 와 `DEPOSIT_CALLBACK` 을 모두 등록하면 가상계좌 상태 변경 때 웹훅이 두 번 온다. | T-이벤트 |
| 서명을 검증한 뒤에도 결제 조회 API 로 금액과 상태를 한 번 더 확인한다. | T-웹훅, T-보안점검 |

### 2-8. 가상계좌 등 결제수단 범위

- 주문서형 결제가 지원하는 수단: 신용·체크카드, 계좌이체(퀵계좌이체), 간편결제, 휴대폰, 가상계좌, 상품권(T-주문서형). 실제로 무엇이 보이는지는 상점 계약·설정에 따른다.
- 가상계좌: 발급 직후는 `WAITING_FOR_DEPOSIT` 이고 입금이 돼야 `DONE`. 입금 통보는 웹훅으로만 온다. 서버 대 서버 발급 API(`POST /v1/virtual-accounts`)도 있다(T-코어, T-이벤트).
- 최소 결제 금액: 카드 100원, 가상계좌 1원, 계좌이체 200원, 휴대폰 300원(T-FAQ).
- 밥마중 판단: 배달 주문은 바로 결제가 끝나야 하므로 가상계좌(입금 대기)는 초기 범위에서 뺀다. 카드·간편결제 중심으로 설계한다(판단이며 조사 사실 아님).

## 3. 자동결제(빌링)와 "보호자 카드 무인 결제"

공식 문서가 말하는 범위를 그대로 옮긴다.

| 사실 | 출처 |
|---|---|
| "자동결제는 리스크 검토 및 추가 계약 후 사용할 수 있습니다. **정기 구독형 서비스가 아니라면 정책적으로 자동결제 사용이 제한**되니 유의하세요." | T-빌링, T-빌링창, T-코어(자동결제) |
| 지원 수단은 신용·체크카드와 계좌이체(퀵계좌이체). 네이버페이·토스페이 빌링은 별도 심사. 해외카드는 불가. | T-빌링, T-빌링창 |
| 일반결제는 결제할 때마다 구매자 본인인증이 필요하지만, 자동결제는 **최초 본인인증으로 발급한 빌링키**가 이후 인증을 대신한다. 한 번 발급되면 "구매자 의사와 무관하게 빌링키로 계속 결제가 가능"하다. | T-빌링, T-빌링용어 |
| 빌링키 발급에는 카드번호, 유효기간, **카드 소유자의 생년월일(또는 사업자번호)** 이 필요하다. 등록창 방식은 토스가 휴대폰 본인인증을 제공하고, API 방식은 본인인증을 상점이 직접 구현해야 한다. | T-빌링용어, T-빌링API |
| "빌링키를 발급받을 때는 반드시 고객 본인인증을 먼저 받으세요." | T-빌링용어 |
| "카드사에서 빌링키의 **비정기적인 결제를 허용하지 않아서 심사가 어려울 수 있습니다.** 만약 고객의 결제 정보를 저장하고 비정기적 결제를 하고 싶다면 브랜드페이로 내 상점만의 간편결제 서비스를 구축하세요." | T-빌링용어 |
| 빌링키는 `customerKey` 와 묶여 있고, 다시 조회하는 API 가 없다. 결제 주기 스케줄링은 상점이 직접 구현한다. 자동결제 승인은 최대 60초가 걸린다. | T-빌링, T-빌링창, T-코어 |
| 자동결제는 일반 카드 결제보다 실패율이 높을 수 있다(재발급·한도 초과·분실 등). | T-빌링용어 |
| 테스트 환경에서는 본인인증 없는 방식만 쓸 수 있고, 카드번호 앞 6~8자리만 유효하면 등록된다. 자동결제 계약이 없는 키로 연동하면 `NOT_SUPPORTED_METHOD`. | T-빌링용어, T-빌링창 |
| 브랜드페이: 구매자가 카드·계좌를 한 번 등록하면 다음부터 **비밀번호**로 결제한다. "사용자 **본인 명의의 결제 수단만** 사용할 수 있어요." 수수료는 카드·계좌이체 수수료에 +1.0%. "브랜드페이 자동결제는 사용이 제한"되고 리스크 검토·추가 계약이 필요하다. | T-브랜드페이, T-브랜드빌링 |
| 카드번호를 직접 받아 결제하는 키인(비인증) 결제도 리스크 검토·추가 계약이 필요하고, 구매자의 카드번호를 저장해 쓸 수 없다. 도용 사고가 나면 상점이 배상할 수 있다. | T-코어(카드 번호 결제), T-비인증 |

밥마중에 대한 해석(판단):

- 어르신·아이가 주문할 때 보호자가 자리에 없어도 보호자 카드에서 결제되게 하려면 **자동결제(빌링) 계약**이 필요하다. 그런데 밥마중의 주문은 정기 구독이 아니라 그때그때 일어나는 결제라서, 문서가 말하는 "정책적 제한" 대상일 가능성이 높다. 실제로 허용되는지는 **토스페이먼츠에 문의해야만 알 수 있다(미확인).**
- 문서가 비정기 결제의 대안으로 권하는 브랜드페이는 결제할 때마다 **카드 주인(보호자)** 이 비밀번호로 인증하는 구조다. 어르신·아이 혼자 보호자 카드로 결제하는 용도가 아니다.
- 계약 없이 지금 할 수 있는 것은 **보호자가 직접 결제창에서 인증하는 일반결제**뿐이다.
- 문서에 없어서 `미확인`인 것: 가족(보호자) 카드를 다른 사람의 주문에 쓰는 것에 대한 카드사 약관·동의 요건, 자동결제 심사 기준과 기간, 체험 상점 테스트 키로 빌링 API 를 호출할 수 있는지.

## 4. 비교: 다른 PG 의 테스트 환경 (간단히)

| PG | 가입 없이 테스트? | 테스트에서 돈이 움직이나 | 실결제에 필요한 것 | 출처 |
|---|---|---|---|---|
| 토스페이먼츠 | 문서 글에는 "문서용 테스트 키" 언급이 남아 있으나 화면에는 안 보임. 가입(이메일)하면 체험 상점 키 | 안 움직임("결제가 승인되어도 실제 결제수단에서 돈이 출금되지 않아요") | 전자결제 신청 → 서류·홈페이지 심사 → 카드사 심사 | T-환경, T-제품 |
| 포트원(결제 연동 서비스) | 아니오. 콘솔 가입 필요("별도 계약 없이 무료로 회원가입"). 가입 뒤 "환경: 테스트" 채널을 추가하고, 일부 PG 는 공용 테스트 상점아이디를 고를 수 있다 | 해당 페이지에 설명 없음 → **미확인**(뒤에 붙는 PG 의 테스트 방식에 따를 것으로 보이나 확인 못 함) | 전자결제 신청, PG 와 계약 후 받은 상점아이디 입력 | P-준비, P-토스 |
| KG이니시스 | 공개 결제데모 페이지가 있고 데모 상점아이디는 `INIpayTest` 로 고정. 연동용 MID 는 "계약담당자 문의" | **움직임.** "데모결제 시 실 승인되며, 당일 자정(24:00) 이전에 자동으로 취소처리 됩니다." 가상계좌에 실제 입금하면 자동 환불되지 않는다. 국민카드는 테스트 결제 불가 | 계약 후 MID·Sign Key | I-데모, I-표준 |
| 나이스페이 | 아니오. 회원가입 뒤 가맹점관리자 TEST 상점에서 클라이언트 키 발급 | 안 움직임("샌드박스를 통해 TEST를 진행하는 경우 승인(결제)가 발생되지 않아", 응답은 임의값). API 주소 `sandbox-api.nicepay.co.kr` | 운영 도메인·운영 키로 교체(계약·심사 내용은 해당 페이지에 없음 → 미확인) | N-시작 |

정리: "실제 돈이 나가지 않는 테스트"라는 조건에 맞는 것은 토스페이먼츠와 나이스페이 샌드박스다. KG이니시스 데모는 실제 승인이 일어나므로 밥마중 테스트에 쓰지 않는다. 포트원은 여러 PG 를 한 번에 붙이는 서비스라서 지금 단계에서는 필요하지 않다.

## 5. 이 서버에서 실제로 해 본 것 (2026-12-04 14:04~14:11 KST)

조건: 계정 없음. 개인정보·카드 정보 입력 없음. 요청 사이 2초 이상. API 호출은 모두 13회, 브라우저 실행은 6회(문서 2쪽 열기 1회, 결제 UI 5회).

### 5-0. 어떤 키를 썼나

오늘 문서 화면에는 테스트 키가 보이지 않는다(2-1). 그래서 **공식 샘플 저장소의 2026-11-17 이전 커밋(`8d0df11d14`)에 공개돼 있던 문서용 테스트 키**를 썼다. 이 키는 토스페이먼츠가 "문서용"으로 스스로 공개했던 것이지만 지금은 문서에서 내려갔다는 점을 분명히 적어 둔다.

| 종류 | 값 | 오늘 상태 |
|---|---|---|
| 주문서형·결제창형 클라이언트 키 | `test_gck_docs_Ovk5rk1EwkEbP0W43n07xlzm` | 동작(결제 UI 렌더링됨) |
| 주문서형·결제창형 시크릿 키 | `test_gsk_docs_OaPz…BMw6` (가운데 가림. 전체 값은 위 커밋의 `express-javascript/server.js`) | 동작(인증 통과) |
| API 개별 연동 시크릿 키 | `test_sk_zXLk…YG5R` (같은 파일) | **막힘**(`401 UNAUTHORIZED_KEY`) |

시크릿 키는 테스트용이라도 저장소 문서에 통째로 적지 않았다(토스 문서가 시크릿 키를 문서에 싣지 않는 쪽으로 바뀐 것과 맞춘 것).

### 5-1. API 호출 결과

공통 명령 형태(본문은 가짜 값):

```bash
curl -s -X POST https://api.tosspayments.com/v1/payments/confirm \
  -u '<시크릿 키>:' -H 'Content-Type: application/json' \
  -d '{"paymentKey":"tpk_probe_not_a_real_payment_key_0001","orderId":"probe-order-000001","amount":1000}'
```

| # | 호출 | 키 | 응답 |
|---|---|---|---|
| 1 | 승인, 인증 헤더 없음 | 없음 | `401` `{"code":"UNAUTHORIZED_KEY","message":"인증되지 않은 시크릿 키 혹은 클라이언트 키 입니다.","data":null}` |
| 2 | 승인, 아무 문자열 키 | 가짜 | `401 UNAUTHORIZED_KEY` |
| 3 | 승인, 가짜 `paymentKey` | `test_gsk_docs_…` | `404` `{"code":"NOT_FOUND_PAYMENT_SESSION","message":"결제 시간이 만료되어 결제 진행 데이터가 존재하지 않습니다."}` → 키는 인증됨 |
| 4 | 승인, 가짜 `paymentKey` | `test_sk_zXLk…` | `401 UNAUTHORIZED_KEY` → 이 키는 더 이상 유효하지 않음 |
| 5 | 승인 + `TossPayments-Test-Code: REJECT_CARD_PAYMENT` | `test_gsk_docs_…` | `403` `{"code":"REJECT_CARD_PAYMENT","message":"한도초과 혹은 잔액부족으로 결제에 실패했습니다."}` → 오류 재현 헤더 동작 |
| 6 | `GET /v1/payments/{가짜 paymentKey}` | `test_gsk_docs_…` | `404` `{"code":"NOT_FOUND_PAYMENT","message":"존재하지 않는 결제 정보 입니다."}` |
| 7 | `POST /v1/payments/{가짜 paymentKey}/cancel` + 멱등키 | `test_gsk_docs_…` | `404 NOT_FOUND_PAYMENT` |
| 8, 10 | 승인 + 멱등키 301자 (2번 시도) | `test_gsk_docs_…` | 두 번 모두 `500` `{"message":{"status":500,"error":"Internal Server Error","path":"/v1/payments/confirm"}}`. **문서(T-헤더)는 `400 INVALID_IDEMPOTENCY_KEY` 라고 하지만 실제 응답은 달랐다.** |
| 11 | 승인 + 멱등키 300자 | `test_gsk_docs_…` | `404 NOT_FOUND_PAYMENT_SESSION` (길이 300자는 받아들여짐) |
| 12 (2회) | 승인 + 같은 UUID 멱등키로 2번 | `test_gsk_docs_…` | 두 번 모두 `404 NOT_FOUND_PAYMENT_SESSION`. 응답 헤더에 `idempotency-key` 가 그대로 돌아오고, 두 번째 응답에는 첫 요청의 `x-tosspayments-trace-id` 가 함께 들어 있었다 → 첫 응답을 다시 돌려준 것으로 보인다 |
| 9 | `GET /v1/payments/orders/{orderId}` | `test_gsk_docs_…` | `404` `{"code":"NOT_FOUND_MERCHANT","message":"존재하지 않는 상점 정보 입니다."}` → `gsk` 키로는 주문번호 조회가 안 된다는 문서 설명과 맞음 |

### 5-2. 브라우저(Playwright, headless Chromium)

방법: 서버를 띄우지 않고 Playwright 의 요청 가로채기(`context.route`)로 `http://localhost:4000/checkout` 에 시험용 주문서 HTML 을 끼워 넣었다. 포트를 열지 않았고 기존 시연 서버(8443)는 건드리지 않았다.

| 해 본 것 | 결과 |
|---|---|
| 문서용 클라이언트 키로 주문서형 결제 UI 그리기(금액 1,000원, `customerKey=ANONYMOUS`) | 성공. 맨 위에 "테스트 환경이에요. 실제로 결제되지 않아요." 안내가 나오고, 결제수단은 퀵계좌이체·신용·체크카드·토스페이·페이코·카카오페이·네이버페이가 보였다. 가상계좌·상품권은 없었다 |
| `successUrl` 을 `https://shop.example.test/success` 로 주고 결제 요청 | 실패: `INVALID_PARAMETERS 잘못된 successUrl 입니다.` → 가짜 도메인은 안 받고 `http://localhost:4000` 은 받았다 |
| 신용·체크카드 → 국민 → 결제하기 | 결제창이 열림. 안쪽 화면은 `payment-gateway-sandbox.tosspayments.com` 을 거쳐 **실제 KB국민카드 인증 화면**(`customer.kbcard.com`, "KB Pay 결제 / ISP 결제 / 앱 없이 결제")이었다 |
| 여기서 더 진행 | **하지 않았다.** 실제 카드와 카드 주인의 인증이 필요해서 개인정보 없이 통과할 수 없다 |
| 결제창의 "인증 취소" 버튼 누르기 | SDK 가 `USER_CANCEL 취소되었습니다.` 오류를 돌려주고 주문서 화면에 머물렀다(PC 화면에서는 `failUrl` 로 이동하지 않았다) |

### 5-3. 검증 가능한 범위 정리

| 항목 | 계정·사업자 없이 지금 | 이유 / 필요한 것 |
|---|---|---|
| 결제 UI 렌더링, 결제창 열기 | 가능(확인함) | 단, 문서에서 내려간 옛 문서용 키에 기대는 것이라 언제든 막힐 수 있다 |
| 구매자가 결제를 취소한 경우 처리 | 가능(확인함) | |
| 승인·조회·취소 API 의 오류 경로, 오류 재현 헤더, 멱등키 재전송 | 가능(확인함) | 위와 같은 조건 |
| **승인 성공(200, Payment 객체)** | **불가** | 유효한 `paymentKey` 는 카드사 인증을 끝내야 나온다. 테스트용 카드번호가 없다(T-무가입). 사람이 자기 카드로 인증해야 함(출금은 안 됨) |
| **취소·부분 취소 성공** | **불가** | 승인된 결제가 있어야 한다 |
| **승인 금액을 바꿔 보냈을 때의 응답** | **불가** | 유효한 `paymentKey` 가 있어야 한다 |
| **웹훅 수신·서명 검증·재전송** | **불가** | 웹훅 등록은 개발자센터 로그인 필요, 서명 검증용 보안 키도 계정에서 확인, 수신 주소는 외부 공개 주소여야 함 |
| 가상계좌 발급·모의 입금 | 불가 | 문서용 키로는 가상계좌 테스트 불가(T-주문서형), 서버 발급 API 에 필요한 `test_sk` 키는 막힘, 입금 처리는 개발자센터 로그인 필요 |
| 자동결제(빌링) | 불가 | API 개별 연동 키가 필요한데 공개 키가 막힘. 계약 여부와 무관하게 계정이 있어야 시험 가능 |
| Playwright 로 카드 결제창 자동 통과 | 불가 | 카드사 실제 인증 화면이 뜬다. 자동화로 넘기려면 실제 카드 정보가 필요해 하지 않는다 |

## 6. 설계에 반영할 점

1. 자동 테스트(pytest·Playwright)는 전부 **내부 모의 PG(`mock`)** 로 돌린다. 토스 테스트 환경은 성공 경로를 자동화할 수 없다.
2. `toss_test` 는 환경 변수에 `test_` 로 시작하는 키가 있을 때만 켠다. `live_` 키는 코드가 거부한다.
3. `toss_test` 의 성공 경로(승인·취소·웹훅)는 CEO 가 테스트 키를 발급하고 **사람이 한 번 손으로** 카드 인증을 해야 확인된다. 그 전까지 표시는 `부분 구현`이다.
4. 문서와 실제 응답이 다른 경우가 있었다(멱등키 301자 → 500). 오류 처리는 "모르는 응답이 오면 결제 조회로 확정"을 기본으로 한다.
5. 보호자 카드 무인 결제는 설계에 자리를 만들어 두되, 실제 PG 에서는 `외부 권한 및 계약 필요`로 표시한다.

## 7. CEO 확인이 필요한 것

1. 토스페이먼츠 개발자센터 가입(이메일만 필요, T-무가입) 여부. 가입하면 체험 상점 테스트 키·테스트 결제내역·웹훅 등록을 쓸 수 있다. **계정 생성이라 CEO 승인 사항.**
2. 가입한다면, 테스트 환경에서 사람이 자기 카드로 1회 인증해 볼지 여부(공식 문서상 출금 없음). 원하지 않으면 `mock` 만으로 시연한다.
3. 실결제: 사업자등록 → 전자결제 신청(개인사업자: 사업자등록증 / 법인: 사업자등록증·법인등기부등본·주주명부·법인인감증명서) → 서류·홈페이지 심사 1~2일 → 카드사 심사 최대 14일(T-제품).
4. 보호자 카드 무인 결제를 실제로 하려면 토스페이먼츠에 자동결제(빌링) 또는 브랜드페이 도입 문의(1544-7772)가 필요하다. 외부 업체 문의라 CEO 가 해야 한다.

## 8. 미확인 목록

- 옛 문서용 `test_gck_docs`/`test_gsk_docs` 키가 언제까지 응답할지(문서에서 내려갔으므로 의존하면 안 됨).
- 체험 상점(가입만 한 상태)에서 보안 키가 발급되는지, 빌링 API 를 호출할 수 있는지.
- 주문서형·결제창형 연동 키만 쓰는 상점의 웹훅 서명 검증에 어떤 키를 쓰는지(문서는 보안 키가 "API 개별 연동 키에만 발급"된다고 함).
- 승인 금액 불일치, 중복 승인, 부분 취소 초과 때의 실제 응답 코드(문서의 코드 목록만 확인, 호출은 못 함).
- 포트원 테스트 채널에서 돈이 움직이는지, 나이스페이 실결제 계약·심사 절차.
- 밥마중 같은 "가족 대신 결제" 서비스에 자동결제가 허용되는지(토스페이먼츠 문의 필요).
