# T015 — Phase 1 검증: 경쟁 서비스 조사 결과 출처 대조 (담당: fact-checker)
## 목표
competitor-analyst·researcher 가 적은 사실이 **적힌 출처에 실제로 있는지** 독립적으로 다시 확인한다. (조사한 사람과 검증하는 사람을 분리)
## 입력 자료
`docs/01_parts/baemin.md`, `baemin_features.csv`, `yogiyo.md`, `yogiyo_features.csv`, `ddangyo.md`, `ddangyo_features.csv`,
`gapfill_baemin_yogiyo.md`, `gapfill_features.csv`
## 할 일
1. 세 서비스의 provided 가 Y·Y(부분)·Y(2차)인 모든 행에 대해 source_url 을 직접 열어, 그 페이지에 해당 기능·흐름의 근거가 있는지 확인한다.
   (스크립트로 그려지는 공식 웹은 Playwright headless Chromium 으로 글만 읽어도 된다. 로그인·차단 우회·앱 설치·계정 생성은 하지 않는다. 페이지 사이 2초 이상.)
2. 판정: `일치`(출처에 근거 있음) / `부분 일치`(기능은 있으나 적힌 흐름·수치가 출처와 다름) / `근거 없음`(출처에 그런 내용이 없음) / `출처 접근 불가`(열리지 않음 — 이유).
3. 문서 본문에 적힌 수치(중개수수료율, 고객센터 시간, 날짜, 단계 수)도 같은 방식으로 대조한다.
4. `근거 없음`·`부분 일치`는 어떻게 고쳐야 하는지 한 줄 제안을 붙인다. 원본 파일은 고치지 않는다(종합하는 product-planner 가 반영).
## 산출물 (쓸 수 있는 파일)
- `docs/01_parts/factcheck_competitors.csv` 열: service,feature,claimed,source_url,verdict,evidence_quote(짧게),checked_date,fix_suggestion
- `docs/01_parts/factcheck_competitors.md` — 서비스별 판정 수, 고쳐야 할 항목 목록, 접근 불가 출처 목록, 검증 방법
## 완료 조건
대상 행 전부에 판정이 있다. 전달 요약에 서비스별 일치/부분 일치/근거 없음/접근 불가 수를 적는다.
