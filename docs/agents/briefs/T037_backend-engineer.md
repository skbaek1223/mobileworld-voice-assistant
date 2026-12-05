# T037 — 식사 후 별점 요청·0~5점 리뷰·별점 반영 추천 (담당: backend-engineer, voice-lead 협업)
결정 **D32** 구현.
1. 배달·포장 완료 후 `review_prompt_delay_min`(운영 설정, 기본 30분, 데모 가게 주문은 1분) 뒤에 주문자(어르신·아동·일반·보호자 본인 주문)에게 이벤트 `review.prompt` {order_id, menu names, restaurant}. jobs 방식으로. 이미 리뷰가 있거나 취소된 주문은 안 보냄. 한 주문에 한 번.
2. `POST /api/orders/{id}/review` 를 senior·child(본인 주문)도 쓸 수 있게, `rating` 0~5(정수, 0 허용), body 선택. 아동은 별점만(글 없음). 보호자가 대신 주문한 구성원 주문은 구성원이 평가.
   `GET /api/reviews/pending` (내가 아직 평가 안 한 완료 주문 목록) 추가.
3. 추천 반영: 메뉴별 평점 = 다른 사용자 리뷰만(본인 제외), 표본 보정 평균((C·m + Σr)/(C+n), C=5, m=전체 평균). `services/recommendations.py` 의 점수에 `popularity` 요소(가중치 설정값)를 더하고 recommendation_logs 의 요소에 기록, 카드 `reason` 에 "다른 분들이 좋아했어요(★4.6, 12명)" 같은 이유(표본 3개 이상일 때만). 음식점 목록에도 메뉴·가게 평균(0~5) 표시는 기존 rating 칸 사용. 데모 리뷰는 is_demo 로 구분하되 계산에는 넣어도 됨(화면에 데모 표시).
4. 음성: 음성 도구에 `rate_order(order_id, stars)` — 음성 비서가 "방금 드신 ○○ 어떠셨어요? 별 0개에서 5개 중에 몇 개 주실래요?"로 묻고 숫자를 들으면 확인 없이 저장(돈이 오가지 않으므로). `review.prompt` 이벤트를 받으면 음성 세션이 먼저 묻는 흐름. 실제 모델 호출 없이 가짜 LLM 테스트로.
5. 계약 갱신, 테스트 `tests/api/test_review_prompt.py`(지연 후 1회 이벤트, 0점 허용, 아동 글 불가, 남의 주문 불가, 별점 높은 메뉴가 다른 사용자 추천에서 앞으로, 본인 리뷰 제외), 음성 테스트 1개 이상.
쓸 수 있는 파일: `backend/app/services/reviews.py`, `backend/app/routers/reviews.py`, `backend/app/services/recommendations.py`(popularity 요소만 — T036 이 역할·허용 메뉴 부분을 동시에 고침, 충돌 주의: 작은 함수로 분리해서 끼워 넣기), `backend/app/voice/`, `backend/app/db/migrations/1xx_*.sql`(110번대), `tests/api/test_review*.py`, `tests/api/test_voice*.py`, `docs/03_api_contract.md`(10·16·18절). 포트 8663. 전체 `pytest tests/api` 실패 0.
