/* 밥마중 모의 API (연구용 프로토타입, v3)
 * - 결제·주문·배송은 전부 모의 처리다. 네트워크 호출이 없다.
 * - 추천은 규칙 기반(결정적)이다. 무작위를 쓰지 않는다.
 * - 상태는 저장하지 않고 주문 생성 시각(createdAt)과 현재 시각(now = Date.now())의 차이로 계산한다.
 * - 화면 문구·이동 규칙도 여기 순수 함수로 둔다 (screens.md 4-3, 5절). DOM 을 쓰지 않는다.
 * - 브라우저: window.NeulbapAPI / node 테스트: module.exports
 */
"use strict";

/* 메뉴 데이터: data/menus.json 과 같은 내용 (file:// 에서 fetch 가 막혀 내장한다. 테스트가 두 내용을 비교한다) */
const MENUS = [
  {"id": "m01", "name": "들깨미역국 정식", "category": "국·찌개", "price": 8500, "nutritionTags": ["저염", "부드러운음식"], "allergens": [], "available": true, "description": "들깨로 고소하게 끓인 미역국과 반찬 3가지"},
  {"id": "m02", "name": "고등어구이 정식", "category": "생선", "price": 9500, "nutritionTags": ["저염", "고단백"], "allergens": ["고등어"], "available": true, "description": "기름을 줄여 구운 고등어와 반찬 3가지"},
  {"id": "m03", "name": "새우탕 정식", "category": "국·찌개", "price": 9000, "nutritionTags": ["고단백"], "allergens": ["새우"], "available": true, "description": "새우를 넣어 끓인 맑은 탕"},
  {"id": "m04", "name": "전복죽", "category": "죽", "price": 10000, "nutritionTags": ["저염", "부드러운음식"], "allergens": [], "available": true, "description": "곱게 갈아 끓인 전복죽"},
  {"id": "m05", "name": "단호박죽", "category": "죽", "price": 7000, "nutritionTags": ["부드러운음식"], "allergens": ["우유"], "available": true, "description": "단호박을 우유와 함께 끓인 죽"},
  {"id": "m06", "name": "가자미조림 정식", "category": "생선", "price": 9800, "nutritionTags": ["저염", "부드러운음식", "고단백"], "allergens": [], "available": true, "description": "뼈를 발라 부드럽게 조린 가자미"},
  {"id": "m07", "name": "된장찌개 정식", "category": "국·찌개", "price": 8000, "nutritionTags": ["당뇨식"], "allergens": ["대두"], "available": true, "description": "두부와 채소를 넣은 된장찌개"},
  {"id": "m08", "name": "닭가슴살 채소찜", "category": "고기반찬", "price": 9200, "nutritionTags": ["저염", "당뇨식", "고단백"], "allergens": [], "available": true, "description": "닭가슴살과 채소를 쪄서 만든 반찬"},
  {"id": "m09", "name": "소불고기 정식", "category": "고기반찬", "price": 11000, "nutritionTags": ["고단백"], "allergens": ["대두", "밀"], "available": true, "description": "간장 양념 소불고기와 반찬 3가지"},
  {"id": "m10", "name": "새우볶음밥", "category": "밥·면", "price": 8000, "nutritionTags": [], "allergens": ["새우", "달걀"], "available": false, "description": "새우와 달걀을 넣은 볶음밥"},
  {"id": "m11", "name": "잔치국수", "category": "밥·면", "price": 7000, "nutritionTags": ["부드러운음식"], "allergens": ["밀", "달걀"], "available": true, "description": "멸치 국물에 만 부드러운 국수"},
  {"id": "m12", "name": "버섯두부전골", "category": "국·찌개", "price": 9000, "nutritionTags": ["저염", "당뇨식"], "allergens": ["대두"], "available": false, "description": "버섯과 두부를 넣은 전골"}
];

/* v4 데이터 내장 (file:// 에서 fetch 가 막혀 내장한다). 아래 블록은 product/tests/embed_data.py 가
 * data/nutrition.json·health_rules.json·platforms.json·demo_accounts.json·sample_settings.json 에서 다시 만든다.
 * 손으로 고치지 말 것 — run_tests.py 가 파일 값과 같은지 확인한다. */
