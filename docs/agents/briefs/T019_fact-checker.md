# T019 — Phase 2 검증: 안암 음식점·메뉴 데이터 출처 대조 (담당: fact-checker)
## 목표
local-market-researcher 가 모은 음식점 29곳·메뉴 429행이 **적힌 출처에 실제로 있는지** 독립적으로 확인한다. (조사한 사람과 검증하는 사람을 분리)
## 입력 자료
`data/raw/anam_restaurants_A.csv`(20곳), `anam_menus_A.csv`(307행), `anam_restaurants_B.csv`(9곳), `anam_menus_B.csv`(122행),
`docs/research/anam_sources_A.md`, `anam_sources_B.md`, 지시서 `docs/agents/briefs/T007_local-market-researcher_retry2.md`(verify_status 규칙)
## 할 일
1. **음식점 29곳 전부**: source_url 을 직접 열어 이름·주소가 출처에 그대로 있는지, 폐업 표시가 없는지 확인. verify_status 가 규칙에 맞게 붙었는지 판정.
2. **메뉴 가격 표본**: 음식점마다 메뉴 3개(메뉴가 3개 이하면 전부)를 골라 가격이 출처와 같은지 확인. 프랜차이즈 공식 메뉴는 브랜드당 5개.
   틀린 것이 나온 음식점은 그 음식점의 메뉴를 전부 확인한다.
3. B 묶음(전부 부분확인)을 올릴 수 있는지: 착한가격업소(goodprice.go.kr)·공식 사이트 등 **두 번째 독립 출처**를 찾아 이름·주소가 맞으면 "확인됨으로 올림 제안"
   (A 담당 보고: B03 고대멸치국수는 착한가격업소에서 확인 가능).
4. 중복·모순: 같은 가게가 A·B 양쪽에 있거나, 같은 가게의 가격이 출처마다 다른 경우를 찾는다.
5. 방법 제한: 네이버 지도·카카오맵·다이닝코드는 자동으로 열지 않는다(D07). 차단된 사이트는 우회하지 않는다. 페이지 사이 2초 이상.
## 산출물 (쓸 수 있는 파일 — 원본 CSV 는 고치지 않는다)
- `data/raw/factcheck_restaurants.csv` 열: rid,name,check(주소/영업/가격표본),verdict(일치/불일치/접근 불가),detail,second_source_url,suggested_verify_status,checked_date
- `docs/research/anam_factcheck.md` — 판정 수, 고쳐야 할 행 목록(rid·메뉴명·현재 값·출처 값), 올림 제안, 중복·모순, 검증 방법과 한계
## 완료 조건
29곳 모두 판정이 있고, 가격 표본 수와 불일치 수를 전달 요약에 적는다. 직접 열어 본 것만 "일치"로 적는다.
