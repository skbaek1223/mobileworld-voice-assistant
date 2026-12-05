# T044 — 보호자·주문한 사람 양쪽 배달 현황 (담당: frontend-engineer)
결정 **D38**(2). 먼저 `CLAUDE.md`, `_common.md`, `_web_common.md`. 참고: 예전 시연 `legacy/`(v5 parent.js·senior 화면의 진행 단계 표시).
1. 보호자 화면(`web/guardian/`): 홈 '가족별 지금 주문' 카드와 구성원 주문 상세에, 진행 중 주문의 **배달 단계 막대**(받았어요 → 만드는 중 → 오는 중 → 도착, 현재 단계 강조, 시각)를 보인다. 폴링(`/api/events` 또는 주문 조회)으로 새로고침 없이 바뀐다. 승인 대기·결제 대기 단계도 앞에 표시. 도착하면 '도착했어요' 표시 후 잠시 뒤 '최근 주문'으로.
2. 어르신 화면(`web/senior/`)·아이 화면(`web/child/`): 메뉴 선택 → 확인 → 주문 후 **바로 진행 화면**으로 가서 같은 4단계가 실시간으로 넘어가는지 확인하고, 안 되면 고친다(어르신은 큰 글씨, 아이는 그림). 홈으로 돌아가도 진행 중 주문이 위에 보이게. (고령자 홈 3개 한 화면 D36 은 유지: 진행 중 표시는 작게 한 줄.)
3. 실측: 포트 8671 에 새 DB로 서버를 띄우고 데모 식당 '데모 자동 진행'(restaurants.demo_auto_progress=1, 운영자 화면 또는 DB)을 켠 뒤, 어르신 김순자 주문 → 약 30초 안에 도착까지 보호자·어르신 화면이 함께 바뀌는지, 아이 하늘도 같은지. 캡처: `docs/06_design_captures/v6_d38_guardian_tracking.png`, `v6_d38_senior_tracking.png`, `v6_d38_child_tracking.png`(390×844, 중간 단계 '만드는 중' 또는 '오는 중'일 때).
4. 점검 스크립트 `tests/web/check_d38.py` 추가·통과, 기존 check_guardian·check_senior·check_child 통과 유지.
쓸 수 있는 파일: `web/guardian/`, `web/senior/`, `web/child/`, `tests/web/`(check_index 제외), 캡처. `web/index.html`·`web/split.html` 은 T043 이 고치는 중이니 손대지 않는다. 서버 파일 금지(서버가 진행 단계를 안 주면 전달 요약에 적기).
