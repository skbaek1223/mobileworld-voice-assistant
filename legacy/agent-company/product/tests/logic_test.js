/* 밥마중 mock_api.js 동작 테스트 (v3, node 내장 모듈만 사용). run_tests.py 가 호출한다.
 * 함수를 실제로 호출해 결과값을 확인한다 (코드 문자열 검사 아님).
 * 출력: 한 줄에 하나씩 "AC-xx ok: ..." / "AC-V3-xx FAIL: ... — 이유" */
"use strict";
const path = require("path");
const fs = require("fs");
const assert = require("assert");

const APP = path.join(__dirname, "..", "app");
const A = require(path.join(APP, "mock_api.js"));
/* v4 P: 브라우저는 <script src="adapters/*.js"> 로 등록, node 는 여기서 등록한다 */
["pa", "pb", "pc"].forEach(function (id) { A.registerAdapter(require(path.join(APP, "adapters", id + ".js"))); });

let fail = 0;
function t(ac, name, fn) {
  try { fn(); console.log(ac + " ok: " + name); }
  catch (e) { fail++; console.log(ac + " FAIL: " + name + " — " + (e && e.message ? e.message.split("\n")[0] : e)); }
}
function memStorage() {
  const m = new Map();
  return {
    getItem: function (k) { return m.has(k) ? m.get(k) : null; },
    setItem: function (k, v) { m.set(k, String(v)); },
    removeItem: function (k) { m.delete(k); },
    key: function (i) { return Array.from(m.keys())[i] || null; },
    get length() { return m.size; },
    _m: m
  };
}
function fresh() { const s = memStorage(); A.setStorage(s); return s; }
const ids = function (list) { return list.map(function (m) { return m.id; }); };
const SEC = 1000, HOUR = 3600 * SEC, DAY = 24 * HOUR;
const T0 = new Date(2026, 9, 25, 12, 3, 0).getTime();   // 낮 12:03 (도착 예정 30초 뒤 12:03:30)
const SAMPLE = JSON.parse(fs.readFileSync(path.join(APP, "data", "sample_settings.json"), "utf8"));
const OPEN = { address: "가상 주소", payment: "가상 카드 A" };            // 제한 없는 설정
const menu = function (id) { return A.MENUS.find(function (m) { return m.id === id; }); };

/* ---------- 구조 ---------- */
t("AC-2", "screens.md 4-3 공개 함수가 module.exports 로 나오고 DOM 없이 호출된다", function () {
  ["recommend", "moreMenus", "categoryLabel", "tagLabel", "paymentLabel", "statusLine", "formatTime",
    "getStatus", "createOrder", "cancelOrder", "acknowledgeOrder",
    "getLatestOrder", "getActiveOrder", "canGuardianOrder", "parentHonorific", "guardianTitle", "objParticle",
    "mealWord", "etaText", "orderedByText", "proxyNoticeText", "bannerText", "reasonFor", "navTarget",
    "parentStartScreen", "childStartScreen", "validateSettings", "saveSettings", "loadSettings", "resetAll", "setStorage",
    "pa1View", "pamView", "pa2View", "pa3View", "childView", "ch2DetailView", "ch4View"]
    .forEach(function (f) { assert.strictEqual(typeof A[f], "function", f); });
  assert.deepStrictEqual(A.STATUS_KEYS, ["received", "cooking", "delivering", "arrived"]);
  assert.deepStrictEqual(A.CATEGORY_ORDER, ["국·찌개", "생선", "죽", "고기반찬", "밥·면"]);
  assert.strictEqual(typeof globalThis.document, "undefined");
});
t("AC-4", "내장 MENUS 와 data/menus.json 내용이 같다", function () {
  const json = JSON.parse(fs.readFileSync(path.join(APP, "data", "menus.json"), "utf8"));
  assert.deepStrictEqual(JSON.parse(JSON.stringify(A.MENUS)), json);
});

/* ---------- 주문 ---------- */
t("AC-5", "카드 1개 → createOrder 1회로 주문 1건, 시작 화면이 PA-3", function () {
  const s = fresh();
  A.saveSettings(SAMPLE, T0);
  assert.strictEqual(A.parentStartScreen(A.loadSettings(), A.loadOrders()), "pa-1");
  const card = A.pa1View(A.loadSettings(), A.loadOrders(), T0).cards[0];
  A.createOrder(menu(card.id), A.loadSettings(), T0, "parent");
  assert.strictEqual(A.loadOrders().length, 1);
  assert.strictEqual(A.parentStartScreen(A.loadSettings(), A.loadOrders()), "pa-3");
  assert.ok(s._m.has("neulbab_orders"));
});
t("AC-6", "카드 모델: 그림 경로 assets/menus/{id}.svg, 이름, 가격만 (태그·설명 없음)", function () {
  const c = A.pa1View(SAMPLE, [], T0).cards[0];
  assert.deepStrictEqual(Object.keys(c).sort(), ["id", "name", "pic", "priceText"]);
  assert.strictEqual(c.pic, "assets/menus/" + c.id + ".svg");
  assert.strictEqual(c.priceText, "8,500원");
});
t("AC-9", "주문 객체 필드 {id, menuId, menuName, price, createdAt, orderedBy, cancelled:false}", function () {
  fresh();
  const o = A.createOrder(menu("m01"), SAMPLE, T0, "parent");
  const saved = A.loadOrders()[0];
  assert.deepStrictEqual(saved, o);
  assert.strictEqual(saved.menuId, "m01");
  assert.strictEqual(saved.menuName, "들깨미역국 정식");
  assert.strictEqual(saved.price, 8500);
  assert.strictEqual(saved.createdAt, T0);
  assert.strictEqual(saved.orderedBy, "parent");
  assert.strictEqual(saved.cancelled, false);
  assert.strictEqual(saved.address, SAMPLE.address);
});

