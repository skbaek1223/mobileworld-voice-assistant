# T027 — 개인화 프로필·메모리·추천 (담당: personalization-engineer, memory-curator 역할 포함)
계약 **16절** 전부 + 원문 10.1~10.4. 개인화 항목마다 출처·생성 시각·수정 시각·확인 상태, 장기/최근 선호 충돌 처리(최근 우선 + 확인 질문 대기), 한 번의 행동으로 확정하지 않음(반복 기준은 설정값).
건강·알레르기는 LLM·대화로 바로 못 바꾸고 보호자/본인 확인 절차. 추천은 원문 10.3 의 8단계 순서(지역·영업 → 품절 → 알레르기·제한 → 한도·주문 조건 → 선호·이력 → 시간대·가격 → 점수 → 이유)를
`recommendation_logs` 에 단계별로 기록, 기존 v5 규칙(domain/rules.py) 대비 비교 함수. 고령자 추천 응답은 RecoMenu(음식점 이름 포함, D28). 정보가 없으면 안전하다고 하지 않음.
쓸 수 있는 파일: `backend/app/routers/{recommendations,personalization,memory}.py`, `backend/app/services/{recommendations,personalization,memory}.py`, `backend/app/db/migrations/060_*.sql`, `tests/api/test_{recommendations,personalization,memory}*.py`. 포트 8646.