/* @@DATA-BEGIN */
const NUTRITION = {"_meta": {"version": "v4-draft-2", "date": "2026-11-05", "note": "T46: m05·m10·m11은 농진청 음식영양성분 자료를 옮겨 실은 2차 출처(램프쿡)의 같은 이름 또는 비슷한 음식 값으로 채웠다(각 basis 참고). m12는 여전히 null. 나머지 메뉴: 식약처·농진청 음식 DB는 직접 조회하지 못했고, 공개 자료(USDA FoodData Central 재료값, 국내 학술논문 나트륨 실측)를 합산한 추정치다. 반찬 3가지·기름·양념 설탕은 포함하지 않았다. null은 근거 있는 값을 못 찾은 항목(지어내지 않음). 앱은 null을 '모름'으로 보고 건강 조건 추천에서 제외해야 한다. 자세한 방법은 company/artifacts/research/health_data.md.", "units": {"kcal": "kcal", "sodium_mg": "mg", "sugars_g": "g", "protein_g": "g", "potassium_mg": "mg"}, "disclaimer": "의사·영양사 상담을 대신하지 않아요."}, "menus": {"m01": {"kcal": 265, "sodium_mg": 666, "sugars_g": 0.1, "protein_g": 5.1, "potassium_mg": 63, "confidence": "low", "basis": "추정: 밥 200g(USDA 168930 100g당 130kcal) + 생미역 10g(USDA 170496). 나트륨은 국내 실측 미역국 266.4mg/100g(가정식, Jiang & Lee 2017) x 250g = 666mg. 들깨·참기름·반찬 3가지는 포함하지 않아 열량은 하한값.", "sources": [{"name": "Jiang & Lee, 가정식·급식·외식 고나트륨 한식 대표 음식의 나트륨 함량 분석, J Nutr Health 2017;50(6):655-663", "url": "https://e-jnh.org/DOIx.php?id=10.4163%2Fjnh.2017.50.6.655"}, {"name": "USDA FoodData Central 170496 Seaweed, wakame, raw", "url": "https://fdc.nal.usda.gov/fdc-app.html#/food-details/170496/nutrients"}, {"name": "USDA FoodData Central 168930 Rice, white, medium-grain, cooked", "url": "https://fdc.nal.usda.gov/fdc-app.html#/food-details/168930/nutrients"}]}, "m02": {"kcal": 522, "sodium_mg": 889, "sugars_g": 0, "protein_g": 28.6, "potassium_mg": 459, "confidence": "low", "basis": "추정: 밥 200g + 구운 고등어 100g(USDA 175120 Atlantic mackerel cooked dry heat). 나트륨은 USDA 원재료값(83mg)이 소금간을 반영하지 못해, 가장 가까운 국내 실측 '고등어조림' 가정식 888.5mg을 상한 대용으로 썼다(구이는 이보다 낮을 수 있음). 당류는 양념 없는 구이로 0 가정. 반찬 제외.", "sources": [{"name": "Jiang & Lee 2017 (고등어조림 가정식 888.5mg/1인분)", "url": "https://e-jnh.org/DOIx.php?id=10.4163%2Fjnh.2017.50.6.655"}, {"name": "USDA FoodData Central 175120 Fish, mackerel, Atlantic, cooked, dry heat", "url": "https://fdc.nal.usda.gov/fdc-app.html#/food-details/175120/nutrients"}, {"name": "USDA FoodData Central 168930 Rice, white, medium-grain, cooked", "url": "https://fdc.nal.usda.gov/fdc-app.html#/food-details/168930/nutrients"}]}, "m03": {"kcal": 359, "sodium_mg": 768, "sugars_g": 0, "protein_g": 28.8, "potassium_mg": 317, "confidence": "low", "basis": "추정: 밥 200g + 익힌 새우 100g(USDA 175180). 나트륨은 국내 실측 '국·찌개·탕류' 가정식 평균 767.7mg(Jiang & Lee 2017)을 대용. 채소·국물 재료의 열량 제외(하한). 당류 0 가정(양념 설탕 제외).", "sources": [{"name": "Jiang & Lee 2017 (국·찌개·탕류 가정식 평균 767.7mg)", "url": "https://e-jnh.org/DOIx.php?id=10.4163%2Fjnh.2017.50.6.655"}, {"name": "USDA FoodData Central 175180 Crustaceans, shrimp, cooked", "url": "https://fdc.nal.usda.gov/fdc-app.html#/food-details/175180/nutrients"}, {"name": "USDA FoodData Central 168930 Rice, white, medium-grain, cooked", "url": "https://fdc.nal.usda.gov/fdc-app.html#/food-details/168930/nutrients"}]}, "m04": {"kcal": 250, "sodium_mg": null, "sugars_g": null, "protein_g": 12.7, "potassium_mg": 177, "confidence": "low", "basis": "부분 추정: 전복 50g(USDA 174213, 튀긴 전복 값이라 열량 과대 가능) + 밥 120g 환산. 죽의 간(소금·간장) 나트륨을 입증할 자료를 못 찾아 sodium_mg·sugars_g는 null(T46 재조사에서도 전복죽 항목을 찾지 못함). 식약처/농진청 음식 DB '전복죽' 조회 필요.", "sources": [{"name": "USDA FoodData Central 174213 Mollusks, abalone, cooked, fried", "url": "https://fdc.nal.usda.gov/fdc-app.html#/food-details/174213/nutrients"}, {"name": "USDA FoodData Central 168930 Rice, white, medium-grain, cooked", "url": "https://fdc.nal.usda.gov/fdc-app.html#/food-details/168930/nutrients"}]}, "m05": {"kcal": 443, "sodium_mg": 929, "sugars_g": null, "protein_g": null, "potassium_mg": null, "confidence": "low", "basis": "비슷한 음식 값(T46): '호박죽' 1회 제공량 600g, 열량 442.75kcal, 나트륨 929.2mg(농촌진흥청 음식영양성분 자료를 옮겨 실은 램프쿡 페이지 기준. 단호박죽은 우유가 들어가 값이 다를 수 있음). 같은 사이트 '호박죽(서울)'은 408kcal, 889.19mg. 단백질·당류·칼륨은 해당 페이지에서 확인하지 못해 null. 참고: 식약처 DB '호박, 단호박, 찐것' 100g당 칼륨 435mg은 재료 값이라 죽에 그대로 쓰지 않음.", "sources": [{"name": "램프쿡 호박죽 음식영양성분표 (농촌진흥청 음식 자료 재게재, 2차 출처)", "url": "https://www.lampcook.com/food/food_nutrition_view2.php?idx_no=828"}, {"name": "램프쿡 호박죽(서울) 음식영양성분표 (2차 출처)", "url": "https://www.lampcook.com/food/food_nutrition_view2.php?idx_no=832"}, {"name": "식약처 식품영양성분DB 호박, 단호박, 찐것 (참고)", "url": "https://various.foodsafetykorea.go.kr/nutrient/general/food/detail.do?searchFoodCd=R106-198040049-0000&searchRegionCd=ZZ&searchMonthCd=AVG"}]}, "m06": {"kcal": 363, "sodium_mg": 889, "sugars_g": null, "protein_g": 23.0, "potassium_mg": 294, "confidence": "low", "basis": "추정: 밥 200g + 익힌 가자미류 120g(USDA 174197 flatfish cooked dry heat). 나트륨은 국내 실측 '고등어조림' 가정식 888.5mg을 생선조림 대용(가자미조림 실측값 없음). 조림 양념의 당류는 근거가 없어 null.", "sources": [{"name": "Jiang & Lee 2017 (고등어조림 가정식 888.5mg/1인분)", "url": "https://e-jnh.org/DOIx.php?id=10.4163%2Fjnh.2017.50.6.655"}, {"name": "USDA FoodData Central 174197 Fish, flatfish (flounder and sole), cooked, dry heat", "url": "https://fdc.nal.usda.gov/fdc-app.html#/food-details/174197/nutrients"}, {"name": "USDA FoodData Central 168930 Rice, white, medium-grain, cooked", "url": "https://fdc.nal.usda.gov/fdc-app.html#/food-details/168930/nutrients"}]}, "m07": {"kcal": null, "sodium_mg": 943, "sugars_g": null, "protein_g": null, "potassium_mg": null, "confidence": "medium", "basis": "나트륨만 국내 실측: 된장찌개 가정식 942.9mg/1인분(266.5g), Jiang & Lee 2017. 두부·채소·된장 배합량 자료가 없어 나머지는 null. 밥 포함 여부는 문헌에 없음(찌개만의 값). T46 참고: 램프쿡(농진청 음식 자료 재게재)의 된장찌개 400g 항목은 나트륨 1984~2021mg로 위 값과 크게 달라, 출처 간 불일치가 해소될 때까지 바꾸지 않았다.", "sources": [{"name": "Jiang & Lee 2017 (된장찌개 가정식 942.9mg/1인분)", "url": "https://e-jnh.org/DOIx.php?id=10.4163%2Fjnh.2017.50.6.655"}, {"name": "램프쿡 된장찌개(서울) 400g (불일치 참고, 2차 출처)", "url": "https://www.lampcook.com/food/food_nutrition_view2.php?idx_no=1034"}]}, "m08": {"kcal": 198, "sodium_mg": 89, "sugars_g": 0, "protein_g": 37.2, "potassium_mg": 307, "confidence": "low", "basis": "하한 추정: 익힌 닭가슴살 120g(USDA 171477). 채소찜의 채소·소스·밥은 제외(밥 별도). 나트륨 89mg은 양념 없이 쪘을 때의 값이며 소스를 곁들이면 늘어난다. 조리 사양(소스 별도 제공)을 전제로 한 값.", "sources": [{"name": "USDA FoodData Central 171477 Chicken, breast, meat only, cooked, roasted", "url": "https://fdc.nal.usda.gov/fdc-app.html#/food-details/171477/nutrients"}]}, "m09": {"kcal": 523, "sodium_mg": 499, "sugars_g": null, "protein_g": 39.6, "potassium_mg": 484, "confidence": "low", "basis": "추정: 밥 200g + 구운 소 등심 120g(USDA 169458 top sirloin broiled). 나트륨은 국내 실측 쇠고기불고기(외식) 415.5mg/100g(Jiang & Lee 2017) x 120g = 499mg. 불고기 양념 당류는 근거가 없어 null(램프쿡 소불고기 200g 항목은 당류·나트륨 값을 확인하지 못함).", "sources": [{"name": "Jiang & Lee 2017 (쇠고기불고기 외식 415.5mg/100g)", "url": "https://e-jnh.org/DOIx.php?id=10.4163%2Fjnh.2017.50.6.655"}, {"name": "USDA FoodData Central 169458 Beef, top sirloin, cooked, broiled", "url": "https://fdc.nal.usda.gov/fdc-app.html#/food-details/169458/nutrients"}, {"name": "USDA FoodData Central 168930 Rice, white, medium-grain, cooked", "url": "https://fdc.nal.usda.gov/fdc-app.html#/food-details/168930/nutrients"}]}, "m10": {"kcal": 676, "sodium_mg": 1335, "sugars_g": 0.77, "protein_g": 17.91, "potassium_mg": 268, "confidence": "low", "basis": "T46: '새우볶음밥(경기도)' 1회 제공량 400g: 열량 676kcal, 단백질 17.91g, 당류 0.77g, 나트륨 1335.17mg(농진청 음식 자료 재게재, 램프쿡). 칼륨은 이 항목에 없어 같은 사이트의 국가표준식품성분표 '볶음밥, 새우 볶음밥' 100g당 67mg(식품코드 S0300020009a)을 400g으로 환산한 268mg(계산값). 판매 불가 메뉴.", "sources": [{"name": "램프쿡 새우볶음밥(경기도) 음식영양성분표 (2차 출처)", "url": "http://www.lampcook.com/food/food_nutrition_view2.php?idx_no=165"}, {"name": "램프쿡 국가표준식품성분표 볶음밥, 새우 볶음밥 100g (2차 출처)", "url": "https://www.lampcook.com/food/food_nutrition_view.php?idx_no=2893"}]}, "m11": {"kcal": 599, "sodium_mg": 1683, "sugars_g": 0.71, "protein_g": 21.13, "potassium_mg": null, "confidence": "medium", "basis": "T46: '잔치국수' 1회 제공량 700g: 열량 599.16kcal, 단백질 21.13g, 당류 0.71g, 나트륨 1683.17mg(농진청 음식 자료 재게재, 램프쿡). 같은 사이트 '잔치국수(서울)'은 574kcal, 22.01g, 0.85g, 1875.96mg. 칼륨은 두 항목 모두 확인하지 못해 null. 국물 포함 700g 기준이라 어르신 1인분으로는 많을 수 있음.", "sources": [{"name": "램프쿡 잔치국수 음식영양성분표 (2차 출처)", "url": "https://www.lampcook.com/food/food_nutrition_view2.php?idx_no=540"}, {"name": "램프쿡 잔치국수(서울) 음식영양성분표 (2차 출처)", "url": "https://www.lampcook.com/food/food_nutrition_view2.php?idx_no=544"}]}, "m12": {"kcal": null, "sodium_mg": null, "sugars_g": null, "protein_g": null, "potassium_mg": null, "confidence": "none", "basis": "값 미확보(T46 재조사에서도 공공 출처에서 두부전골 1인분 값을 찾지 못함. 민간 칼로리 사이트 값만 있어 쓰지 않음). 판매 불가(available=false) 메뉴. 식약처 DB '두부전골' 조회 필요.", "sources": [{"name": "공공데이터포털 전국통합식품영양성분정보(음식)표준데이터 (조회 대상)", "url": "https://www.data.go.kr/data/15100070/standard.do"}]}}};
const HEALTH_RULES = {"_meta": {"version": "v4-draft-1", "date": "2026-11-05", "mealsPerDay": 3, "nullPolicy": "메뉴의 해당 영양값이 null이면 '모름'으로 보고 그 조건에서는 추천하지 않는다(완화 금지).", "disclaimer": "의사·영양사 상담을 대신하지 않아요."}, "conditions": [{"id": "hypertension", "label": "혈압이 높아요", "note": "싱겁게 드시도록 골랐어요", "limits": {"sodium_mg": {"max": 667}}, "requireTags": [], "basis": "하루 나트륨 2,000mg 미만(WHO 성인 권고, 소금 5g) / 3끼 = 667mg. 한국인 영양소 섭취기준의 만성질환위험감소섭취량 2,300mg(성인)을 기준으로 하면 767mg이지만 더 엄격한 WHO 값을 택했다.", "sources": [{"name": "WHO, Healthy diet fact sheet (sodium <2 g/day)", "url": "https://www.who.int/news-room/fact-sheets/detail/healthy-diet"}, {"name": "보건복지부·한국영양학회, 2025 한국인 영양소 섭취기준 (참고)", "url": "https://www.kns.or.kr/fileroom/fileroom_view.asp?idx=165&BoardID=Kdr"}, {"name": "대한고혈압학회, 2022 고혈압 진료지침 (소금 섭취 항목 참고, 수치는 본 초안에서 원문 대조 못 함)", "url": "https://openingnow.github.io/guidelines/pdfs/%EB%8C%80%ED%95%9C%EA%B3%A0%ED%98%88%EC%95%95%ED%95%99%ED%9A%8C%20-%202022%20%EA%B3%A0%ED%98%88%EC%95%95%20%EC%A7%84%EB%A3%8C%EC%A7%80%EC%B9%A8_%EA%B5%AD%EB%AC%B8_20221206%EC%88%98%EC%A0%95_%EC%9B%B9%EC%9A%A9_%EC%B5%9C%EC%A2%85.pdf"}]}, {"id": "diabetes", "label": "혈당이 높아요", "note": "단 맛이 적은 음식으로 골랐어요", "limits": {"sugars_g": {"max": 15}}, "requireTags": [], "basis": "WHO 유리당(free sugars) 하루 에너지의 10% 미만. 1끼 약 600kcal(하루 약 1,800~2,000kcal / 3끼) x 10% = 60kcal = 15g. 대한당뇨병학회 2023 지침은 첨가당 최소화를 권고하나 구체 g 수치는 확인하지 못했다. 탄수화물(밥 양)은 nutrition.json에 항목이 없어 반영하지 못했다.", "sources": [{"name": "WHO, Healthy diet fact sheet (free sugars <10% energy)", "url": "https://www.who.int/news-room/fact-sheets/detail/healthy-diet"}, {"name": "대한당뇨병학회, 2023 당뇨병 진료지침 (첨가당 최소화)", "url": "https://openingnow.github.io/guidelines/pdfs/2023%20%EB%8B%B9%EB%87%A8%EB%B3%91%20%EC%A7%84%EB%A3%8C%EC%A7%80%EC%B9%A8_%EC%A0%84%EB%AC%B8_%EC%B5%9C%EC%A2%85.pdf"}, {"name": "J Korean Diabetes 24(3), 2023 (진료지침 해설)", "url": "https://synapse.koreamed.org/upload/synapsexml/0178jkd/pdf/jkd-2023-24-3-120.pdf"}]}, {"id": "kidney", "label": "콩팥이 안 좋아요", "note": "짜지 않고 칼륨이 적은 음식으로 골랐어요", "limits": {"sodium_mg": {"max": 667}, "potassium_mg": {"max": 700}}, "requireTags": [], "basis": "나트륨: 고혈압과 같은 WHO 값 667mg. 칼륨 700mg은 '칼륨을 줄여야 한다'는 일반 지침(서울아산병원 식사요법)에 맞춘 설계 가정(하루 약 2,000mg / 3끼)이며 학회 원문 수치로 확인하지 못했다. 단백질은 환자별 처방이 달라 한도를 넣지 않았다(고단백 메뉴가 나올 수 있어 영양사·신장내과 확인 필요).", "sources": [{"name": "서울아산병원, 만성콩팥병 식사요법 (나트륨·칼륨 줄이기, 수치는 의료진 처방에 따름)", "url": "https://www.amc.seoul.kr/asan/mobile/healthinfo/mealtherapy/mealTherapyDetail.do?mtId=55"}, {"name": "WHO, Healthy diet fact sheet (sodium <2 g/day)", "url": "https://www.who.int/news-room/fact-sheets/detail/healthy-diet"}]}, {"id": "chewing", "label": "씹기가 힘드세요", "note": "부드럽게 드실 수 있는 음식으로 골랐어요", "limits": {}, "requireTags": ["부드러운음식"], "basis": "고령친화식품 KS H 4897은 물성(경도) 단계로 나눈다(잇몸으로 섭취 5x10^4 N/m2 이하 등). 메뉴의 경도는 측정값이 없어 메뉴 태그 '부드러운음식'(조리 사양으로 보장)으로 거른다.", "sources": [{"name": "고령친화식품 KS H 4897 단계 기준을 인용한 논문 (농림축산식품부, 2017 제정)", "url": "https://koreascience.or.kr/article/JAKO202021853969911.pdf"}, {"name": "식품의약품안전처·농림축산식품부 고령친화식품 안내 (한국산업표준 원문은 standard.go.kr 확인 필요)", "url": "https://www.kihasa.re.kr/api/kihasa/file/download?seq=6867"}]}]};
const PLATFORMS = [{"id": "pa", "label": "가 배달앱", "adapter": "adapters/pa.js", "icon": "assets/platforms/pa.svg", "note": "연습용 모의 배달앱"}, {"id": "pb", "label": "나 배달앱", "adapter": "adapters/pb.js", "icon": "assets/platforms/pb.svg", "note": "연습용 모의 배달앱"}, {"id": "pc", "label": "다 배달앱", "adapter": "adapters/pc.js", "icon": "assets/platforms/pc.svg", "note": "연습용 모의 배달앱"}];
const DEMO_ACCOUNTS = {"guardian": {"id": "demo", "password": "demo1234", "name": "이정민"}, "parent": {"familyCode": "246810", "name": "김순자"}};
const SAMPLE_SETTINGS = {"parentName": "어머니", "address": "대전시 한빛구 행복로 12", "payment": "가상 카드 A", "preferredCategories": ["생선", "국·찌개"], "allergies": ["새우"], "requiredTags": ["저염"], "preferredTags": ["부드러운음식"], "updatedAt": 1761271200000};
/* @@DATA-END */