/* ---------- 상태 ---------- */
t("AC-10", "경과 시간 경계: 0/9.9 접수, 10/19 조리중, 20/29 배달중, 30/9999 도착", function () {
  const o = { createdAt: T0 };
  [[0, "received"], [9.9, "received"], [10, "cooking"], [19, "cooking"], [20, "delivering"],
    [29, "delivering"], [30, "arrived"], [9999, "arrived"]].forEach(function (c) {
    assert.strictEqual(A.getStatus(o, T0 + c[0] * SEC), c[1], "e=" + c[0]);
  });
});
t("AC-11", "STATUS_TIMES_SEC 하나로 경계가 바뀐다 (인자 주입과 상수 덮어쓰기, etaText 도 따라감)", function () {
  assert.deepStrictEqual(A.STATUS_TIMES_SEC, [0, 10, 20, 30]);
  const o = { createdAt: T0 };
  assert.strictEqual(A.getStatus(o, T0 + 5 * SEC, [0, 5, 10, 15]), "cooking");
  const backup = A.STATUS_TIMES_SEC.slice();
  try {
    A.STATUS_TIMES_SEC.splice(0, 4, 0, 2, 4, 600);
    assert.strictEqual(A.getStatus(o, T0 + 3 * SEC), "cooking");
    assert.strictEqual(A.getStatus(o, T0 + 600 * SEC), "arrived");
    assert.strictEqual(A.etaText(o), "오후 12시 13분");
  } finally { A.STATUS_TIMES_SEC.splice(0, 4, ...backup); }
  assert.strictEqual(A.getStatus(o, T0 + 3 * SEC), "received");
});
t("AC-12", "접수 중 취소 성공 → 취소됨 화면 + 메뉴 다시 고르기(btn-restart), 대리 주문도 취소 가능", function () {
  ["parent", "guardian"].forEach(function (who) {
    fresh();
    A.createOrder(menu("m01"), SAMPLE, T0, who);
    const v0 = A.pa3View(A.getLatestOrder(), T0 + 5 * SEC, false, SAMPLE);
    assert.deepStrictEqual(v0.buttons.map(function (b) { return b.testid + ":" + b.label; }), ["btn-cancel:주문 취소하기"]);
    const v1 = A.pa3View(A.getLatestOrder(), T0 + 5 * SEC, true, SAMPLE);
    assert.deepStrictEqual(v1.buttons.map(function (b) { return b.label; }), ["네, 취소해요", "아니요"]);
    assert.strictEqual(A.cancelOrder(T0 + 9.9 * SEC), true);
    const v2 = A.pa3View(A.getLatestOrder(), T0 + 30 * SEC, false, SAMPLE);
    assert.strictEqual(v2.title, "주문을 취소했어요");
    assert.deepStrictEqual(v2.buttons.map(function (b) { return b.testid + ":" + b.label; }), ["btn-restart:메뉴 다시 고르기"]);
    assert.strictEqual(v2.message, "cancelled");
    assert.strictEqual(A.TEXT.cancelledParent, "돈은 나가지 않았어요");
    assert.strictEqual(v2.proxyNotice, null);
    // [아니요]: 확인 질문을 닫아도 주문은 그대로 (취소 안 함)
    fresh();
    A.createOrder(menu("m01"), SAMPLE, T0, who);
    const before = JSON.stringify(A.loadOrders());
    A.pa3View(A.getLatestOrder(), T0 + 5 * SEC, true, SAMPLE);
    assert.strictEqual(JSON.stringify(A.loadOrders()), before);
  });
});
t("AC-13", "e≥10 이면 cancelOrder false, 주문 그대로, 화면은 cancel-unavailable", function () {
  fresh();
  A.createOrder(menu("m01"), SAMPLE, T0, "parent");
  const before = JSON.stringify(A.loadOrders());
  assert.strictEqual(A.cancelOrder(T0 + 10 * SEC), false);
  assert.strictEqual(JSON.stringify(A.loadOrders()), before);
  assert.strictEqual(A.pa3View(A.getLatestOrder(), T0 + 15 * SEC, false, SAMPLE).message, "unavailable");
});
t("AC-14", "취소된 주문은 시각과 관계없이 cancelled, 두 화면에 취소 상태 글자 (v3 문구 '지금은 취소된 상태예요')", function () {
  const o = { createdAt: T0, menuId: "m01", menuName: "들깨미역국 정식", price: 8500, cancelled: true, cancelledAt: T0 };
  assert.strictEqual(A.getStatus(o, T0 + 9999 * SEC), "cancelled");
  const p = A.pa3View(o, T0, false, SAMPLE), c = A.childView(o, T0, SAMPLE);
  [p, c].forEach(function (v) {
    assert.strictEqual(v.statusLabel, "취소됨");
    assert.strictEqual(v.statusText, "지금은 취소된 상태예요");
  });
  assert.strictEqual(c.statusDesc, "부모님이 주문을 취소하셨어요");
});
t("AC-15", "진행 중 주문(대리 주문 포함)이면 parentStartScreen = pa-3, 확인 후 pa-1", function () {
  fresh();
  A.createOrder(menu("m01"), SAMPLE, T0, "guardian");
  assert.strictEqual(A.parentStartScreen(SAMPLE, A.loadOrders()), "pa-3");
  A.acknowledgeOrder(T0 + 200 * SEC);
  assert.strictEqual(A.parentStartScreen(SAMPLE, A.loadOrders()), "pa-1");
});
t("AC-17", "주문 직후 PA-3 모델에 완료 문구·메뉴·지금 상태", function () {
  const o = { createdAt: T0, menuId: "m01", menuName: "들깨미역국 정식", price: 8500, orderedBy: "parent" };
  const v = A.pa3View(o, T0, false, SAMPLE);
  assert.strictEqual(v.title, "주문했어요");
  assert.strictEqual(v.menuName, "들깨미역국 정식");
  assert.strictEqual(v.priceText, "8,500원");
  assert.strictEqual(v.statusText, "지금은 접수 단계예요");
  assert.strictEqual(v.statusDesc, "가게에서 주문을 받았어요");
});

