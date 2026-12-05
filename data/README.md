# data/ 폴더 설명 (확인일 2026-12-04)

안암동 일대 음식점 **후보** 데이터. 전부 공개 페이지에서 사람이 보는 속도로 조사했다. 실제 음식점은 제휴 전까지 모두 `candidate`(주문 불가)다.

## 파일
| 파일 | 내용 | 행 수 |
|---|---|---|
| `anam_restaurant_candidates.csv` | 음식점 후보 최종본(조사 A 20곳 + B 9곳 합침) | 29 |
| `anam_menu_candidates.csv` | 메뉴 후보 최종본(같은 rid·메뉴명 중복 0건 제거) | 429 |
| `raw/anam_restaurants_{A,B}.csv`, `raw/anam_menus_{A,B}.csv` | 조사 원본. **수정하지 않는다** | A 20·B 9 / A 307·B 122 |
| `raw/factcheck_restaurants.csv` | T019 대조 결과(29곳 x 주소·가격표본 = 58행) | 58 |

## 음식점 열 (anam_restaurant_candidates.csv)
- `rid` 후보 번호(A01~A20, B01~B09). 메뉴 파일과 이어 주는 열.
- `name`, `address` 출처에 적힌 그대로. 지번 주소인 곳(A08, A09)도 있다.
- `category` 출처 원문 업종 값. `service_category` 밥마중 분류(죽 / 한식·백반 / 국밥·탕 / 생선구이 / 도시락 / 국수·면 / 분식 / 아동 선호 / 기타). 분류는 이름·업종 기준으로 사람이 붙인 것이며 `아동 선호`는 근거 자료가 없어 한 곳에도 쓰지 않았다.
- `hours`, `delivery_available`, `takeout_available`, `min_order`, `delivery_fee` 출처에 적힌 것만. **빈칸 = 확인하지 못함**(없다는 뜻이 아니다). `min_order`·`delivery_fee`는 29곳 모두 빈칸.
- `source_url`, `source_type` 1차 출처와 종류. `second_source_url` 독립된 두 번째 출처(있을 때만: A01, A03, B03).
- `verified_date` 확인한 날짜(전부 2026-12-04).
- `partner_status` 전부 `candidate`.
- `verify_status` `확인됨` = 공식 사이트·공공자료, 또는 독립 출처 2곳에서 이름·주소 일치. `부분확인` = 출처 1곳뿐이거나 현재 영업을 못 확인.
- `area_flag` `중심`(안암동 주소) / `가장자리`(제기동·용두동·종암동·회기동 주소, 결정 D14). 주소만 보고 붙인 추정이며 서비스 지역 판정과는 별개. 행정동을 모르는 A10은 빈칸.
- `notes` 한계·주의.

## 메뉴 열 (anam_menu_candidates.csv)
`rid, menu_name, price_krw`(원, 숫자. 가격을 못 찾은 13행은 빈칸), `description`(전부 빈칸), `source_url, source_type, verified_date, verify_status`, `allergen_source_url`(전부 빈칸 = 알레르기·영양 자료를 못 찾음), `price_note`(가격 성격: 공식 권장가는 "매장별로 다를 수 있음", 폴레 표기는 "갱신일 미상" 등).
A04·A05는 A03, A08·A09는 A07과 같은 공식 메뉴판을 쓰므로 메뉴 행이 따로 없다(4곳). 그래서 메뉴가 있는 곳은 25곳이다.

## 상태 값 (partner_status)
`candidate`(조사만 함, 주문 불가) → `contacted`(CEO 승인 뒤 연락함) → `onboarding`(서류·동의 수집·심사 중) → `partner`(제휴 완료, 주문 가능) / `demo`(시연용 가짜 음식점, 실제 상호 아님). 지금은 29곳 전부 `candidate`.

## 현재 수치 (csv 모듈로 직접 센 값)
음식점 29: verify_status 확인됨 19 / 부분확인 10. 메뉴 429: 확인됨 271 / 부분확인 158. 자세한 분포는 `docs/02_restaurant_sources.md`.

## 쓰는 조건
1. 제휴 전에는 **주문 불가 후보**로만 보여 준다. "입점", "제휴", "주문 가능"처럼 보이게 하지 않고, 화면에 "후보(제휴 전)" 표시와 출처를 같이 둔다.
2. 가격·영업시간은 조사 시점(2026-12-04) 값이며 바뀌었을 수 있다고 알린다. 공식 권장가는 매장 실제 가격과 다를 수 있다.
3. 영양·알레르기가 비어 있으면 "정보 없음"으로 표시하고 안전하다고 하지 않는다.
4. 가짜 리뷰·평점을 붙이지 않는다. 시연 주문은 `demo` 음식점에서만 한다.
5. 메뉴·가격·사진을 정식으로 쓰려면 해당 음식점의 사용 허락이 필요하다(`docs/02_merchant_onboarding_plan.md`). 사진은 수집하지 않았다.
6. 네이버 지도·카카오맵은 열지 않았다(결정 D07). 지도 확인은 사람 또는 공식 API 몫이다.