/* 상태 단계 시각(초). 이 상수 하나만 고치면 단계 경계가 바뀐다. 순서: 접수, 조리중, 배달중, 도착 */
/* 시연용 단계 시각(초): 접수→조리중→배달중→도착을 같은 짧은 간격으로 (CEO 지시 2026-10-26, 이전 값 [0, 20, 60, 120]) */
const STATUS_TIMES_SEC = [0, 10, 20, 30];
const STATUS_KEYS = ["received", "cooking", "delivering", "arrived"];
const STATUS_LABELS = { received: "접수", cooking: "조리중", delivering: "배달중", arrived: "도착", cancelled: "취소됨" };
/* 상태 이름 옆 쉬운 설명 한 줄 (screens.md 6절, U7) */
const STATUS_DESC = {
  received: "가게에서 주문을 받았어요",
  cooking: "가게에서 음식을 만들고 있어요",
  delivering: "배달하는 분이 음식을 가지고 가고 있어요",
  arrived: "음식이 문 앞에 도착했어요",
  cancelled: "주문을 취소했어요. 돈은 나가지 않아요"
};
const STATUS_LINE = {
  received: "지금은 접수 단계예요",
  cooking: "지금은 조리중 단계예요",
  delivering: "지금은 배달중 단계예요",
  arrived: "지금은 도착 단계예요",
  cancelled: "지금은 취소된 상태예요"
};
const BANNER_TEXT = {
  received: "주문이 접수됐어요. 가게에서 주문을 받았어요",
  cooking: "조리를 시작했어요. 가게에서 음식을 만들고 있어요",
  delivering: "배달을 시작했어요. 음식이 가고 있어요",
  arrived: "음식이 도착했어요. 문 앞에 있어요",
  cancelled: "주문이 취소됐어요"
};

const CATEGORY_ORDER = ["국·찌개", "생선", "죽", "고기반찬", "밥·면"];
/* 화면 표시용 이름 (데이터 값은 그대로 둔다, U7) */
const CATEGORY_LABEL = { "국·찌개": "국과 찌개", "밥·면": "밥과 국수" };
const TAG_LABEL = { "부드러운음식": "부드러운 음식" };
const PAYMENT_LABEL = { "가상 카드 A": "등록한 첫째 카드", "가상 카드 B": "등록한 둘째 카드" }; // (T50 D-05, U7) 쉬운 말
const MAX_CARDS = 3;      // 어르신 첫 화면·보호자 대리 주문 카드
const MAX_MORE = 6;       // "다른 메뉴" 화면 카드 (헌장 v3-2)

const KEY_PREFIX = "neulbab_";
const KEYS = { settings: KEY_PREFIX + "settings", orders: KEY_PREFIX + "orders",
  session: KEY_PREFIX + "session", accounts: KEY_PREFIX + "accounts", families: KEY_PREFIX + "families",
  family: KEY_PREFIX + "family", variant: KEY_PREFIX + "variant" };
/* "처음 상태로 되돌리기"가 지우지 않는 키 (로그인·가입 계정·디자인 변형은 남긴다) */
const RESET_KEEP = [KEY_PREFIX + "session", KEY_PREFIX + "accounts", KEY_PREFIX + "variant", KEY_PREFIX + "families", KEY_PREFIX + "family"];
const RECENT_MS = 3 * 24 * 3600 * 1000; // 최근 주문 회피 기간: 3일
const PAYMENTS = ["가상 카드 A", "가상 카드 B"];
const TAG_LIST = ["저염", "당뇨식", "부드러운음식", "고단백"];
const GUARDIAN_TITLES = ["자녀분", "따님", "아드님", "보호자"];
const DEFAULT_GUARDIAN_TITLE = "자녀분";   // (T50 D-03) 호칭을 고르지 않았으면 성별을 짐작하지 않는 중립 호칭
const ORDERED_BY = ["parent", "guardian"];