/* ---------- 보호자 설정 ---------- */
t("AC-18", "childStartScreen: 설정 없음 ch-1, 있음 ch-2", function () {
  assert.strictEqual(A.childStartScreen(null), "ch-1");
  assert.strictEqual(A.childStartScreen(SAMPLE), "ch-2");
});
t("AC-19", "saveSettings → loadSettings 값이 같다 (호칭·보호자 호칭 포함)", function () {
  fresh();
  const input = Object.assign({}, SAMPLE, { parentName: "아버지", guardianTitle: "아드님" });
  const r = A.saveSettings(input, T0);
  assert.ok(r.ok);
  const s = A.loadSettings();
  ["parentName", "guardianTitle", "address", "payment", "preferredCategories", "allergies", "requiredTags", "preferredTags"]
    .forEach(function (k) { assert.deepStrictEqual(s[k], input[k], k); });
});
t("AC-20", "주소·결제수단이 비면 저장하지 않고 해결 문구를 돌려준다", function () {
  const s = fresh();
  const r = A.saveSettings({ address: " ", payment: "" }, T0);
  assert.strictEqual(r.ok, false);
  assert.strictEqual(r.errors.address, "받는 주소를 써 주세요. 지어낸 주소여도 괜찮아요");
  assert.strictEqual(r.errors.payment, "결제할 카드를 하나 골라 주세요");
  assert.strictEqual(s.getItem("neulbab_settings"), null);
});
t("AC-22", "저장한 설정(새우 알레르기·저염 필수)이 추천에 쓰인다", function () {
  fresh();
  A.saveSettings(SAMPLE, T0);
  const r = A.recommend(A.MENUS, A.loadSettings(), [], T0);
  assert.deepStrictEqual(ids(r), ["m01", "m06", "m02"]);
  r.forEach(function (m) { assert.ok(m.allergens.indexOf("새우") < 0 && m.nutritionTags.indexOf("저염") >= 0); });
});
t("AC-24", "주문이 없으면 childView 가 '아직 주문이 없어요' 문구", function () {
  assert.ok(A.childView(null, T0, SAMPLE).empty.indexOf("아직 주문이 없어요") === 0);
});
t("AC-26", "resetAll 은 neulbab_* 키만 지운다", function () {
  const s = fresh();
  A.saveSettings(SAMPLE, T0);
  A.createOrder(menu("m01"), SAMPLE, T0, "parent");
  s.setItem("other_key", "x");
  A.resetAll();
  assert.deepStrictEqual(Array.from(s._m.keys()), ["other_key"]);
});

/* ---------- 추천 규칙 ---------- */
const FX = [ // 픽스처: A 4점 → B 3점 → C 0점, D(알레르기)·E(판매 안 함)·F(필수 태그 없음) 제외
  { id: "x1", name: "A", category: "생선", price: 9000, nutritionTags: ["저염", "부드러운음식"], allergens: [], available: true },
  { id: "x2", name: "B", category: "생선", price: 8000, nutritionTags: ["저염"], allergens: [], available: true },
  { id: "x3", name: "C", category: "죽", price: 7000, nutritionTags: ["저염"], allergens: [], available: true },
  { id: "x4", name: "D", category: "생선", price: 7000, nutritionTags: ["저염"], allergens: ["새우"], available: true },
  { id: "x5", name: "E", category: "생선", price: 7000, nutritionTags: ["저염"], allergens: [], available: false },
  { id: "x6", name: "F", category: "생선", price: 7000, nutritionTags: ["고단백"], allergens: [], available: true }
];
const FXS = { preferredCategories: ["생선"], allergies: ["새우"], requiredTags: ["저염"], preferredTags: ["부드러운음식"] };
t("AC-27", "결정성: 10번 호출·순서 뒤집기에도 결과 같음", function () {
  const first = ids(A.recommend(A.MENUS, SAMPLE, [], T0));
  for (let i = 0; i < 10; i++) assert.deepStrictEqual(ids(A.recommend(A.MENUS, SAMPLE, [], T0)), first);
  assert.deepStrictEqual(ids(A.recommend(A.MENUS.slice().reverse(), SAMPLE, [], T0)), first);
  assert.deepStrictEqual(ids(A.recommend(FX.slice().reverse(), FXS, [], T0)), ["x1", "x2", "x3"]);
});
t("AC-28", "알레르기 메뉴는 추천·다른 메뉴 결과에 없다", function () {
  const s = Object.assign({}, OPEN, { allergies: ["새우", "달걀"] });
  const all = A.recommend(A.MENUS, s, [], T0).concat(A.moreMenus(A.MENUS, s, [], T0));
  assert.ok(all.length >= 4);
  all.forEach(function (m) { assert.ok(!m.allergens.some(function (a) { return s.allergies.indexOf(a) >= 0; }), m.id); });
  assert.ok(ids(A.recommend(FX, FXS, [], T0)).indexOf("x4") < 0);
  assert.ok(ids(A.moreMenus(FX, FXS, [], T0)).indexOf("x4") < 0);
});
t("AC-29", "available:false 는 추천·다른 메뉴 결과에 없다", function () {
  const all = ids(A.recommend(A.MENUS, OPEN, [], T0).concat(A.moreMenus(A.MENUS, OPEN, [], T0)));
  assert.ok(all.indexOf("m10") < 0 && all.indexOf("m12") < 0);
  assert.ok(ids(A.recommend(FX, FXS, [], T0)).indexOf("x5") < 0);
  assert.ok(ids(A.moreMenus(FX, FXS, [], T0)).indexOf("x5") < 0);
});
t("AC-30", "requiredTags 를 모두 가진 메뉴만 나온다", function () {
  const s = Object.assign({}, OPEN, { requiredTags: ["저염", "고단백"] });
  A.recommend(A.MENUS, s, [], T0).forEach(function (m) {
    assert.ok(m.nutritionTags.indexOf("저염") >= 0 && m.nutritionTags.indexOf("고단백") >= 0, m.id);
  });
  assert.ok(ids(A.recommend(FX, FXS, [], T0)).indexOf("x6") < 0);
});
t("AC-31", "필터 후 0~2개여도 완화하지 않는다", function () {
  const s = Object.assign({}, OPEN, { requiredTags: ["저염", "당뇨식"] });
  assert.deepStrictEqual(ids(A.recommend(A.MENUS, s, [], T0)), ["m08"]);
  assert.deepStrictEqual(A.recommend(A.MENUS, Object.assign({}, OPEN, { requiredTags: ["당뇨식", "부드러운음식"] }), [], T0), []);
});
t("AC-32", "점수: 선호 +3, 선호 태그 +1, 72시간 같은 메뉴 −5, 같은 종류 −1, 취소 제외, 주문자 무관", function () {
  assert.strictEqual(A.scoreMenu(FX[0], FXS, [], T0), 4);
  assert.strictEqual(A.scoreMenu(FX[1], FXS, [], T0), 3);
  assert.strictEqual(A.scoreMenu(FX[2], FXS, [], T0), 0);
  const o = function (extra) { return [Object.assign({ menuId: "x1", category: "생선", createdAt: T0 - 72 * HOUR }, extra)]; };
  assert.strictEqual(A.scoreMenu(FX[0], FXS, o({}), T0), -2);
  assert.strictEqual(A.scoreMenu(FX[1], FXS, o({}), T0), 2);
  assert.strictEqual(A.scoreMenu(FX[0], FXS, o({ createdAt: T0 - 72 * HOUR - 1 }), T0), 4);
  assert.strictEqual(A.scoreMenu(FX[0], FXS, o({ cancelled: true }), T0), 4);
  assert.strictEqual(A.scoreMenu(FX[0], FXS, o({ orderedBy: "guardian" }), T0), -2);
});
t("AC-33", "정렬: 점수 → 가격 → id", function () {
  const tie = [
    { id: "b", category: "죽", price: 7000, nutritionTags: [], allergens: [], available: true },
    { id: "a", category: "죽", price: 7000, nutritionTags: [], allergens: [], available: true },
    { id: "c", category: "죽", price: 6000, nutritionTags: [], allergens: [], available: true }
  ];
  assert.deepStrictEqual(ids(A.recommend(tie, OPEN, [], T0)), ["c", "a", "b"]);
});
t("AC-34", "결과 길이 = min(3, 필터 후 개수)", function () {
  assert.strictEqual(A.recommend(A.MENUS, OPEN, [], T0).length, 3);
  assert.strictEqual(A.recommend(FX, Object.assign({}, FXS, { preferredCategories: [] }), [], T0).length, 3);
  assert.strictEqual(A.recommend(A.MENUS, Object.assign({}, OPEN, { requiredTags: ["저염", "당뇨식"] }), [], T0).length, 1);
});
t("AC-35", "설정 없음·추천 0개 → pa1-empty 문구, 카드·다른 메뉴 보기 없음", function () {
  const v0 = A.pa1View(null, [], T0);
  assert.strictEqual(v0.empty, A.TEXT.noSettings);
  assert.ok(v0.cards.length === 0 && v0.showMore === false);
  const v1 = A.pa1View(Object.assign({}, OPEN, { requiredTags: ["당뇨식", "부드러운음식"] }), [], T0);
  assert.strictEqual(v1.empty, A.TEXT.noMenu);
  assert.ok(v1.cards.length === 0 && v1.showMore === false);
  assert.strictEqual(A.pa1View(SAMPLE, [], T0).showMore, true);
});

