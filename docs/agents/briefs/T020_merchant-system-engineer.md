# T020 — Phase 2 마무리: 안암 음식점 후보 데이터 확정과 입점 계획 (담당: merchant-system-engineer)
## 목표
조사(T007·T008)와 검증(T019) 결과를 합쳐 **최종 후보 데이터**를 만들고, 입점 절차 계획을 쓴다. 코드는 이 작업에서 만들지 않는다.
## 입력 자료
`data/raw/anam_restaurants_{A,B}.csv`, `anam_menus_{A,B}.csv`, `data/raw/factcheck_restaurants.csv`, `docs/research/anam_sources_{A,B}.md`, `docs/research/anam_factcheck.md`,
원문 6절, 결정 D07·D14, `docs/research/legal_requirements.md`(전자상거래법 제20조 통신판매중개자 고지), 경쟁 서비스 입점 절차 `docs/01_parts/*.md`(사장님 쪽)
## 할 일
1. `data/anam_restaurant_candidates.csv` — A·B 를 합친다. 열: rid,name,address,category(원문 값),service_category(죽/한식·백반/국밥·탕/생선구이/도시락/국수·면/분식/아동 선호/기타 중 하나),
   hours,delivery_available,takeout_available,min_order,delivery_fee,source_url,source_type,second_source_url,verified_date,partner_status(전부 candidate),
   verify_status,area_flag(중심/가장자리),notes. 검증 결과 반영: B03 은 확인됨으로 올리고 두 번째 출처를 적는다. A02 는 notes 에 "현재 영업 미확인(2021년 기사)"을 남긴다.
   값을 새로 지어내지 않는다. 빈칸은 빈칸으로 둔다.
2. `data/anam_menu_candidates.csv` — 열: rid,menu_name,price_krw,description,source_url,source_type,verified_date,verify_status,allergen_source_url,price_note
   (프랜차이즈 공식 가격은 price_note 에 "매장별로 다를 수 있음"). 중복 행 제거(같은 rid·같은 메뉴명), 가격이 숫자인지 검사.
3. `data/README.md` — 파일 설명, 열 뜻, 상태 값(candidate/contacted/onboarding/partner/demo), 수집 날짜, **쓰는 조건**(제휴 전에는 주문 불가 후보로만 표시, 정식 입점처럼 보이지 않게, 출처 표시).
4. `docs/02_restaurant_sources.md` — 출처별 음식점·메뉴 수, 출처 신뢰도와 robots.txt 확인 결과, 검증 결과 요약(29곳 일치, 가격 416행 불일치 0), 업종별 수, 못 찾은 업종(건강식), 빈칸으로 남은 항목과 이유(D07),
   고령자·아동에게 맞을 만한 업종 메모는 "추정"으로 표시.
5. `docs/02_merchant_onboarding_plan.md` — 상태 단계(candidate → contacted → onboarding → partner)마다 누가 무엇을 하는지, 필요한 서류·동의(정보 이용 동의, 메뉴·가격·사진 사용 권한),
   운영자 화면에서의 심사 절차, 음식점 관리자 계정 발급, 경쟁 서비스 입점 절차에서 참고할 점(확인된 것만), 입점 제안 연락 문안 **초안**(보내지 않는다 — 연락은 CEO 승인 사항),
   제휴 전 공개 표시 원칙, 데모 음식점과 실제 후보의 구분, CEO 가 할 일 목록.
## 쓸 수 있는 파일
`data/anam_restaurant_candidates.csv`, `data/anam_menu_candidates.csv`, `data/README.md`, `docs/02_restaurant_sources.md`, `docs/02_merchant_onboarding_plan.md`
## 완료 조건
두 CSV 를 csv 모듈로 읽어 행 수·빈칸 수·verify_status 분포를 직접 세어 전달 요약에 적는다. 원본(data/raw)은 고치지 않는다. 외부에 연락하지 않는다.