const TEXT = {
  noSettings: "아직 자녀분이 설정을 하지 않았어요. 자녀분께 밥마중 설정을 부탁해 주세요",
  noMenu: "지금 드실 수 있는 메뉴가 없어요. 자녀분께 말씀해 주세요",
  noMoreMenu: "지금 더 보여 드릴 메뉴가 없어요. 뒤로 버튼을 눌러 주세요",
  healthOnly: "건강을 생각해서 고른 메뉴만 보여 드려요",            // (T50 D-04) 건강 조건 때문에 다른 메뉴가 없을 때
  onlyThese: "지금 고르실 수 있는 메뉴는 여기 있는 것뿐이에요",    // (T50 D-04) 그 밖의 이유로 다른 메뉴가 없을 때
  noGuardianMenu: "조건에 맞는 메뉴가 없어요. 설정 바꾸기 버튼을 눌러 조건을 확인해 주세요",
  errAddress: "받는 주소를 써 주세요. 지어낸 주소여도 괜찮아요",
  errPayment: "결제할 카드를 하나 골라 주세요",
  errSave: "저장하지 못했어요. 저장하기 버튼을 한 번 더 눌러 주세요",
  errOrder: "주문을 저장하지 못했어요. 주문하기 버튼을 한 번 더 눌러 주세요",
  noOrder: "아직 주문이 없어요. 부모님이 메뉴를 고르시면 여기에 보여요",
  cancelledParent: "돈은 나가지 않았어요",
  cancelledChild: "부모님이 주문을 취소하셨어요",
  guardianBlocked: "지금 음식이 오고 있어요. 도착하면 다시 대신 주문할 수 있어요",
  payParent: "자녀분 카드로 결제돼요"
};

/* ---------- 순수 함수: 추천 ---------- */
function tagsOf(menu) { return menu.nutritionTags || menu.nutrition_tags || []; }
function prefCategories(s) { return (s && (s.preferredCategories || s.categories)) || []; }
function isCancelled(order) { return !!(order && (order.cancelled || order.cancelledAt)); }

function passesFilter(menu, settings) {
  if (menu.available === false) return false;
  const allergies = (settings && settings.allergies) || [];
  if ((menu.allergens || []).some(function (a) { return allergies.indexOf(a) >= 0; })) return false;
  const tags = tagsOf(menu);
  if (!((settings && settings.requiredTags) || []).every(function (t) { return tags.indexOf(t) >= 0; })) return false;
  /* (v4 H) 건강 하드 필터: 고른 조건의 limits·requireTags 를 절대 넘지 않는다. 값이 없으면(null) 제외 */
  return meetsHealth(menu, healthConditionsOf(settings));
}

/* ---------- 순수 함수: 건강 맞춤 (v4 H, screens.md 10-3) ---------- */
const NUTRI_KEYS = ["kcal", "sodium_mg", "sugars_g", "protein_g", "potassium_mg"];
const NUTRI_LABEL = { kcal: "열량", sodium_mg: "나트륨", sugars_g: "당류", protein_g: "단백질", potassium_mg: "칼륨" };
const HEALTH_RESULT_TEXT = { ok: "기준에 맞아요", over: "기준보다 많아요", unknown: "정보가 없어서 빼 두었어요" };
const HEALTH_DISCLAIMER = "의사·영양사 상담을 대신하지 않아요";

function healthConditionsOf(settings) {
  const c = settings && settings.healthConditions;
  return Array.isArray(c) ? c : [];
}
function conditionById(id, rules) {
  return ((rules || HEALTH_RULES).conditions || []).find(function (c) { return c.id === id; }) || null;
}

/* 메뉴 하나가 고른 조건을 지키는지 항목별로. 모르는 조건 id 는 기준이 없으므로 항목을 만들지 않는다 */
function healthCheck(menu, conditionIds, rules, nutrition) {
  const R = rules || HEALTH_RULES;
  const N = (nutrition || NUTRITION).menus || {};
  const entry = N[menu.id] || {};
  const tags = tagsOf(menu);
  const items = [];
  (conditionIds || []).forEach(function (cid) {
    const c = conditionById(cid, R);
    if (!c) return;
    Object.keys(c.limits || {}).forEach(function (key) {
      const lim = c.limits[key];
      const v = entry[key];
      let result = "ok";
      if (v === null || v === undefined || typeof v !== "number") result = "unknown";
      else if ((typeof lim.max === "number" && v > lim.max) || (typeof lim.min === "number" && v < lim.min)) result = "over";
      items.push({ conditionId: cid, key: key, value: (v === undefined ? null : v), limit: lim, result: result });
    });
    (c.requireTags || []).forEach(function (t) {
      items.push({ conditionId: cid, key: t, value: tags.indexOf(t) >= 0 ? t : null, limit: t,
        result: tags.indexOf(t) >= 0 ? "ok" : "missingTag" });
    });
  });
  return { ok: items.every(function (it) { return it.result === "ok"; }), items: items };
}
function meetsHealth(menu, conditionIds, rules, nutrition) {
  if (!conditionIds || !conditionIds.length) return true;
  return healthCheck(menu, conditionIds, rules, nutrition).ok;
}

/* 어르신 첫 화면 안내 한 줄 (조건 0개 → "") */
function healthNoteText(settings, rules) {
  const ids = healthConditionsOf(settings).filter(function (id) { return !!conditionById(id, rules); });
  if (!ids.length) return "";
  if (ids.length === 1) return conditionById(ids[0], rules).note;
  return "건강을 생각해서 골랐어요";
}

function nutriText(key, v) {
  if (v === null || v === undefined || typeof v !== "number") return "모름";
  if (key === "kcal") return Math.round(v) + "kcal";
  if (/_mg$/.test(key)) return Math.round(v) + "mg";
  return (Math.round(v * 10) / 10).toFixed(1) + "g";
}
function nutritionRows(menuId, nutrition) {
  const e = ((nutrition || NUTRITION).menus || {})[menuId] || {};
  return NUTRI_KEYS.map(function (k) { return { key: k, label: NUTRI_LABEL[k], text: nutriText(k, e[k]) }; });
}

/* 조건마다 결과 한 줄: "혈압이 높아요: 기준에 맞아요" (첫 번째로 걸린 항목 기준) */
function healthResultLines(menu, conditionIds, rules, nutrition) {
  const chk = healthCheck(menu, conditionIds, rules, nutrition);
  return (conditionIds || []).filter(function (id) { return !!conditionById(id, rules); }).map(function (cid) {
    const c = conditionById(cid, rules);
    const mine = chk.items.filter(function (it) { return it.conditionId === cid; });
    const bad = mine.find(function (it) { return it.result === "over"; }) ||
      mine.find(function (it) { return it.result === "unknown"; }) ||
      mine.find(function (it) { return it.result === "missingTag"; });
    const result = bad ? bad.result : "ok";
    const text = result === "missingTag" ? tagLabel(bad.key) + subjParticle(tagLabel(bad.key)) + " 아니라서 빼 두었어요"
      : HEALTH_RESULT_TEXT[result];
    return { conditionId: cid, label: c.label, result: result, text: c.label + ": " + text };
  });
}

/* CH-5 메뉴 영양 정보: 판매 중인 메뉴 전부 (menus.json 순서) */
function nutritionItems(settings, menus) {
  const ids = healthConditionsOf(settings);
  return (menus || MENUS).filter(function (m) { return m.available !== false; }).map(function (m) {
    const e = (NUTRITION.menus || {})[m.id] || {};
    return { id: m.id, name: m.name, pic: menuPic(m.id), rows: nutritionRows(m.id),
      results: healthResultLines(m, ids), basis: e.basis || "", sources: (e.sources || []).slice() };
  });
}

/* ---------- 순수 함수: 플랫폼 어댑터 (v4 P, screens.md 10-3·10-4) ---------- */
let ADAPTERS = {};
try { if (typeof window !== "undefined" && window.NeulbabAdapters) ADAPTERS = window.NeulbabAdapters; } catch (e) { /* 없음 */ }
function registerAdapter(adapter) { ADAPTERS[adapter.id] = adapter; return adapter; }
function getPlatform(settings) {
  const id = settings && settings.platform;
  return PLATFORMS.find(function (p) { return p.id === id; }) || PLATFORMS[0];
}
function platformById(id) { return PLATFORMS.find(function (p) { return p.id === id; }) || null; }
function getAdapter(platformId) {
  let a = ADAPTERS[platformId];
  try { if (!a && typeof window !== "undefined" && window.NeulbabAdapters) a = window.NeulbabAdapters[platformId]; } catch (e) { a = null; }
  if (!a) throw new Error("등록된 어댑터가 없어요: " + platformId);
  return a;
}
function platformText(order) {
  const p = order && order.platform ? platformById(order.platform) : null;
  if (!p) return "주문한 배달앱 정보가 없어요";
  return p.label + dirParticle(p.label) + " 주문했어요";
}
function platformPic(id) { return "assets/platforms/" + id + ".svg"; }