/* ---------- 고령자 UI 관련 로직 ---------- */
t("AC-50", "상태를 글자 5종으로 (STATUS_LABELS)", function () {
  assert.deepStrictEqual(A.STATUS_LABELS, { received: "접수", cooking: "조리중", delivering: "배달중", arrived: "도착", cancelled: "취소됨" });
});
t("AC-58", "저장 키는 neulbab_settings / neulbab_orders", function () {
  const s = fresh();
  A.saveSettings(SAMPLE, T0);
  A.createOrder(menu("m01"), SAMPLE, T0, "parent");
  assert.deepStrictEqual(Array.from(s._m.keys()).sort(), ["neulbab_orders", "neulbab_settings"]);
});

/* ---------- R1 ---------- */
t("AC-59", "막다른 길 없음: 모든 화면 home = index.html", function () {
  ["pa-1", "pa-m", "pa-2", "pa-3", "ch-1", "ch-2", "ch-3", "ch-4"].forEach(function (s) {
    assert.strictEqual(A.navTarget(s, "home"), "index.html", s);
  });
});

/* ---------- R2 ---------- */
t("AC-67", "카드·상태 그림 경로가 전부 실제 SVG 파일", function () {
  A.MENUS.forEach(function (m) { assert.ok(fs.existsSync(path.join(APP, A.menuPic(m.id))), m.id); });
  A.STATUS_KEYS.forEach(function (s) { assert.ok(fs.existsSync(path.join(APP, A.statusPic(s))), s); });
  A.pamView(OPEN, [], T0).cards.forEach(function (c) { assert.ok(fs.existsSync(path.join(APP, c.pic)), c.pic); });
});

/* ---------- R3 ---------- */
t("AC-68", "같은 주문을 시각만 바꿔 보면 childView 상태가 delivering, arrived 로 바뀐다", function () {
  const o = { createdAt: T0, menuId: "m01", menuName: "들깨미역국 정식", price: 8500, orderedBy: "parent" };
  assert.strictEqual(A.childView(o, T0 + 21 * SEC, SAMPLE).status, "delivering");
  assert.strictEqual(A.childView(o, T0 + 31 * SEC, SAMPLE).status, "arrived");
});
t("AC-69", "bannerText 가 5개 상태 모두에 문구를 돌려준다", function () {
  assert.strictEqual(A.bannerText("received"), "주문이 접수됐어요. 가게에서 주문을 받았어요");
  assert.strictEqual(A.bannerText("cooking"), "조리를 시작했어요. 가게에서 음식을 만들고 있어요");
  assert.strictEqual(A.bannerText("delivering"), "배달을 시작했어요. 음식이 가고 있어요");
  assert.strictEqual(A.bannerText("arrived"), "음식이 도착했어요. 문 앞에 있어요");
  assert.strictEqual(A.bannerText("cancelled"), "주문이 취소됐어요");
});
t("AC-70", "PA-3 모델도 시각에 따라 도착까지 바뀌고 도착 알림이 켜진다", function () {
  const o = { createdAt: T0, menuId: "m01", menuName: "들깨미역국 정식", price: 8500 };
  assert.strictEqual(A.pa3View(o, T0 + 20 * SEC, false, SAMPLE).status, "delivering");
  const v = A.pa3View(o, T0 + 30 * SEC, false, SAMPLE);
  assert.strictEqual(v.status, "arrived");
  assert.strictEqual(v.arrival, true);
});
t("AC-71", "타임라인 4칸: 지난 '끝', 현재 '지금', 취소되면 없음", function () {
  const st = A.stepsView("delivering");
  assert.deepStrictEqual(st.map(function (s) { return s.key; }), A.STATUS_KEYS);
  assert.deepStrictEqual(st.map(function (s) { return s.mark; }), ["끝", "끝", "지금", ""]);
  assert.deepStrictEqual(A.stepsView("cancelled"), []);
});

