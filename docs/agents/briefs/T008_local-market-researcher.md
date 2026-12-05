# T008 — Phase 2: 안암 음식점 조사 B 묶음 (담당: local-market-researcher)
## 목표
고려대 안암캠퍼스·안암동 주변(안암역·고려대역·안암오거리·참살이길, 성북구 안암동과 맞닿은 제기동 일부)의 **실제** 음식점과 메뉴를 공개 정보로 조사한다.
이 묶음의 업종: 도시락, 국수·면 요리, 분식, 아동이 좋아할 만한 음식(돈가스·김밥·주먹밥·우동·햄버거 등)  (다른 묶음은 다른 담당이 동시에 조사한다.)
## 목표 수량과 원칙
- 음식점 10곳 이상, 메뉴 50개 이상을 **목표**로 하되, 확인되지 않으면 채우지 않는다. 수량보다 정확성.
- 지점이 실제로 그 주소에 있는지 확인한다(프랜차이즈라고 지점이 있다고 가정하지 않는다). 폐업 표시가 있으면 뺀다.
- 가격은 출처에 적힌 값만. 출처마다 다르면 가장 최근 것을 쓰고 notes 에 적는다. 모르면 빈칸 + verify_status=부분확인.
- 배달·포장 가능 여부, 최소 주문 금액, 배달비는 공개된 것만. 모르면 빈칸.
- 영양성분·알레르기 정보는 공식 자료(프랜차이즈 본사 공개 자료)가 있을 때만 별도 열에 URL을 적는다. 값을 추정하지 않는다.
- 전화번호·사장님 이름 같은 정보는 모으지 않는다.
## 출처 우선순위
① 음식점·프랜차이즈 공식 사이트(메뉴·가격) ② 네이버 지도·카카오맵 장소 페이지(공개 화면) ③ 다이닝코드·식신 등 맛집 서비스
④ 블로그·기사(2차 출처 — 이것만 있으면 verify_status=부분확인). 한 사이트에 짧은 시간에 많은 요청을 보내지 않는다.
## 산출물 (쓸 수 있는 파일)
- `data/raw/anam_restaurants_B.csv` 열: rid,name,address,category,hours,delivery_available,takeout_available,min_order,delivery_fee,
  source_url,source_type,verified_date,partner_status,verify_status,notes  (rid 는 B01, B02 …; partner_status 는 전부 candidate;
  verify_status 는 확인됨(공식·지도에서 이름·주소 확인) / 부분확인 / 미확인)
- `data/raw/anam_menus_B.csv` 열: rid,menu_name,price_krw,description,source_url,source_type,verified_date,verify_status,allergen_source_url,notes
- `docs/research/anam_sources_B.md` — 음식점별 출처 목록, 조사 방법, 확인 못 한 것, 고령자·아동에게 맞는 메뉴에 대한 메모(추정은 "추정" 표시)
## 완료 조건
CSV 가 파이썬 csv 모듈로 읽히고(직접 확인), 모든 행에 source_url·verified_date 가 있다. 전달 요약에 음식점 수·메뉴 수·확인됨/부분확인 수를 적는다.
