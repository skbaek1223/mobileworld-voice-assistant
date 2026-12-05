# T032 — 음식점 관리자 화면·운영자 화면 (담당: frontend-engineer, merchant-system-engineer 와 계약 공유)
`web/merchant/`: 입점 신청, 로그인 후 신규 주문(폴링 + 소리 없는 강조), 접수(예상 조리 시간)·거절, 조리 시작·완료, 배달 요청(테스트 배달), 주문 내역, 메뉴·옵션·품절·영업시간·일시 중지, 판매·정산(테스트 결제 기준), 문의. PC 폭(1280)과 태블릿 폭 모두.
`web/admin/`: 입점 신청 심사, 음식점·메뉴 검증 상태, 사용자·가족 관리, 주문·결제 현황, 장애·실패 기록, 문의, 개인정보 접근 기록, 지표·통계, 운영 설정(candidate_public). 계약 12절·19절.
쓸 수 있는 파일: `web/merchant/`, `web/admin/`, `tests/web/check_{merchant,admin}.py`. 포트 8652.