/* ---------- R4 ---------- */
t("AC-72", "orderedBy 기록: parent/guardian 저장, 그 밖의 값은 예외 + 저장 안 함, 없는 필드는 parent", function () {
  fresh();
  assert.strictEqual(A.createOrder(menu("m01"), SAMPLE, T0, "parent").orderedBy, "parent");
  assert.strictEqual(A.createOrder(menu("m04"), SAMPLE, T0 + 1, "guardian").orderedBy, "guardian");
  [undefined, "child", "", null].forEach(function (bad) {
    assert.throws(function () { A.createOrder(menu("m06"), SAMPLE, T0 + 2, bad); });
  });
  assert.strictEqual(A.loadOrders().length, 2);
  assert.strictEqual(A.orderedByOf({ createdAt: T0 }), "parent");
});
t("AC-73", "본인 주문 → 보호자 화면 문구 '어머님이 {메뉴}을 주문하셨어요'", function () {
  fresh();
  const o = A.createOrder(menu("m01"), SAMPLE, T0, "parent");
  const v = A.childView(o, T0, SAMPLE);
  assert.strictEqual(v.orderedBy, "parent");
  assert.strictEqual(v.orderedByText, "어머님이 들깨미역국 정식을 주문하셨어요");
  assert.deepStrictEqual(v.orderLines, ["들깨미역국 정식", "8,500원", "오후 12시 3분에 주문했어요"]);
});
t("AC-74", "대리 주문: CH-3 추천 → guardian 주문 저장 → 보호자 화면 '내가 대신 주문했어요'", function () {
  fresh();
  A.saveSettings(SAMPLE, T0);
  const cards = A.pa1View(A.loadSettings(), A.loadOrders(), T0).cards;
  assert.ok(cards.length >= 1 && cards.length <= 3);
  const o = A.createOrder(menu(cards[0].id), A.loadSettings(), T0, "guardian");
  assert.strictEqual(A.getLatestOrder().orderedBy, "guardian");
  const v = A.childView(o, T0, A.loadSettings());
  assert.strictEqual(v.orderedBy, "guardian");
  assert.strictEqual(v.orderedByText, "내가 대신 주문했어요");
});
t("AC-75", "어르신 화면 대리 주문 알림 = proxyNoticeText, 메뉴명·○시 포함", function () {
  const o = { createdAt: T0, menuId: "m01", menuName: "들깨미역국 정식", price: 8500, orderedBy: "guardian" };
  const text = "자녀분이 점심으로 들깨미역국 정식을 주문했어요. 오후 12시 3분쯤 도착해요"; // T50 D-03 호칭 미설정 = 중립
  assert.strictEqual(A.proxyNoticeText(o, SAMPLE), text);
  assert.strictEqual(A.pa3View(o, T0, false, SAMPLE).proxyNotice, text);
  assert.ok(/\d+\s*시/.test(text));
  assert.strictEqual(A.pa3View(Object.assign({}, o, { orderedBy: "parent" }), T0, false, SAMPLE).proxyNotice, null);
});
t("AC-76", "어르신 화면 주문자: parent '직접 주문하셨어요' / guardian '자녀분이(설정 없음)·따님이 주문했어요'", function () {
  const o = { createdAt: T0, menuId: "m01", menuName: "들깨미역국 정식", price: 8500 };
  assert.strictEqual(A.orderedByText(Object.assign({ orderedBy: "parent" }, o), SAMPLE, "parent"), "직접 주문하셨어요");
  assert.strictEqual(A.orderedByText(Object.assign({ orderedBy: "guardian" }, o), SAMPLE, "parent"), "자녀분이 주문했어요");
  assert.strictEqual(A.orderedByText(Object.assign({ orderedBy: "guardian" }, o), { guardianTitle: "따님" }, "parent"), "따님이 주문했어요");
  assert.strictEqual(A.orderedByText(Object.assign({ orderedBy: "guardian" }, o), { guardianTitle: "보호자" }, "parent"), "보호자가 주문했어요");
  assert.strictEqual(A.pa3View(Object.assign({ orderedBy: "guardian" }, o), T0, false, SAMPLE).orderedBy, "guardian");
});
t("AC-77", "호칭·조사·시간 규칙", function () {
  assert.strictEqual(A.parentHonorific({ parentName: "어머니" }), "어머님");
  assert.strictEqual(A.parentHonorific({ parentName: "아버지" }), "아버님");
  assert.strictEqual(A.parentHonorific({ parentName: "할머니" }), "할머님");
  assert.strictEqual(A.parentHonorific({ parentName: "선생님" }), "선생님");
  assert.strictEqual(A.parentHonorific({ parentName: "영희" }), "영희님");
  assert.strictEqual(A.parentHonorific(null), "부모님");
  assert.strictEqual(A.guardianTitle(SAMPLE), "자녀분");      // T50 D-03: 고르지 않았으면 중립 호칭
  assert.strictEqual(A.guardianTitle(null), "자녀분");
  assert.strictEqual(A.guardianTitle({ guardianTitle: "엉뚱한값" }), "자녀분");
  assert.strictEqual(A.guardianTitle({ guardianTitle: "아드님" }), "아드님");
  assert.strictEqual(A.saveSettings({ address: "대전", payment: "가상 카드 A" }, T0).settings.guardianTitle, "자녀분");
  assert.strictEqual(A.objParticle("전복죽"), "을");
  assert.strictEqual(A.objParticle("잔치국수"), "를");
  assert.strictEqual(A.objParticle("ABC"), "을(를)");
  const at = function (h, m) { return new Date(2026, 9, 25, h, m || 0).getTime(); };
  assert.strictEqual(A.mealWord(at(12)), "점심");
  assert.strictEqual(A.mealWord(at(8)), "아침");
  assert.strictEqual(A.mealWord(at(18)), "저녁");
  assert.strictEqual(A.mealWord(at(23)), "식사");
  assert.strictEqual(A.etaText({ createdAt: T0 }), "오후 12시 3분");
  assert.strictEqual(A.etaText({ createdAt: at(12, 59) + 45000 }), "오후 1시");
  assert.strictEqual(A.etaText({ createdAt: at(9, 0) }), "오전 9시");
  assert.strictEqual(A.proxyNoticeText({ createdAt: at(23), menuName: "잔치국수" }, SAMPLE),
    "자녀분이 식사로 잔치국수를 주문했어요. 오후 11시쯤 도착해요");
});
t("AC-78", "canGuardianOrder: 접수·조리중·배달중 false, 없음·취소·도착·확인 true", function () {
  const o = { createdAt: T0 };
  assert.strictEqual(A.canGuardianOrder([], T0), true);
  assert.strictEqual(A.canGuardianOrder([o], T0), false);
  assert.strictEqual(A.canGuardianOrder([o], T0 + 15 * SEC), false);
  assert.strictEqual(A.canGuardianOrder([o], T0 + 25 * SEC), false);
  assert.strictEqual(A.canGuardianOrder([o], T0 + 30 * SEC), true);
  assert.strictEqual(A.canGuardianOrder([Object.assign({ cancelled: true }, o)], T0), true);
  assert.strictEqual(A.canGuardianOrder([Object.assign({ acknowledgedAt: T0 + 5 }, o)], T0 + 10), true);
});
t("AC-79", "CH-3 추천 = PA-1 추천(순서까지), 대리 주문도 최근 주문 감점", function () {
  fresh();
  A.saveSettings(SAMPLE, T0);
  const pa1 = ids(A.recommend(A.MENUS, A.loadSettings(), A.loadOrders(), T0));
  const ch3 = A.pa1View(A.loadSettings(), A.loadOrders(), T0).cards.map(function (c) { return c.id; });
  assert.deepStrictEqual(ch3, pa1);
  A.createOrder(menu("m01"), SAMPLE, T0 - DAY, "guardian");
  assert.deepStrictEqual(ids(A.recommend(A.MENUS, SAMPLE, A.loadOrders(), T0)), ["m06", "m02", "m04"]);
  A.cancelOrder(T0 - DAY + SEC);
  assert.deepStrictEqual(ids(A.recommend(A.MENUS, SAMPLE, A.loadOrders(), T0)), ["m01", "m06", "m02"]);
});