/* ---------- 순수 함수: 디자인 A/B (v4 AB, screens.md 10-3·10-8) ---------- */
function variantFromSearch(search) {
  const m = /[?&]variant=([^&#]*)/.exec(String(search || ""));
  if (!m) return null;
  return (m[1] === "a" || m[1] === "b") ? m[1] : null;
}
function getVariant() {
  try { return store && store.getItem(KEYS.variant) === "b" ? "b" : "a"; } catch (e) { return "a"; }
}
const MAX_CANDIDATES = 9;
/* B안 순서: 추천 3개 다음에 "다른 메뉴" (A안과 고를 수 있는 메뉴 집합이 같다, U9) */
function candidateList(menus, settings, orders, now) {
  return recommend(menus, settings, orders, now).concat(moreMenus(menus, settings, orders, now)).slice(0, MAX_CANDIDATES);
}
function positionText(i, n) { return "메뉴 " + n + "개 중 " + (i + 1) + "번째예요"; }

function orderCategory(order) {
  if (order.category) return order.category;
  const m = MENUS.find(function (x) { return x.id === order.menuId; });
  return m ? m.category : null;
}

/* 최근 3일(정확히 72시간 전 포함) 안의, 취소되지 않은 주문 (주문자와 관계없음) */
function recentOrders(orders, now) {
  return (orders || []).filter(function (o) { return !isCancelled(o) && now - o.createdAt <= RECENT_MS; });
}

function scoreMenu(menu, settings, orders, now) {
  let score = 0;
  if (prefCategories(settings).indexOf(menu.category) >= 0) score += 3;
  const required = (settings && settings.requiredTags) || [];
  const preferred = (settings && settings.preferredTags) || [];
  tagsOf(menu).forEach(function (t) {
    if (preferred.indexOf(t) >= 0 && required.indexOf(t) < 0) score += 1;
  });
  const recent = recentOrders(orders, now);
  if (recent.some(function (o) { return o.menuId === menu.id; })) score -= 5;
  if (recent.some(function (o) { return orderCategory(o) === menu.category; })) score -= 1;
  return score;
}

/* 필터 → 점수 내림차순 → 가격 오름차순 → id 오름차순. 필터는 절대 완화하지 않는다 */
function rankMenus(menus, settings, orders, now) {
  return menus
    .filter(function (m) { return passesFilter(m, settings); })
    .map(function (m) { return { menu: m, score: scoreMenu(m, settings, orders, now) }; })
    .sort(function (a, b) {
      if (b.score !== a.score) return b.score - a.score;
      if (a.menu.price !== b.menu.price) return a.menu.price - b.menu.price;
      return a.menu.id < b.menu.id ? -1 : (a.menu.id > b.menu.id ? 1 : 0);
    })
    .map(function (x) { return x.menu; });
}

function recommend(menus, settings, orders, now) {
  if (!settings) return [];
  return rankMenus(menus, settings, orders, now).slice(0, MAX_CARDS);
}

/* "다른 메뉴" (v3 U1): 같은 필터·점수·정렬에서 recommend 결과를 뺀 나머지, 최대 6개. 필터는 완화하지 않는다 */
function moreMenus(menus, settings, orders, now) {
  if (!settings) return [];
  const ranked = rankMenus(menus, settings, orders, now);
  const shown = ranked.slice(0, MAX_CARDS).map(function (m) { return m.id; });
  return ranked.filter(function (m) { return shown.indexOf(m.id) < 0; }).slice(0, MAX_MORE);
}

/* 화면 표시용 이름 */
function categoryLabel(category) { return CATEGORY_LABEL[category] || category; }
function tagLabel(tag) { return TAG_LABEL[tag] || tag; }
function paymentLabel(value) { return PAYMENT_LABEL[value] || value; }
function statusLine(status) { return STATUS_LINE[status] || ""; }

/* 추천 이유 한 줄 (건강 효과 문구 금지) */
function reasonFor(menu, settings) {
  const tags = tagsOf(menu);
  if (prefCategories(settings).indexOf(menu.category) >= 0) return "좋아하시는 " + categoryLabel(menu.category) + " 음식이에요";
  if (tags.indexOf("저염") >= 0) return "싱겁게 만든 음식이에요";
  if (tags.indexOf("부드러운음식") >= 0) return "부드러워서 드시기 편해요";
  return "자녀분이 고른 조건에 맞아요";
}

/* ---------- 순수 함수: 상태 ---------- */
function getStatus(order, now, times) {
  if (!order) return null;
  if (isCancelled(order)) return "cancelled";
  const t = times || STATUS_TIMES_SEC;
  const e = (now - order.createdAt) / 1000;
  let status = STATUS_KEYS[0];
  for (let i = 0; i < STATUS_KEYS.length; i++) if (e >= t[i]) status = STATUS_KEYS[i];
  return status;
}

function canCancel(order, now) { return getStatus(order, now) === "received"; }
function isActive(order) { return !!order && !isCancelled(order) && !order.acknowledgedAt; }
function orderedByOf(order) { return order && order.orderedBy === "guardian" ? "guardian" : "parent"; }

/* 보호자가 새로 대신 주문할 수 있는가: 주문 없음·최근 주문 취소·도착·확인됨 → true */
function canGuardianOrder(orders, now) {
  const last = (orders || [])[(orders || []).length - 1];
  if (!last || isCancelled(last) || last.acknowledgedAt) return true;
  return getStatus(last, now) === "arrived";
}

function bannerText(status) { return BANNER_TEXT[status] || ""; }

/* 타임라인 4칸: 지난 단계 "끝", 현재 단계 "지금" (색만으로 구분하지 않음) */
function stepsView(status) {
  const idx = STATUS_KEYS.indexOf(status);
  if (idx < 0) return [];
  return STATUS_KEYS.map(function (k, i) {
    const state = i < idx ? "done" : (i === idx ? "current" : "todo");
    return { key: k, label: STATUS_LABELS[k], state: state, mark: state === "done" ? "끝" : (state === "current" ? "지금" : "") };
  });
}

/* ---------- 순수 함수: 호칭·조사·시간 문구 ---------- */
function lastHangul(word) {
  const s = String(word || "").trim();
  const c = s.charCodeAt(s.length - 1);
  return (c >= 0xAC00 && c <= 0xD7A3) ? c - 0xAC00 : -1;
}
function hasBatchim(word) { const h = lastHangul(word); return h < 0 ? null : (h % 28) !== 0; }
function objParticle(word) { const b = hasBatchim(word); return b === null ? "을(를)" : (b ? "을" : "를"); }
function subjParticle(word) { const b = hasBatchim(word); return b === null ? "이(가)" : (b ? "이" : "가"); }
function dirParticle(word) {
  const h = lastHangul(word);
  if (h < 0) return "(으)로";
  const jong = h % 28;
  return (jong === 0 || jong === 8) ? "로" : "으로"; // 받침 없음·ㄹ받침 → 로
}

function parentHonorific(settings) {
  if (!settings) return "부모님";
  const name = String(settings.parentName || "").trim();
  const map = { "어머니": "어머님", "아버지": "아버님", "할머니": "할머님", "할아버지": "할아버님" };
  if (!name) return "부모님";
  if (map[name]) return map[name];
  return /님$/.test(name) ? name : name + "님";
}
function guardianTitle(settings) {
  return (settings && GUARDIAN_TITLES.indexOf(settings.guardianTitle) >= 0) ? settings.guardianTitle : DEFAULT_GUARDIAN_TITLE;
}

function mealWord(ts) {
  const h = new Date(ts).getHours();
  if (h >= 5 && h < 10) return "아침";   // 5~9시
  if (h >= 10 && h < 15) return "점심";  // 10~14시
  if (h >= 15 && h < 21) return "저녁";  // 15~20시
  return "식사";
}

/* 도착 예정 시각: "오후 12시 5분" (0분이면 "오후 12시") */
function etaText(order) {
  return formatTime(order.createdAt + STATUS_TIMES_SEC[STATUS_TIMES_SEC.length - 1] * 1000);
}

/* 누가 주문했는지. side: 보는 화면 ("guardian" = 보호자 화면, "parent" = 어르신 화면) */
function orderedByText(order, settings, side) {
  const who = orderedByOf(order);
  if (side === "guardian") {
    if (who === "guardian") return "내가 대신 주문했어요";
    const p = parentHonorific(settings);
    return p + subjParticle(p) + " " + order.menuName + objParticle(order.menuName) + " 주문하셨어요";
  }
  if (who === "parent") return "직접 주문하셨어요";
  const g = guardianTitle(settings);
  return g + subjParticle(g) + " 주문했어요";
}

function proxyNoticeText(order, settings) {
  const g = guardianTitle(settings);
  const meal = mealWord(order.createdAt);
  return g + subjParticle(g) + " " + meal + dirParticle(meal) + " " + order.menuName + objParticle(order.menuName) +
    " 주문했어요. " + etaText(order) + "쯤 도착해요";
}

function validateSettings(s) {
  const errors = {};
  if (!s || !String(s.address || "").trim()) errors.address = TEXT.errAddress;
  if (!s || PAYMENTS.indexOf(s.payment) < 0) errors.payment = TEXT.errPayment;
  return errors;
}

function parentStartScreen(settings, orders) {
  if (!settings) return "pa-1";
  const last = (orders || [])[(orders || []).length - 1];
  return isActive(last) ? "pa-3" : "pa-1";
}
function childStartScreen(settings) { return settings ? "ch-2" : "ch-1"; }

/* ---------- 화면 이동 표 (screens.md 5절). 모든 화면의 home 은 index.html ---------- */
const NAV = {
  "pa-1": { card: "pa-2", more: "pa-m" },
  "pa-m": { back: "pa-1", card: "pa-2" },
  "pa-2": { order: "pa-3" },
  "pa-3": { ack: "pa-1", restart: "pa-1" },
  "ch-1": { back: "ch-2", save: "ch-2" },
  "ch-2": { start: "ch-3", edit: "ch-1" },
  "ch-3": { back: "ch-2", card: "ch-4" },
  "ch-4": { back: "ch-3", order: "ch-2" },
  "ch-5": { back: "ch-2" },
  "ch-h": {}, "ch-n": {}, "ch-my": { settings: "ch-1" }
};
NAV["ch-2"].nutrition = "ch-5";
/* variant "b": PA-M 은 한 장씩 넘긴다. more → 다음 메뉴(pa-m), back → 앞 메뉴(pa-m), 첫 번째 이전이면 pa-1.
 * B안에서 from 은 지금 보는 후보 번호 i (PA-M 은 i ≥ 1) */
function navTarget(screen, action, from, variant) {
  if (!NAV[screen]) return null;
  if (action === "home") return "index.html";
  if (variant === "b" && screen === "pa-m") {
    if (action === "more" || action === "card") return action === "more" ? "pa-m" : "pa-2";
    if (action === "back") return (typeof from === "number" && from <= 1) ? "pa-1" : "pa-m";
  }
  if (screen === "pa-2" && action === "back") return (from === "pa-m") ? "pa-m" : "pa-1";
  return NAV[screen][action] || null;
}

function formatPrice(n) { return String(n).replace(/\B(?=(\d{3})+(?!\d))/g, ",") + "원"; }
/* "오후 12시 3분" (0분이면 "오후 12시") */
function formatTime(ts) {
  const d = new Date(ts);
  const h = d.getHours();
  const m = d.getMinutes();
  return (h < 12 ? "오전 " : "오후 ") + (h % 12 || 12) + "시" + (m ? " " + m + "분" : "");
}
function menuPic(id) { return "assets/menus/" + id + ".svg"; }
function statusPic(status) { return "assets/status/" + status + ".svg"; }

/* ---------- 순수 함수: 화면 모델 (DOM 없이 테스트 가능) ---------- */
function cardView(m) { return { id: m.id, name: m.name, priceText: formatPrice(m.price), pic: menuPic(m.id) }; }
/* "다른 메뉴" 카드: 종류 라벨을 더한다 (카테고리는 라벨로만, U1) */
function moreCardView(m) {
  const c = cardView(m);
  c.categoryText = categoryLabel(m.category);
  return c;
}

function pa1View(settings, orders, now, menus) {
  const title = "오늘 뭐 드실래요?";
  if (!settings) return { title: title, empty: TEXT.noSettings, cards: [], showMore: false };
  const list = recommend(menus || MENUS, settings, orders, now);
  const more = moreMenus(menus || MENUS, settings, orders, now);
  const note = list.length ? healthNoteText(settings) : "";   // (v4 H) 카드가 있을 때만 안내
  const showMore = list.length > 0 && more.length > 0;
  return { title: title, empty: list.length ? null : TEXT.noMenu, cards: list.map(cardView),
    showMore: showMore,
    healthNote: note,
    healthDisclaimer: note ? HEALTH_DISCLAIMER : "",       // (T50 D-02) 어르신 첫 화면, 건강 안내 아래
    // (T50 D-04) "다른 메뉴 보기"가 없을 때 이유 한 줄. 걸러내기는 그대로(완화 없음)
    moreNote: (list.length && !showMore) ? (note ? TEXT.healthOnly : TEXT.onlyThese) : "" };
}

/* (v4 AB) B안 PA-1·PA-M: 후보 목록에서 i 번째 한 장 */
function bCardView(settings, orders, now, i, menus) {
  const title = i === 0 ? "오늘 이 메뉴 어떠세요?" : "이 메뉴는 어떠세요?";
  if (!settings) return { title: title, empty: TEXT.noSettings, card: null, n: 0, i: 0, healthNote: "" };
  const list = candidateList(menus || MENUS, settings, orders, now);
  if (!list.length) return { title: title, empty: TEXT.noMenu, card: null, n: 0, i: 0, healthNote: "" };
  const k = Math.max(0, Math.min(i, list.length - 1));
  return { title: k === 0 ? "오늘 이 메뉴 어떠세요?" : "이 메뉴는 어떠세요?", empty: null, card: cardView(list[k]),
    n: list.length, i: k, position: positionText(k, list.length), isLast: k === list.length - 1,
    lastText: "이게 마지막 메뉴예요. 뒤로 버튼을 누르면 앞의 메뉴를 다시 볼 수 있어요",
    healthNote: k === 0 ? healthNoteText(settings) : "",
    healthDisclaimer: (k === 0 && healthNoteText(settings)) ? HEALTH_DISCLAIMER : "" };   // (T50 D-02)
}

/* PA-M "다른 메뉴": 메뉴 카드 최대 6개를 바로 보여 준다 */
function pamView(settings, orders, now, menus) {
  const list = moreMenus(menus || MENUS, settings, orders, now);
  return { title: "이런 메뉴도 있어요", empty: list.length ? null : TEXT.noMoreMenu, cards: list.map(moreCardView) };
}

/* PA-2 확인 화면 (U8): 그림·메뉴명·가격·결제 한 줄만 */
function pa2View(menu) {
  return { title: "이대로 주문할까요?", pic: menuPic(menu.id), menuName: menu.name, priceText: formatPrice(menu.price),
    payment: TEXT.payParent };
}

/* CH-4 대리 주문 확인 */
function ch4View(menu, settings) {
  const honor = parentHonorific(settings);
  return {
    title: honor + "께 이대로 주문할까요?",
    pic: menuPic(menu.id),
    menuName: menu.name,
    priceText: formatPrice(menu.price),
    detail: [{ label: "받는 곳", value: settings.address }, { label: "결제할 카드", value: paymentLabel(settings.payment) }],
    reason: reasonFor(menu, settings),
    guide: "주문하면 " + honor + " 화면에 큰 글씨로 알려 드려요"
  };
}

/* PA-3: 상태별로 보이는 버튼은 최대 1개 (취소 확인 질문 중에는 2개) */
function pa3View(order, now, confirming, settings) {
  const status = getStatus(order, now);
  const who = orderedByOf(order);
  const v = {
    status: status,
    title: "주문했어요",
    pic: menuPic(order.menuId),
    menuName: order.menuName,
    priceText: formatPrice(order.price),
    orderedBy: who,
    orderedByText: orderedByText(order, settings, "parent"),
    proxyNotice: (who === "guardian" && status !== "cancelled") ? proxyNoticeText(order, settings) : null,
    statusLabel: STATUS_LABELS[status],
    statusText: statusLine(status),
    statusDesc: status === "cancelled" ? null : STATUS_DESC[status], // 취소되면 cancelled-note 가 대신 말한다
    steps: stepsView(status),
    arrival: status === "arrived",
    message: null,
    buttons: []
  };
  if (status === "received" && confirming) {
    v.message = "confirm";
    v.buttons = [
      { testid: "btn-cancel-yes", label: "네, 취소해요", cls: "btn-danger", action: "cancelYes" },
      { testid: "btn-cancel-no", label: "아니요", cls: "btn-secondary", action: "cancelNo" }
    ];
  } else if (status === "received") {
    v.buttons = [{ testid: "btn-cancel", label: "주문 취소하기", cls: "btn-danger", action: "cancel" }];
  } else if (status === "cooking" || status === "delivering") {
    v.message = "unavailable";
  } else if (status === "arrived") {
    v.buttons = [{ testid: "btn-ack", label: "확인했어요", cls: "btn-primary", action: "ack" }];
  } else if (status === "cancelled") {
    v.title = "주문을 취소했어요";
    v.message = "cancelled";
    v.buttons = [{ testid: "btn-restart", label: "메뉴 다시 고르기", cls: "btn-primary", action: "restart" }];
  }
  return v;
}

/* CH-2: 최근 주문 1건의 상태와 주문자 */
function childView(order, now, settings) {
  if (!order) return { empty: TEXT.noOrder, status: null, steps: [], statusText: "", statusDesc: "", orderedBy: null, orderLines: [] };
  const status = getStatus(order, now);
  return {
    empty: null,
    status: status,
    pic: menuPic(order.menuId),
    orderLines: [order.menuName, formatPrice(order.price), formatTime(order.createdAt) + "에 주문했어요"],
    orderedBy: orderedByOf(order),
    orderedByText: orderedByText(order, settings, "guardian"),
    steps: stepsView(status),
    statusLabel: STATUS_LABELS[status],
    statusText: statusLine(status),
    statusDesc: status === "cancelled" ? TEXT.cancelledChild : STATUS_DESC[status]
  };
}

/* CH-2 받는 곳·결제한 카드 (U8: 어르신 확인 화면에서 옮긴 정보) */
function ch2DetailView(order, settings) {
  const src = order || settings || {};
  return [{ label: "받는 곳", value: src.address || "" }, { label: "결제한 카드", value: paymentLabel(src.payment) }];
}

/* ---------- 저장소 (localStorage 또는 테스트용 가짜 저장소) ---------- */
let store = null;
try { if (typeof localStorage !== "undefined") store = localStorage; } catch (e) { store = null; }
function setStorage(s) { store = s; }

function readJSON(key, fallback) {
  try {
    const raw = store.getItem(key);
    return raw ? JSON.parse(raw) : fallback;
  } catch (e) { return fallback; }
}
function writeJSON(key, value) { store.setItem(key, JSON.stringify(value)); } // 실패하면 예외를 던진다 (화면이 오류 문구 표시)

function loadSettings() { return readJSON(KEYS.settings, null); }
function saveSettings(s, now) {
  const errors = validateSettings(s);
  if (Object.keys(errors).length) return { ok: false, errors: errors };
  const saved = {
    parentName: String(s.parentName || "").trim() || "어머니",
    guardianTitle: GUARDIAN_TITLES.indexOf(s.guardianTitle) >= 0 ? s.guardianTitle : DEFAULT_GUARDIAN_TITLE,
    address: String(s.address).trim(),
    payment: s.payment,
    preferredCategories: (s.preferredCategories || []).slice(),
    allergies: (s.allergies || []).slice(),
    requiredTags: (s.requiredTags || []).slice(),
    preferredTags: (s.preferredTags || []).slice(),
    healthConditions: (s.healthConditions || []).filter(function (id) { return !!conditionById(id); }),
    platform: getPlatform(s).id,
    familyCode: s.familyCode || currentFamily(),
    updatedAt: now
  };
  writeJSON(KEYS.settings, saved);
  return { ok: true, settings: saved, errors: {} };
}

function loadOrders() { const o = readJSON(KEYS.orders, []); return Array.isArray(o) ? o : []; }
function getLatestOrder() { const o = loadOrders(); return o.length ? o[o.length - 1] : null; }
function getActiveOrder() { const last = getLatestOrder(); return isActive(last) ? last : null; }

/* 모의 주문 생성: 실제 결제·전송 없음. orderedBy 는 "parent" 또는 "guardian" 만.
 * (v4 P) 설정의 플랫폼 어댑터로 주문을 넣고 돌려받은 주문번호를 남긴다. 어댑터가 실패하면 저장하지 않는다 */
function createOrder(menu, settings, now, orderedBy) {
  if (ORDERED_BY.indexOf(orderedBy) < 0) throw new Error("orderedBy 는 parent 또는 guardian 이어야 해요: " + orderedBy);
  const platform = getPlatform(settings).id;
  const placed = getAdapter(platform).createOrder({ menuId: menu.id, price: menu.price, createdAt: now });
  const orders = loadOrders();
  const order = {
    id: "o" + now,
    menuId: menu.id,
    menuName: menu.name,
    category: menu.category,
    price: menu.price,
    address: settings ? settings.address : "",
    payment: settings ? settings.payment : "",
    orderedBy: orderedBy,
    platform: platform,
    platformOrderId: String(placed.platformOrderId),
    createdAt: now,
    cancelled: false,
    cancelledAt: null,
    acknowledgedAt: null
  };
  orders.push(order);
  writeJSON(KEYS.orders, orders);
  return order;
}

/* 최근 주문이 '접수'일 때만 취소. 시각을 다시 확인하므로 버튼이 남아 있어도 조리중 이후엔 실패 */
function cancelOrder(now) {
  const orders = loadOrders();
  const last = orders[orders.length - 1];
  if (!last || !canCancel(last, now)) return false;
  if (last.platform) { // (v4 P) 플랫폼 어댑터도 취소를 받아 줘야 취소된다
    let ok = false;
    try { ok = getAdapter(last.platform).cancelOrder(last, now, STATUS_TIMES_SEC).ok === true; } catch (e) { ok = false; }
    if (!ok) return false;
  }
  last.cancelled = true;
  last.cancelledAt = now;
  writeJSON(KEYS.orders, orders);
  return true;
}

function acknowledgeOrder(now) {
  const orders = loadOrders();
  const last = orders[orders.length - 1];
  if (!last) return false;
  last.acknowledgedAt = now;
  writeJSON(KEYS.orders, orders);
  return true;
}

/* 밥마중 키(neulbab_*)만 지운다. (v4 L) 로그인 세션·가입 계정·디자인 변형·다른 가족 보관본은 남긴다 */
function resetAll() {
  const keys = [];
  for (let i = 0; i < store.length; i++) {
    const k = store.key(i);
    if (k && k.indexOf(KEY_PREFIX) === 0 && RESET_KEEP.indexOf(k) < 0) keys.push(k);
  }
  keys.forEach(function (k) { store.removeItem(k); });
}

/* ---------- v4 L: 모의 로그인 (서버 없음, 이 기기 브라우저 저장소만 씀. screens.md 11-2·11-9) ---------- */
/* FNV-1a 32bit, 소문자 16진 8자리. 연습용 가짜 해시 — 실제 보안 수단이 아니다 */
function mockHash(s) {
  let h = 0x811c9dc5;
  const str = String(s);
  for (let i = 0; i < str.length; i++) {
    h ^= str.charCodeAt(i);
    h = Math.imul(h, 0x01000193) >>> 0;
  }
  return ("00000000" + (h >>> 0).toString(16)).slice(-8);
}

function getSession() {
  const s = readJSON(KEYS.session, null);
  return (s && typeof s === "object") ? s : {};
}
function saveSession(s) { writeJSON(KEYS.session, s); return s; }
function logout(role) {
  const s = getSession();
  if (role === "guardian" || role === "parent") delete s[role];
  else { delete s.guardian; delete s.parent; }
  if (!s.guardian && !s.parent) { store.removeItem(KEYS.session); return {}; }
  saveSession(s);
  return s;
}

/* 로그인 전 보호 (11-4). 이동할 곳 또는 null */
function guardRedirect(page, session) {
  const s = session || {};
  const g = !!s.guardian, p = !!s.parent;
  if (page === "index") {
    if (g && p) return null;
    if (g) return "child.html";
    if (p) return "parent.html";
    return "login.html";
  }
  if (page === "parent") return p ? null : "login.html";
  if (page === "child") return g ? null : "login.html";
  return null;
}

function loadAccounts() { const a = readJSON(KEYS.accounts, []); return Array.isArray(a) ? a : []; }
function normId(id) { return String(id || "").trim().toLowerCase(); }
function demoGuardianAccount(demo) {
  const D = demo || DEMO_ACCOUNTS;
  return { id: D.guardian.id, name: D.guardian.name, parentName: SAMPLE_SETTINGS.parentName, familyCode: D.parent.familyCode, demo: true };
}
function findAccount(id, accounts, demo) {
  const D = demo || DEMO_ACCOUNTS;
  const nid = normId(id);
  if (nid === normId(D.guardian.id)) return demoGuardianAccount(D);
  return (accounts || loadAccounts()).find(function (a) { return a.id === nid; }) || null;
}

function checkGuardianLogin(id, pw, accounts, demo) {
  const D = demo || DEMO_ACCOUNTS;
  const nid = normId(id);
  if (!nid || !String(pw || "")) return { ok: false, error: "empty" };
  if (nid === normId(D.guardian.id)) {
    return String(pw) === D.guardian.password ? { ok: true, account: demoGuardianAccount(D) } : { ok: false, error: "mismatch" };
  }
  const a = (accounts || []).find(function (x) { return x.id === nid; });
  if (a && a.passwordHash === mockHash(pw)) return { ok: true, account: a };
  return { ok: false, error: "mismatch" };
}

function checkFamilyCode(code, accounts, demo) {
  const D = demo || DEMO_ACCOUNTS;
  const c = String(code || "");
  if (!/^\d{6}$/.test(c)) return { ok: false, error: "short" };
  if (c === String(D.parent.familyCode)) return { ok: true, familyCode: c };
  if ((accounts || []).some(function (a) { return a.familyCode === c; })) return { ok: true, familyCode: c };
  return { ok: false, error: "mismatch" };
}

const SIGNUP_TEXT = {
  name: "이름을 넣어 주세요",
  idFormat: "아이디는 영어 소문자와 숫자로 4~12자예요",
  idTaken: "이미 있는 아이디예요. 다른 아이디를 넣어 주세요",
  password: "비밀번호는 4자 이상이에요"
};
const LOGIN_TEXT = {
  empty: "아이디와 비밀번호를 넣어 주세요",
  mismatch: "아이디나 비밀번호가 맞지 않아요. 다시 확인해 주세요",
  codeShort: "번호 6자리를 모두 눌러 주세요",
  codeMismatch: "번호가 맞지 않아요. 자녀분께 번호를 다시 물어봐 주세요"
};
function validateSignup(f, accounts, demo) {
  const D = demo || DEMO_ACCOUNTS;
  const errors = {};
  const id = normId(f && f.id);
  if (!String((f && f.name) || "").trim()) errors.name = SIGNUP_TEXT.name;
  if (!/^[a-z0-9]{4,12}$/.test(id)) errors.id = SIGNUP_TEXT.idFormat;
  else if (id === normId(D.guardian.id) || (accounts || []).some(function (a) { return a.id === id; })) errors.id = SIGNUP_TEXT.idTaken;
  if (String((f && f.password) || "").length < 4) errors.password = SIGNUP_TEXT.password;
  return { ok: Object.keys(errors).length === 0, errors: errors };
}

/* 가족 번호: 무작위 없이 시각에서 만든다. 데모·기존 번호와 겹치면 +1 (999999 다음 100000) */
function issueFamilyCode(existingCodes, now, demo) {
  const D = demo || DEMO_ACCOUNTS;
  const taken = (existingCodes || []).map(String).concat([String(D.parent.familyCode)]);
  let n = 100000 + (now % 900000);
  for (let i = 0; i < 900000 && taken.indexOf(String(n)) >= 0; i++) n = n >= 999999 ? 100000 : n + 1;
  return String(n);
}

/* 지금 이 기기에 펼쳐 둔 가족 */
function currentFamily() {
  let f = null;
  try { f = store ? store.getItem(KEYS.family) : null; } catch (e) { f = null; }
  if (f) return f;
  const s = loadSettings();
  return (s && s.familyCode) ? String(s.familyCode) : String(DEMO_ACCOUNTS.parent.familyCode);
}
function sampleSettingsFor(code) {
  const s = JSON.parse(JSON.stringify(SAMPLE_SETTINGS));
  s.familyCode = String(code);
  return s;
}
/* 가족 전환 (11-2): 지금 가족의 설정·주문을 보관하고 code 가족의 것을 꺼낸다. 바뀌었으면 true */
function activateFamily(code) {
  code = String(code);
  const demoCode = String(DEMO_ACCOUNTS.parent.familyCode);
  const cur = currentFamily();
  if (code === cur) {
    if (!loadSettings() && code === demoCode) { writeJSON(KEYS.settings, sampleSettingsFor(code)); return true; }
    return false;
  }
  const families = readJSON(KEYS.families, {}) || {};
  families[cur] = { settings: loadSettings(), orders: loadOrders() };
  const next = families[code];
  delete families[code];
  let settings = next ? next.settings : null;
  if (!settings && code === demoCode) settings = sampleSettingsFor(code); // 데모 가족은 설정이 비어 있으면 늘 예시로
  if (settings) writeJSON(KEYS.settings, settings); else store.removeItem(KEYS.settings);
  writeJSON(KEYS.orders, next && Array.isArray(next.orders) ? next.orders : []);
  writeJSON(KEYS.families, families);
  store.setItem(KEYS.family, code);
  return true;
}

/* 로그인 처리(저장소를 바꾼다). 다른 가족으로 들어오면 다른 역할의 세션은 지운다(한 기기 = 한 가족) */
function loginGuardian(account, now) {
  const s = getSession();
  const code = String(account.familyCode);
  if (s.parent && String(s.parent.familyCode) !== code) delete s.parent;
  s.guardian = { id: account.id };
  s.loggedInAt = now;
  saveSession(s);
  activateFamily(code);
  return s;
}
function loginParent(code, now) {
  const s = getSession();
  code = String(code);
  if (s.guardian) {
    const acc = findAccount(s.guardian.id);
    if (!acc || String(acc.familyCode) !== code) delete s.guardian;
  }
  s.parent = { familyCode: code };
  s.loggedInAt = now;
  saveSession(s);
  activateFamily(code);
  return s;
}
/* 가입 저장 + 로그인 (비밀번호 원문은 저장하지 않는다) */
function registerAccount(f, parentName, now) {
  const accounts = loadAccounts();
  const v = validateSignup(f, accounts);
  if (!v.ok) return { ok: false, errors: v.errors };
  const code = issueFamilyCode(accounts.map(function (a) { return a.familyCode; }), now);
  const account = { id: normId(f.id), passwordHash: mockHash(f.password), name: String(f.name).trim(),
    parentName: String(parentName || "").trim() || "어머니", familyCode: code, createdAt: now };
  accounts.push(account);
  writeJSON(KEYS.accounts, accounts);
  loginGuardian(account, now);
  return { ok: true, account: account };
}

/* 브라우저 <head> 에서 동기로 부른다: ?variant= 저장, <html data-variant>, 로그인 전 보호 이동 */
function runGuard(page) {
  if (typeof window === "undefined" || typeof document === "undefined") return null;
  try {
    const v = variantFromSearch(window.location.search);
    if (v) store.setItem(KEYS.variant, v);
  } catch (e) { /* 저장소를 못 쓰면 a */ }
  document.documentElement.setAttribute("data-variant", getVariant());
  let session = {};
  try { session = getSession(); } catch (e) { session = {}; }
  if (page === "split") { // 시연 도구: 비어 있으면 데모 두 역할로 연다
    try {
      if (!session.guardian && !session.parent) {
        loginGuardian(demoGuardianAccount(), Date.now());
        loginParent(DEMO_ACCOUNTS.parent.familyCode, Date.now());
        window.__neulbabDemoSession = true;
      }
    } catch (e) { /* 그대로 */ }
    return null;
  }
  const target = guardRedirect(page, session);
  if (target) window.location.replace(target);
  return target;
}

/* ---------- v4 L: 보호자 주문 내역·알림함 (저장하지 않고 주문 기록과 STATUS_TIMES_SEC 로 계산) ---------- */
function whenText(ts) {
  const d = new Date(ts);
  const h = d.getHours(), m = d.getMinutes();
  const part = h < 6 ? "새벽" : (h < 12 ? "오전" : (h < 14 ? "낮" : (h < 18 ? "오후" : "밤")));
  return (d.getMonth() + 1) + "월 " + d.getDate() + "일 " + part + " " + (h % 12 || 12) + "시" + (m ? " " + m + "분" : "");
}
function clockText(ts) {
  const d = new Date(ts);
  const h = d.getHours(), m = d.getMinutes();
  const part = h < 6 ? "새벽" : (h < 12 ? "오전" : (h < 14 ? "낮" : (h < 18 ? "오후" : "밤")));
  return part + " " + (h % 12 || 12) + "시" + (m ? " " + m + "분" : "");
}
function orderHistory(orders, now) {
  return (orders || []).slice().sort(function (a, b) { return b.createdAt - a.createdAt; }).map(function (o) {
    const st = getStatus(o, now);
    return { order: o, status: st, statusLabel: st === "cancelled" ? "취소했어요" : STATUS_LABELS[st],
      statusDesc: st === "cancelled" ? STATUS_DESC.cancelled : STATUS_DESC[st], whenText: whenText(o.createdAt) };
  });
}
function noticeList(orders, now, settings) {
  const out = [];
  const honor = parentHonorific(settings);
  (orders || []).forEach(function (o) {
    const name = o.menuName;
    const first = orderedByOf(o) === "guardian" ? "내가 " + name + objParticle(name) + " 대신 주문했어요"
      : honor + subjParticle(honor) + " " + name + objParticle(name) + " 주문하셨어요";
    if (o.createdAt <= now) out.push({ orderId: o.id, status: "received", at: o.createdAt, text: first });
    if (isCancelled(o)) {
      const at = o.cancelledAt || o.createdAt;
      if (at <= now) out.push({ orderId: o.id, status: "cancelled", at: at, text: name + objParticle(name) + " 취소했어요" });
      return;
    }
    const texts = { cooking: name + objParticle(name) + " 만들고 있어요", delivering: "배달 기사님이 가고 있어요",
      arrived: honor + " 댁에 도착했어요" };
    for (let i = 1; i < STATUS_KEYS.length; i++) {
      const at = o.createdAt + STATUS_TIMES_SEC[i] * 1000;
      if (at <= now) out.push({ orderId: o.id, status: STATUS_KEYS[i], at: at, text: texts[STATUS_KEYS[i]] });
    }
  });
  return out.sort(function (a, b) { return b.at - a.at; });
}
function familyCodeText(code) { const c = String(code || ""); return c.length === 6 ? c.slice(0, 3) + " " + c.slice(3) : c; }

const NeulbapAPI = {
  MENUS: MENUS, STATUS_TIMES_SEC: STATUS_TIMES_SEC, STATUS_KEYS: STATUS_KEYS, STATUS_LABELS: STATUS_LABELS,
  STATUS_DESC: STATUS_DESC, STATUS_LINE: STATUS_LINE, BANNER_TEXT: BANNER_TEXT, CATEGORY_ORDER: CATEGORY_ORDER,
  KEYS: KEYS, KEY_PREFIX: KEY_PREFIX, RECENT_MS: RECENT_MS, PAYMENTS: PAYMENTS, TAG_LIST: TAG_LIST,
  GUARDIAN_TITLES: GUARDIAN_TITLES, DEFAULT_GUARDIAN_TITLE: DEFAULT_GUARDIAN_TITLE, TEXT: TEXT, MAX_CARDS: MAX_CARDS, MAX_MORE: MAX_MORE,
  passesFilter: passesFilter, scoreMenu: scoreMenu, rankMenus: rankMenus, recommend: recommend, moreMenus: moreMenus,
  categoryLabel: categoryLabel, tagLabel: tagLabel, paymentLabel: paymentLabel, statusLine: statusLine,
  reasonFor: reasonFor,
  getStatus: getStatus, canCancel: canCancel, isActive: isActive, orderedByOf: orderedByOf,
  canGuardianOrder: canGuardianOrder, bannerText: bannerText, stepsView: stepsView,
  objParticle: objParticle, subjParticle: subjParticle, dirParticle: dirParticle,
  parentHonorific: parentHonorific, guardianTitle: guardianTitle, mealWord: mealWord, etaText: etaText,
  orderedByText: orderedByText, proxyNoticeText: proxyNoticeText, navTarget: navTarget,
  validateSettings: validateSettings, parentStartScreen: parentStartScreen, childStartScreen: childStartScreen,
  formatPrice: formatPrice, formatTime: formatTime, menuPic: menuPic, statusPic: statusPic,
  pa1View: pa1View, pamView: pamView, pa2View: pa2View, pa3View: pa3View, childView: childView,
  ch2DetailView: ch2DetailView, ch4View: ch4View,
  setStorage: setStorage, loadSettings: loadSettings, saveSettings: saveSettings, loadOrders: loadOrders,
  getLatestOrder: getLatestOrder, getActiveOrder: getActiveOrder, createOrder: createOrder,
  cancelOrder: cancelOrder, acknowledgeOrder: acknowledgeOrder, resetAll: resetAll,
  /* v4 H */
  NUTRITION: NUTRITION, HEALTH_RULES: HEALTH_RULES, NUTRI_KEYS: NUTRI_KEYS, HEALTH_DISCLAIMER: HEALTH_DISCLAIMER,
  healthCheck: healthCheck, meetsHealth: meetsHealth, healthNoteText: healthNoteText, nutritionRows: nutritionRows,
  healthResultLines: healthResultLines, nutritionItems: nutritionItems, healthConditionsOf: healthConditionsOf,
  /* v4 P */
  PLATFORMS: PLATFORMS, getPlatform: getPlatform, platformById: platformById, getAdapter: getAdapter,
  registerAdapter: registerAdapter, platformText: platformText, platformPic: platformPic,
  /* v4 AB */
  getVariant: getVariant, variantFromSearch: variantFromSearch, candidateList: candidateList, positionText: positionText,
  bCardView: bCardView,
  MAX_CANDIDATES: MAX_CANDIDATES,
  /* v4 L */
  DEMO_ACCOUNTS: DEMO_ACCOUNTS, SAMPLE_SETTINGS: SAMPLE_SETTINGS, LOGIN_TEXT: LOGIN_TEXT, SIGNUP_TEXT: SIGNUP_TEXT,
  mockHash: mockHash, getSession: getSession, saveSession: saveSession, logout: logout, guardRedirect: guardRedirect,
  checkGuardianLogin: checkGuardianLogin, checkFamilyCode: checkFamilyCode, validateSignup: validateSignup,
  issueFamilyCode: issueFamilyCode, activateFamily: activateFamily, currentFamily: currentFamily,
  loginGuardian: loginGuardian, loginParent: loginParent, registerAccount: registerAccount, loadAccounts: loadAccounts,
  findAccount: findAccount, runGuard: runGuard, orderHistory: orderHistory, noticeList: noticeList,
  whenText: whenText, clockText: clockText, familyCodeText: familyCodeText
};
if (typeof window !== "undefined") window.NeulbapAPI = NeulbapAPI;
if (typeof module !== "undefined") module.exports = NeulbapAPI;
