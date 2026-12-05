# 화면 작업 공통 규칙 (2차 개발)
- 기준: `docs/03_api_contract.md`(호출할 API·오류 코드), `docs/06_screen_specs.md`(화면 구성·문구), `docs/06_design_system.md` + `web/shared/tokens.css`·`components.css`·`gallery.html`(마크업 그대로 따라 쓰기),
  `docs/05_accessibility_requirements.md`, `docs/05_child_ux_requirements.md`, 결정 D16~D28(특히 D26·D27·D28).
- 공통 JS: `web/shared/api.js`(BM.api·BM.poll·BM.won·BM.esc·BM.kst·BM.toast). 고치지 않는다. 화면마다 `<html data-slot="…">` 로 슬롯을 정한다(나란히 보기에서 역할별 로그인 유지).
- 빌드 없는 HTML/CSS/JS(ES 모듈 허용), 이모지 금지(아이콘은 `/shared/icons/sprite.svg`), 모든 화면에 로딩·빈·오류 상태, "테스트 결제·데모 가게·입점 준비 중·예시 이미지" 표시를 숨기지 않는다.
- **서버 API 가 동시에 개발 중이다.** 계약대로 호출하는 코드를 쓰고, 아직 404/501 인 API 는 화면에 "준비 중" 오류 상태를 보이게 둔다. 가짜 데이터로 화면을 채우지 않는다.
- 확인: `scripts/run_dev.sh <포트>` 로 띄워 Playwright(conda base python3)로 390×844 에서 열어 콘솔 오류 0, 가로 스크롤 0, 이미 구현된 API(로그인·가족·초대·설정·이벤트)로 실제 흐름을 눌러 본다.
  확인용 스크립트는 `tests/web/check_<영역>.py`에 남긴다. 캡처는 `docs/06_design_captures/v6_<영역>_*.png`.
- 끝내기: log_task.py 1건 + 전달 요약. git commit 금지. 포트는 지시서 것만, 끝나면 pid 로 끈다.