/* ================= v3 U1~U9 (acceptance.md 9절) ================= */
const NO_LIMIT = { address: "지어낸 주소", payment: "가상 카드 A", preferredCategories: [], allergies: [], requiredTags: [], preferredTags: [] };

t("AC-V3-01", "다른 메뉴 화면 모델: 메뉴 카드 1~6개(그림·이름·가격·종류 라벨), 6개 한도", function () {
  const v = A.pamView(SAMPLE, [], T0);
  assert.strictEqual(v.title, "이런 메뉴도 있어요");
  assert.ok(v.cards.length >= 1 && v.cards.length <= 6);
  v.cards.forEach(function (c) { assert.deepStrictEqual(Object.keys(c).sort(), ["categoryText", "id", "name", "pic", "priceText"]); });
  assert.strictEqual(A.pamView(NO_LIMIT, [], T0).cards.length, 6);
  assert.strictEqual(A.MAX_MORE, 6);
});
t("AC-V3-02", "moreMenus: sample [m04,m08] / m01 1일 전 [m08,m01] / 제한 없음 6개(m09 제외), 추천과 안 겹침, 필터 완화 없음, 결정적", function () {
  assert.deepStrictEqual(ids(A.moreMenus(A.MENUS, SAMPLE, [], T0)), ["m04", "m08"]);
  const past = [{ menuId: "m01", category: "국·찌개", createdAt: T0 - DAY, orderedBy: "parent" }];
  assert.deepStrictEqual(ids(A.moreMenus(A.MENUS, SAMPLE, past, T0)), ["m08", "m01"]);
  assert.deepStrictEqual(ids(A.moreMenus(A.MENUS, NO_LIMIT, [], T0)), ["m01", "m03", "m08", "m02", "m06", "m04"]);
  [SAMPLE, NO_LIMIT, Object.assign({}, NO_LIMIT, { allergies: ["대두", "우유"], requiredTags: ["부드러운음식"] })].forEach(function (s) {
    const rec = ids(A.recommend(A.MENUS, s, [], T0));
    const more = A.moreMenus(A.MENUS, s, [], T0);
    more.forEach(function (m) {
      assert.ok(rec.indexOf(m.id) < 0, "추천과 겹침 " + m.id);
      assert.ok(m.available !== false, "판매 안 함 " + m.id);
      assert.ok(!m.allergens.some(function (a) { return (s.allergies || []).indexOf(a) >= 0; }), "알레르기 " + m.id);
      (s.requiredTags || []).forEach(function (tg) { assert.ok(m.nutritionTags.indexOf(tg) >= 0, "필수 태그 " + m.id); });
    });
    assert.deepStrictEqual(ids(A.moreMenus(A.MENUS.slice().reverse(), s, [], T0)), ids(more));
  });
  assert.deepStrictEqual(A.moreMenus(A.MENUS, null, [], T0), []);
  // 다른 메뉴가 0개면 PA-1 에 다른 메뉴 보기가 없다 (빈 화면 = 막다른 길 방지)
  const only = Object.assign({}, NO_LIMIT, { requiredTags: ["저염", "당뇨식"] }); // m08 하나뿐
  assert.deepStrictEqual(ids(A.moreMenus(A.MENUS, only, [], T0)), []);
  assert.strictEqual(A.pa1View(only, [], T0).showMore, false);
  assert.strictEqual(A.pamView(only, [], T0).empty, "지금 더 보여 드릴 메뉴가 없어요. 뒤로 버튼을 눌러 주세요");
});
t("AC-V3-03", "한 줄 경로: pa-1 -more-> pa-m -card-> pa-2 -order-> pa-3, PA-M 카드로 주문하면 parent 주문 1건", function () {
  assert.strictEqual(A.navTarget("pa-1", "more"), "pa-m");
  assert.strictEqual(A.navTarget("pa-m", "card"), "pa-2");
  assert.strictEqual(A.navTarget("pa-2", "order"), "pa-3");
  assert.strictEqual(A.navTarget("pa-1", "card"), "pa-2");
  fresh();
  A.saveSettings(SAMPLE, T0);
  const card = A.pamView(A.loadSettings(), A.loadOrders(), T0).cards[0];
  A.createOrder(menu(card.id), A.loadSettings(), T0, "parent");
  assert.strictEqual(A.loadOrders().length, 1);
  assert.strictEqual(A.getLatestOrder().menuId, "m04");
  assert.strictEqual(A.getLatestOrder().orderedBy, "parent");
});
t("AC-V3-04", "카테고리는 라벨로만: categoryLabel 국·찌개→국과 찌개, 밥·면→밥과 국수, 데이터 값은 그대로", function () {
  assert.strictEqual(A.categoryLabel("국·찌개"), "국과 찌개");
  assert.strictEqual(A.categoryLabel("밥·면"), "밥과 국수");
  assert.strictEqual(A.categoryLabel("죽"), "죽");
  assert.deepStrictEqual(A.pamView(SAMPLE, [], T0).cards.map(function (c) { return c.categoryText; }), ["죽", "고기반찬"]);
  assert.strictEqual(menu("m01").category, "국·찌개");
});
t("AC-V3-06", "뒤로 이동표: pa-m→pa-1, pa-2→from, ch-1→ch-2, ch-3→ch-2, ch-4→ch-3, 없는 곳 null, 저장소 불변", function () {
  const s = fresh();
  A.saveSettings(SAMPLE, T0);
  const table = [["pa-m", "pa-1"], ["ch-1", "ch-2"], ["ch-3", "ch-2"], ["ch-4", "ch-3"], ["pa-1", null], ["pa-3", null], ["ch-2", null]];
  table.forEach(function (r) { assert.strictEqual(A.navTarget(r[0], "back"), r[1], r[0]); });
  assert.strictEqual(A.navTarget("pa-2", "back", "pa-1"), "pa-1");
  assert.strictEqual(A.navTarget("pa-2", "back", "pa-m"), "pa-m");
  assert.strictEqual(A.navTarget("pa-g", "back"), null);
  assert.strictEqual(A.navTarget("pa-c", "card"), null);
  [["pa-3", "ack", "pa-1"], ["pa-3", "restart", "pa-1"], ["ch-1", "save", "ch-2"], ["ch-2", "start", "ch-3"],
    ["ch-2", "edit", "ch-1"], ["ch-3", "card", "ch-4"], ["ch-4", "order", "ch-2"]].forEach(function (r) {
    assert.strictEqual(A.navTarget(r[0], r[1]), r[2], r.join(" "));
  });
  assert.strictEqual(s.getItem("neulbab_orders"), null);
});

/* 화면 모델이 만드는 모든 표시 문구 모으기 */
function shownTexts() {
  const out = [];
  const push = function (x) { if (typeof x === "string") out.push(x); };
  const walk = function (v) {
    if (Array.isArray(v)) v.forEach(walk);
    else if (v && typeof v === "object") Object.keys(v).forEach(function (k) { if (k !== "pic" && k !== "id" && k !== "testid" && k !== "cls" && k !== "action" && k !== "key" && k !== "state" && k !== "status" && k !== "orderedBy") walk(v[k]); });
    else push(v);
  };
  const o = function (extra) { return Object.assign({ createdAt: T0, menuId: "m01", menuName: "들깨미역국 정식", price: 8500, address: SAMPLE.address, payment: SAMPLE.payment }, extra); };
  [SAMPLE, NO_LIMIT, null].forEach(function (s) { walk(A.pa1View(s, [], T0)); if (s) walk(A.pamView(s, [], T0)); });
  walk(A.pa2View(menu("m01")));
  [0, 15, 25, 200].forEach(function (sec) {
    ["parent", "guardian"].forEach(function (who) {
      walk(A.pa3View(o({ orderedBy: who }), T0 + sec * SEC, false, SAMPLE));
      walk(A.pa3View(o({ orderedBy: who }), T0 + sec * SEC, true, SAMPLE));
      walk(A.childView(o({ orderedBy: who }), T0 + sec * SEC, SAMPLE));
    });
  });
  walk(A.pa3View(o({ cancelled: true }), T0, false, SAMPLE));
  walk(A.childView(o({ cancelled: true }), T0, SAMPLE));
  walk(A.childView(null, T0, SAMPLE));
  walk(A.ch2DetailView(o({}), SAMPLE));
  A.MENUS.forEach(function (m) { walk(A.ch4View(m, SAMPLE)); walk(A.reasonFor(m, SAMPLE)); });
  ["received", "cooking", "delivering", "arrived", "cancelled"].forEach(function (st) { walk(A.bannerText(st)); walk(A.statusLine(st)); });
  walk(A.STATUS_DESC);
  walk(A.TEXT);
  walk(A.validateSettings({}));
  return out;
}
t("AC-V3-15", "쉬운 말: 화면 모델 문구에 시연·가상 카드·가상 주소·(선택함)·' · '·' — '·[ ]·! 없음, paymentLabel·formatTime·bannerText 형식", function () {
  const texts = shownTexts();
  assert.ok(texts.length > 100, texts.length);
  const banned = ["시연", "가상 카드", "가상 주소", "(선택함)", " · ", " — ", "[", "]", "!"];
  texts.forEach(function (x) { banned.forEach(function (b) { assert.ok(x.indexOf(b) < 0, "'" + b + "' in '" + x + "'"); }); });
  assert.strictEqual(A.paymentLabel("가상 카드 A"), "등록한 첫째 카드");   // T50 D-05 (U7)
  assert.strictEqual(A.paymentLabel("가상 카드 B"), "등록한 둘째 카드");
  assert.strictEqual(A.tagLabel("부드러운음식"), "부드러운 음식");
  assert.strictEqual(A.formatTime(T0), "오후 12시 3분");
  assert.strictEqual(A.formatTime(new Date(2026, 9, 25, 12, 0).getTime()), "오후 12시");
  assert.strictEqual(A.formatTime(new Date(2026, 9, 25, 9, 30).getTime()), "오전 9시 30분");
  assert.strictEqual(A.reasonFor(menu("m01"), SAMPLE), "좋아하시는 국과 찌개 음식이에요");
});
t("AC-V3-16", "상태 이름 + 쉬운 설명: statusLine·STATUS_DESC 5개 상태 모두, 두 화면 모델에 이름이 든 문장 + 설명", function () {
  const line = { received: "지금은 접수 단계예요", cooking: "지금은 조리중 단계예요", delivering: "지금은 배달중 단계예요",
    arrived: "지금은 도착 단계예요", cancelled: "지금은 취소된 상태예요" };
  const desc = { received: "가게에서 주문을 받았어요", cooking: "가게에서 음식을 만들고 있어요",
    delivering: "배달하는 분이 음식을 가지고 가고 있어요", arrived: "음식이 문 앞에 도착했어요" };
  Object.keys(line).forEach(function (k) { assert.strictEqual(A.statusLine(k), line[k]); });
  Object.keys(desc).forEach(function (k) { assert.strictEqual(A.STATUS_DESC[k], desc[k]); });
  assert.ok(A.STATUS_DESC.cancelled);
  const o = { createdAt: T0, menuId: "m01", menuName: "들깨미역국 정식", price: 8500 };
  [[0, "received"], [15, "cooking"], [25, "delivering"], [200, "arrived"]].forEach(function (c) {
    const p = A.pa3View(o, T0 + c[0] * SEC, false, SAMPLE), ch = A.childView(o, T0 + c[0] * SEC, SAMPLE);
    [p, ch].forEach(function (v) {
      assert.strictEqual(v.status, c[1]);
      assert.ok(v.statusText.indexOf(A.STATUS_LABELS[c[1]]) >= 0);
      assert.strictEqual(v.statusDesc, desc[c[1]]);
    });
  });
});
t("AC-V3-17", "어르신 확인 화면 모델은 그림·메뉴명·가격·'자녀분 카드로 결제돼요'만 (주소·추천 이유 없음)", function () {
  const v = A.pa2View(menu("m01"));
  assert.deepStrictEqual(Object.keys(v).sort(), ["menuName", "payment", "pic", "priceText", "title"]);
  assert.strictEqual(v.payment, "자녀분 카드로 결제돼요");
  assert.strictEqual(v.priceText, "8,500원");
  assert.strictEqual(v.title, "이대로 주문할까요?");
});
t("AC-V3-20", "옮긴 정보는 보호자 화면에: CH-2 받는 곳·결제한 카드, CH-4 받는 곳·결제할 카드·추천 이유(reasonFor)", function () {
  const d = A.ch2DetailView({ address: "대전시 한빛구 행복로 12", payment: "가상 카드 A" }, SAMPLE);
  assert.deepStrictEqual(d, [{ label: "받는 곳", value: "대전시 한빛구 행복로 12" }, { label: "결제한 카드", value: "등록한 첫째 카드" }]);
  assert.strictEqual(A.ch2DetailView(null, SAMPLE)[0].value, SAMPLE.address);
  const v = A.ch4View(menu("m04"), SAMPLE);
  assert.deepStrictEqual(v.detail, [{ label: "받는 곳", value: SAMPLE.address }, { label: "결제할 카드", value: "등록한 첫째 카드" }]);
  assert.strictEqual(v.reason, A.reasonFor(menu("m04"), SAMPLE));
  assert.strictEqual(v.reason, "싱겁게 만든 음식이에요");
  assert.strictEqual(v.title, "어머님께 이대로 주문할까요?");
  assert.strictEqual(v.guide, "주문하면 어머님 화면에 큰 글씨로 알려 드려요");
});
t("AC-V3-21", "기능 보존(로직): 추천·다른 메뉴·취소·확인·대리 주문·주문자·배너·설정·초기화가 모두 동작", function () {
  const s = fresh();
  assert.ok(A.saveSettings(SAMPLE, T0).ok);
  assert.strictEqual(A.recommend(A.MENUS, A.loadSettings(), [], T0).length, 3);
  assert.strictEqual(A.moreMenus(A.MENUS, A.loadSettings(), [], T0).length, 2);
  A.createOrder(menu("m01"), A.loadSettings(), T0, "parent");
  assert.strictEqual(A.cancelOrder(T0 + 5 * SEC), true);
  A.createOrder(menu("m06"), A.loadSettings(), T0 + 10 * SEC, "guardian");
  assert.strictEqual(A.canGuardianOrder(A.loadOrders(), T0 + 20 * SEC), false);
  assert.ok(A.proxyNoticeText(A.getLatestOrder(), SAMPLE).indexOf("가자미조림 정식을") >= 0);
  assert.strictEqual(A.acknowledgeOrder(T0 + 300 * SEC), true);
  assert.strictEqual(A.parentStartScreen(A.loadSettings(), A.loadOrders()), "pa-1");
  assert.ok(A.bannerText("arrived"));
  A.resetAll();
  assert.strictEqual(s._m.size, 0);
});
t("AC-V3-22", "고를 수 있는 메뉴 수가 줄지 않음: recommend ∪ moreMenus = 필터 통과 메뉴 전체 (9개 이하일 때)", function () {
  [SAMPLE, Object.assign({}, NO_LIMIT, { allergies: ["대두"] }), Object.assign({}, NO_LIMIT, { requiredTags: ["고단백"] })].forEach(function (s) {
    const all = A.MENUS.filter(function (m) { return A.passesFilter(m, s); }).map(function (m) { return m.id; }).sort();
    assert.ok(all.length <= 9, all.length);
    const got = ids(A.recommend(A.MENUS, s, [], T0)).concat(ids(A.moreMenus(A.MENUS, s, [], T0))).sort();
    assert.deepStrictEqual(got, all);
  });
});

process.exitCode = fail ? 1 : 0;
