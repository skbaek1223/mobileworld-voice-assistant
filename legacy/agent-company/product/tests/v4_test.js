/* 밥마중 v4 동작 테스트 (H 건강 맞춤 · P 플랫폼 어댑터 · AB 디자인 · L 로그인).
 * mock_api.js 와 adapters/*.js 의 함수를 node 로 실제 실행해 결과를 확인한다(코드 문자열 검사 아님).
 * 출력 형식은 logic_test.js 와 같다 ("AC-V4-xx ok: ..."). run_tests.py 가 호출한다. */
"use strict";
const path = require("path");
const fs = require("fs");
const assert = require("assert");

const APP = path.join(__dirname, "..", "app");
const A = require(path.join(APP, "mock_api.js"));
const AD = {};
["pa", "pb", "pc"].forEach(function (id) { AD[id] = A.registerAdapter(require(path.join(APP, "adapters", id + ".js"))); });

let fail = 0;
function t(ac, name, fn) {
  try { fn(); console.log(ac + " ok: " + name); }
  catch (e) { fail++; console.log(ac + " FAIL: " + name + " — " + (e && e.message ? e.message.split("\n")[0] : e)); }
}
function memStorage() {
  const m = new Map();
  return {
    get length() { return m.size; },
    key: function (i) { return Array.from(m.keys())[i] || null; },
    getItem: function (k) { return m.has(k) ? m.get(k) : null; },
    setItem: function (k, v) { m.set(k, String(v)); },
    removeItem: function (k) { m.delete(k); },
    dump: function () { return JSON.stringify(Array.from(m.entries()).sort()); }
  };
}
function fresh() { const s = memStorage(); A.setStorage(s); return s; }
const json = function (rel) { return JSON.parse(fs.readFileSync(path.join(APP, "data", rel), "utf8")); };
const ids = function (list) { return list.map(function (m) { return m.id; }); };
const MENUS = json("menus.json"), NUT = json("nutrition.json"), RULES = json("health_rules.json");
const PLAT = json("platforms.json"), DEMO = json("demo_accounts.json"), SAMPLE = json("sample_settings.json");
const OPEN = { address: "지어낸 주소", payment: "가상 카드 A", preferredCategories: [], allergies: [], requiredTags: [], preferredTags: [] };
const T0 = new Date(2026, 10, 5, 12, 3, 0).getTime();
const COND = RULES.conditions.map(function (c) { return c.id; });
const KEYS5 = ["kcal", "sodium_mg", "sugars_g", "protein_g", "potassium_mg"];
function withC(s, c) { return Object.assign({}, s, { healthConditions: c }); }
function combos(list) {
  const out = [];
  for (let mask = 1; mask < (1 << list.length); mask++) out.push(list.filter(function (_, i) { return mask & (1 << i); }));
  return out;
}

/* ---------------- 내장값 = 파일값 ---------------- */
t("AC-V4-01", "내장 NUTRITION·HEALTH_RULES·PLATFORMS·DEMO_ACCOUNTS·SAMPLE_SETTINGS 가 data/*.json 과 같다", function () {
  assert.deepStrictEqual(A.NUTRITION, NUT);
  assert.deepStrictEqual(A.HEALTH_RULES, RULES);
  assert.deepStrictEqual(A.PLATFORMS, PLAT.platforms);
  assert.deepStrictEqual(A.DEMO_ACCOUNTS, DEMO);
  assert.deepStrictEqual(A.SAMPLE_SETTINGS, SAMPLE);
  assert.deepStrictEqual(A.MENUS, MENUS);
});

t("AC-V4-01", "모든 메뉴에 영양 5항목(숫자 또는 null)·basis·http 출처", function () {
  MENUS.forEach(function (m) {
    const e = NUT.menus[m.id];
    assert.ok(e, m.id);
    KEYS5.forEach(function (k) { assert.ok(k in e && (e[k] === null || typeof e[k] === "number"), m.id + " " + k); });
    assert.ok(String(e.basis || "").trim(), m.id + " basis");
    assert.ok((e.sources || []).some(function (s) { return /^https?:\/\//.test(s.url); }), m.id + " url");
  });
});

t("AC-V4-02", "질환 3개 이상, id·label·note·limits(5키 중, max/min 숫자)·requireTags·http 출처", function () {
  assert.ok(RULES.conditions.length >= 3);
  RULES.conditions.forEach(function (c) {
    ["id", "label", "note"].forEach(function (k) { assert.ok(String(c[k] || "").trim(), c.id + " " + k); });
    assert.ok(Array.isArray(c.requireTags), c.id);
    Object.keys(c.limits).forEach(function (k) {
      assert.ok(KEYS5.indexOf(k) >= 0, k);
      assert.ok(typeof c.limits[k].max === "number" || typeof c.limits[k].min === "number", c.id + " " + k);
    });
    assert.ok(c.sources.some(function (s) { return /^https?:\/\//.test(s.url); }), c.id);
  });
});

/* ---------------- H 건강 맞춤 ---------------- */
t("AC-V4-03", "안전: sample·제한 없는 설정 × 조건 15조합마다 recommend·moreMenus·candidateList 의 모든 메뉴가 기준을 넘지 않음", function () {
  let n = 0;
  [SAMPLE, OPEN].forEach(function (base) {
    combos(COND).forEach(function (cs) {
      const s = withC(base, cs);
      const all = A.recommend(MENUS, s, [], T0).concat(A.moreMenus(MENUS, s, [], T0), A.candidateList(MENUS, s, [], T0));
      all.forEach(function (m) {
        n++;
        assert.ok(A.meetsHealth(m, cs), m.id + " " + cs);
        cs.forEach(function (cid) {
          const c = RULES.conditions.find(function (x) { return x.id === cid; });
          Object.keys(c.limits).forEach(function (k) {
            const v = NUT.menus[m.id][k];
            assert.ok(typeof v === "number", m.id + " " + k + " null");
            if (typeof c.limits[k].max === "number") assert.ok(v <= c.limits[k].max, m.id + " " + k + "=" + v);
            if (typeof c.limits[k].min === "number") assert.ok(v >= c.limits[k].min, m.id + " " + k + "=" + v);
          });
          c.requireTags.forEach(function (tag) { assert.ok(m.nutritionTags.indexOf(tag) >= 0, m.id + " " + tag); });
        });
      });
    });
  });
  assert.ok(n > 30, n);
});

t("AC-V4-04", "null 값·영양 정보 없는 메뉴는 제외: m04 고혈압, m05 당뇨, 픽스처 m99 → healthCheck result unknown", function () {
  const m04 = MENUS.find(function (m) { return m.id === "m04"; });
  const m05 = MENUS.find(function (m) { return m.id === "m05"; });
  const r = A.healthCheck(m04, ["hypertension"]);
  assert.strictEqual(r.ok, false);
  assert.strictEqual(r.items[0].result, "unknown");
  assert.ok(ids(A.recommend(MENUS, withC(OPEN, ["hypertension"]), [], T0)).indexOf("m04") < 0);
  assert.ok(ids(A.moreMenus(MENUS, withC(OPEN, ["diabetes"]), [], T0)).indexOf("m05") < 0);
  assert.ok(ids(A.recommend(MENUS, withC(OPEN, ["diabetes"]), [], T0)).indexOf("m05") < 0);
  const fx = { id: "m99", name: "픽스처", category: "죽", price: 1, nutritionTags: ["부드러운음식"], allergens: [], available: true };
  assert.strictEqual(A.meetsHealth(fx, ["kidney"]), false);
  assert.strictEqual(A.meetsHealth(fx, ["chewing"]), true);   // limits 없는 조건은 태그만 본다
  assert.strictEqual(A.healthCheck(m04, ["chewing"]).ok, true);
});

t("AC-V4-05", "완화 금지: 조건을 지키는 메뉴가 0개면 recommend=[]·moreMenus=[]·pa1View 빈 화면(다른 메뉴·건강 안내 없음)", function () {
  const strict = { conditions: [{ id: "x", label: "엄격", note: "엄격하게 골랐어요", limits: { sodium_mg: { max: 1 } }, requireTags: [], sources: [] }] };
  MENUS.forEach(function (m) { assert.strictEqual(A.meetsHealth(m, ["x"], strict), false); });
  // 실제 규칙 조합: 고혈압 + 소불고기만 남게 하는 설정에서 알레르기로 지우면 0개
  const s = withC(Object.assign({}, OPEN, { allergies: ["대두", "밀", "고등어"], requiredTags: ["고단백"] }), ["hypertension", "chewing"]);
  assert.deepStrictEqual(A.recommend(MENUS, s, [], T0), []);
  assert.deepStrictEqual(A.moreMenus(MENUS, s, [], T0), []);
  const v = A.pa1View(s, [], T0);
  assert.ok(v.empty && !v.showMore && v.healthNote === "", JSON.stringify(v));
});

t("AC-V4-06", "기대값: sample + 고혈압 [m01,m08] / 당뇨 [m01,m02,m08] / 콩팥 [m01,m08] / 씹기 [m01,m06,m04] / 넷 다 [m01], 조건 없음 = v3", function () {
  const exp = { hypertension: ["m01", "m08"], diabetes: ["m01", "m02", "m08"], kidney: ["m01", "m08"], chewing: ["m01", "m06", "m04"] };
  Object.keys(exp).forEach(function (c) { assert.deepStrictEqual(ids(A.recommend(MENUS, withC(SAMPLE, [c]), [], T0)), exp[c], c); });
  assert.deepStrictEqual(ids(A.recommend(MENUS, withC(SAMPLE, COND), [], T0)), ["m01"]);
  assert.deepStrictEqual(ids(A.recommend(MENUS, SAMPLE, [], T0)), ["m01", "m06", "m02"]);
  assert.deepStrictEqual(ids(A.recommend(MENUS, withC(SAMPLE, []), [], T0)), ["m01", "m06", "m02"]);
  assert.deepStrictEqual(ids(A.moreMenus(MENUS, SAMPLE, [], T0)), ["m04", "m08"]);
});

t("AC-V4-07", "saveSettings → loadSettings 에 healthConditions(고른 id, 모르는 id 제외)·platform 이 남는다", function () {
  fresh();
  const r = A.saveSettings(Object.assign({}, OPEN, { healthConditions: ["kidney", "diabetes", "nope"], platform: "pc" }), T0);
  assert.ok(r.ok);
  const s = A.loadSettings();
  assert.deepStrictEqual(s.healthConditions, ["kidney", "diabetes"]);
  assert.strictEqual(s.platform, "pc");
});

t("AC-V4-08", "healthNoteText: 0개 '' / 1개 그 note / 2개 이상 '건강을 생각해서 골랐어요', pa1View.healthNote", function () {
  assert.strictEqual(A.healthNoteText(SAMPLE), "");
  assert.strictEqual(A.healthNoteText(withC(SAMPLE, ["hypertension"])), RULES.conditions[0].note);
  assert.strictEqual(A.healthNoteText(withC(SAMPLE, ["hypertension", "chewing"])), "건강을 생각해서 골랐어요");
  assert.strictEqual(A.pa1View(withC(SAMPLE, ["hypertension"]), [], T0).healthNote, RULES.conditions[0].note);
  assert.strictEqual(A.bCardView(withC(SAMPLE, ["hypertension"]), [], T0, 0).healthNote, RULES.conditions[0].note);
});

t("AC-V4-10", "(T50 D-02) 어르신 첫 화면 모델: 건강 안내가 있으면 healthDisclaimer = '의사·영양사 상담을 대신하지 않아요', 없으면 ''", function () {
  const hv = A.pa1View(withC(SAMPLE, ["hypertension"]), [], T0);
  assert.ok(hv.healthNote && hv.healthDisclaimer === "의사·영양사 상담을 대신하지 않아요", JSON.stringify(hv));
  assert.strictEqual(A.pa1View(SAMPLE, [], T0).healthDisclaimer, "");
  assert.strictEqual(A.bCardView(withC(SAMPLE, ["hypertension"]), [], T0, 0).healthDisclaimer, A.HEALTH_DISCLAIMER);
  assert.strictEqual(A.bCardView(SAMPLE, [], T0, 0).healthDisclaimer, "");
  const html = fs.readFileSync(path.join(APP, "parent.html"), "utf8");
  assert.ok(/data-testid="health-disclaimer-parent"[^>]*hidden/.test(html));
});

t("AC-V4-06", "(T50 D-04) 다른 메뉴가 없으면 moreNote 안내(건강 조건 → 건강 문구), 보이는 카드는 여전히 기준 이내(완화 없음)", function () {
  const s = withC(SAMPLE, ["hypertension"]);
  const v = A.pa1View(s, [], T0);
  assert.strictEqual(v.showMore, false, "샘플+고혈압은 다른 메뉴 0개(QA 확인값)");
  assert.strictEqual(v.moreNote, "건강을 생각해서 고른 메뉴만 보여 드려요");
  assert.deepStrictEqual(A.moreMenus(A.MENUS, s, [], T0), []);
  v.cards.forEach(function (c) { assert.ok(A.meetsHealth(A.MENUS.find(function (m) { return m.id === c.id; }), ["hypertension"]), c.id); });
  const free = A.pa1View(OPEN, [], T0);
  assert.ok(free.showMore && free.moreNote === "", JSON.stringify(free.moreNote));
  const noMore = A.pa1View(Object.assign({}, OPEN, { allergies: ["대두", "밀", "고등어", "새우", "게", "달걀", "우유"] }), [], T0);
  if (noMore.cards.length && !noMore.showMore) assert.strictEqual(noMore.moreNote, "지금 고르실 수 있는 메뉴는 여기 있는 것뿐이에요");
});

t("AC-V4-L19", "(T50 D-03) 호칭을 고르지 않은 설정: 대리 주문 알림이 '자녀분이 …', 고르면 그 호칭", function () {
  const o = { createdAt: T0, menuId: "m01", menuName: "들깨미역국 정식", price: 8500, orderedBy: "guardian" };
  assert.ok(A.proxyNoticeText(o, SAMPLE).indexOf("자녀분이 ") === 0, A.proxyNoticeText(o, SAMPLE));
  assert.ok(A.proxyNoticeText(o, Object.assign({}, SAMPLE, { guardianTitle: "아드님" })).indexOf("아드님이 ") === 0);
  assert.ok(A.pa3View(o, T0, false, SAMPLE).proxyNotice.indexOf("따님") < 0);
});

t("AC-V4-09", "nutritionRows 5줄(정수 kcal·mg, 소수 한 자리 g, null → 모름), nutritionItems 판매 중 메뉴 전부 + 조건 결과 문구", function () {
  assert.deepStrictEqual(A.nutritionRows("m01").map(function (r) { return r.label + " " + r.text; }),
    ["열량 265kcal", "나트륨 666mg", "당류 0.1g", "단백질 5.1g", "칼륨 63mg"]);
  assert.strictEqual(A.nutritionRows("m04")[1].text, "모름");
  const items = A.nutritionItems(withC(SAMPLE, ["hypertension", "chewing"]));
  assert.deepStrictEqual(items.map(function (i) { return i.id; }), MENUS.filter(function (m) { return m.available; }).map(function (m) { return m.id; }));
  const m02 = items.find(function (i) { return i.id === "m02"; });
  assert.deepStrictEqual(m02.results.map(function (r) { return r.text; }),
    ["혈압이 높아요: 기준보다 많아요", "씹기가 힘드세요: 부드러운 음식이 아니라서 빼 두었어요"]);
  const m04 = items.find(function (i) { return i.id === "m04"; });
  assert.strictEqual(m04.results[0].text, "혈압이 높아요: 정보가 없어서 빼 두었어요");
  assert.strictEqual(items[0].results[0].text, "혈압이 높아요: 기준에 맞아요");
  assert.ok(items.every(function (i) { return i.sources.length && i.basis; }));
});

t("AC-V4-10", "건강 문구에 효과 주장 낱말(좋아요·치료·예방·낫·개선·관리해 드려요) 없음", function () {
  // 조건 label("콩팥이 안 좋아요")은 상태를 말하는 이름이라 제외하고, 앱이 만드는 안내·결과 문구만 본다
  const texts = RULES.conditions.map(function (c) { return c.note; })
    .concat([A.HEALTH_DISCLAIMER, A.healthNoteText(withC(SAMPLE, COND))]);
  A.nutritionItems(withC(SAMPLE, COND)).forEach(function (i) {
    i.results.forEach(function (r) { texts.push(r.text.slice(r.label.length)); });
  });
  texts.forEach(function (x) {
    ["좋아요", "치료", "예방", "낫", "개선", "관리해 드려요"].forEach(function (b) { assert.ok(x.indexOf(b) < 0, x); });
  });
  assert.strictEqual(A.HEALTH_DISCLAIMER, "의사·영양사 상담을 대신하지 않아요");
});

/* ---------------- P 플랫폼 어댑터 ---------------- */
t("AC-V4-13", "플랫폼 3개(가/나/다 배달앱), 어댑터 파일 존재, 앱 파일에 실제 플랫폼 이름 없음", function () {
  assert.deepStrictEqual(PLAT.platforms.map(function (p) { return p.id + ":" + p.label; }), ["pa:가 배달앱", "pb:나 배달앱", "pc:다 배달앱"]);
  PLAT.platforms.forEach(function (p) { assert.ok(fs.existsSync(path.join(APP, p.adapter)), p.adapter); });
  const bad = ["배달의민족", "배민", "쿠팡", "요기요", "땡겨요", "baemin", "coupang", "yogiyo"];
  (function walk(dir) {
    fs.readdirSync(dir).forEach(function (f) {
      const p = path.join(dir, f);
      if (fs.statSync(p).isDirectory()) return walk(p);
      if (!/\.(html|js|json|svg|css|webmanifest)$/.test(f)) return;
      const text = fs.readFileSync(p, "utf8").toLowerCase();
      bad.forEach(function (b) { assert.ok(text.indexOf(b) < 0, path.relative(APP, p) + ": " + b); });
    });
  })(APP);
});

t("AC-V4-14", "세 어댑터 공통 인터페이스 호출 가능, getMenus = menus.json 판매 중 메뉴의 id·이름·가격", function () {
  const sold = MENUS.filter(function (m) { return m.available; }).map(function (m) { return { menuId: m.id, name: m.name, price: m.price }; });
  Object.keys(AD).forEach(function (id) {
    const a = AD[id];
    assert.strictEqual(a.id, id);
    assert.ok(a.label);
    ["getMenus", "createOrder", "getStatus", "cancelOrder"].forEach(function (f) { assert.strictEqual(typeof a[f], "function", id + f); });
    ["listMenus", "placeOrder", "fetchStatus", "cancel"].forEach(function (f) { assert.strictEqual(typeof a.raw[f], "function", id + f); });
    assert.deepStrictEqual(a.getMenus(), sold, id);
    const o = { createdAt: T0, platformOrderId: a.createOrder({ menuId: "m01", price: 8500, createdAt: T0 }).platformOrderId };
    assert.ok(a.raw.fetchStatus(id === "pa" ? { createdAt: T0 } : { createdAt: T0 }, T0, A.STATUS_TIMES_SEC));
    assert.ok(a.raw.cancel({ createdAt: T0 }, T0, A.STATUS_TIMES_SEC));
    assert.ok(a.raw.listMenus());
    assert.strictEqual(a.getStatus(o, T0, A.STATUS_TIMES_SEC), "received");
  });
});

t("AC-V4-15", "원래 형식은 서로 다르고 정규화 결과는 같은 형식, 주문번호 형식·결정성", function () {
  const req = { menuId: "m01", price: 8500, createdAt: T0 };
  const shape = function (x) { return JSON.stringify(Array.isArray(x) ? ["[]"] : Object.keys(x).sort()); };
  ["listMenus", "placeOrder"].forEach(function (f) {
    const s = Object.keys(AD).map(function (id) { return shape(f === "listMenus" ? AD[id].raw.listMenus() : AD[id].raw.placeOrder(req)); });
    assert.strictEqual(new Set(s).size, 3, f + " " + s);
  });
  const st = Object.keys(AD).map(function (id) { return shape(AD[id].raw.fetchStatus({ createdAt: T0, canceled: false, order_id: 1 }, T0, A.STATUS_TIMES_SEC)); });
  assert.strictEqual(new Set(st).size, 3, st);
  const re = { pa: /^PA-\d+$/, pb: /^\d+$/, pc: /^nc_[0-9a-z]+$/ };
  Object.keys(AD).forEach(function (id) {
    const a = AD[id].createOrder(req), b = AD[id].createOrder(req);
    assert.deepStrictEqual(Object.keys(a), ["platformOrderId"]);
    assert.ok(re[id].test(a.platformOrderId), a.platformOrderId);
    assert.strictEqual(a.platformOrderId, b.platformOrderId);
  });
  assert.throws(function () { AD.pb.createOrder({ menuId: "m10", price: 8000, createdAt: T0 }); });
});

t("AC-V4-16", "어댑터 getStatus = mock_api getStatus (경계 초·취소), cancelOrder 는 접수일 때만 ok, 어댑터에 시각 상수 없음", function () {
  const secs = [0, 9.9, 10, 19.9, 20, 29.9, 30, 9999];
  Object.keys(AD).forEach(function (id) {
    const a = AD[id];
    const base = { createdAt: T0, platformOrderId: a.createOrder({ menuId: "m01", price: 8500, createdAt: T0 }).platformOrderId };
    secs.forEach(function (e) {
      const now = T0 + e * 1000;
      assert.strictEqual(a.getStatus(base, now, A.STATUS_TIMES_SEC), A.getStatus(base, now), id + " " + e);
      assert.strictEqual(a.cancelOrder(base, now, A.STATUS_TIMES_SEC).ok, A.getStatus(base, now) === "received", id + " cancel " + e);
    });
    const c = Object.assign({}, base, { cancelled: true, cancelledAt: T0 + 1000 });
    assert.strictEqual(a.getStatus(c, T0 + 5000, A.STATUS_TIMES_SEC), "cancelled");
    assert.strictEqual(a.cancelOrder(c, T0 + 2000, A.STATUS_TIMES_SEC).ok, false);
    const src = fs.readFileSync(path.join(APP, "adapters", id + ".js"), "utf8");
    assert.ok(!/\[\s*0\s*,\s*10\s*,\s*20\s*,\s*30\s*\]/.test(src), id + " 시각 상수");
  });
});

t("AC-V4-17", "createOrder(본인·대리) 가 platform·platformOrderId 를 남김, 없음·모르는 id → pa, 어댑터 실패면 저장 안 함", function () {
  fresh();
  const m01 = MENUS[0];
  ["pa", "pb", "pc"].forEach(function (p, i) {
    const o = A.createOrder(m01, Object.assign({}, SAMPLE, { platform: p }), T0 + i, i % 2 ? "guardian" : "parent");
    assert.strictEqual(o.platform, p);
    assert.strictEqual(o.platformOrderId, AD[p].createOrder({ menuId: "m01", price: 8500, createdAt: T0 + i }).platformOrderId);
  });
  assert.strictEqual(A.createOrder(m01, SAMPLE, T0 + 10, "parent").platform, "pa");
  assert.strictEqual(A.createOrder(m01, Object.assign({}, SAMPLE, { platform: "zz" }), T0 + 11, "parent").platform, "pa");
  const n = A.loadOrders().length;
  const m10 = MENUS.find(function (m) { return m.id === "m10"; });
  assert.throws(function () { A.createOrder(m10, Object.assign({}, SAMPLE, { platform: "pc" }), T0 + 12, "parent"); });
  assert.strictEqual(A.loadOrders().length, n);
  // 취소는 어댑터가 받아 줘야 한다 (접수일 때만)
  A.createOrder(m01, Object.assign({}, SAMPLE, { platform: "pb" }), T0 + 100000, "parent");
  assert.strictEqual(A.cancelOrder(T0 + 100000 + 15000), false);
  assert.strictEqual(A.cancelOrder(T0 + 100000 + 3000), true);
  assert.strictEqual(A.getLatestOrder().cancelled, true);
});

t("AC-V4-19", "platformText: '나 배달앱으로 주문했어요', platform 없음 → '주문한 배달앱 정보가 없어요'", function () {
  assert.strictEqual(A.platformText({ platform: "pa" }), "가 배달앱으로 주문했어요");
  assert.strictEqual(A.platformText({ platform: "pb" }), "나 배달앱으로 주문했어요");
  assert.strictEqual(A.platformText({}), "주문한 배달앱 정보가 없어요");
  assert.strictEqual(A.getPlatform({}).id, "pa");
  assert.throws(function () { A.getAdapter("zz"); });
});

/* ---------------- AB ---------------- */
t("AC-V4-21", "variantFromSearch·getVariant: b 만 b, 그 외 a / 저장하지 않을 값은 null", function () {
  assert.strictEqual(A.variantFromSearch("?variant=b"), "b");
  assert.strictEqual(A.variantFromSearch("?x=1&variant=a"), "a");
  assert.strictEqual(A.variantFromSearch("?variant=c"), null);
  assert.strictEqual(A.variantFromSearch(""), null);
  const s = fresh();
  assert.strictEqual(A.getVariant(), "a");
  s.setItem("neulbab_variant", "b");
  assert.strictEqual(A.getVariant(), "b");
  s.setItem("neulbab_variant", "B");
  assert.strictEqual(A.getVariant(), "a");
});

t("AC-V4-24", "candidateList = recommend ++ moreMenus (sample [m01,m06,m02,m04,m08]), B안 이동·위치 문구, 메뉴 집합 = A안", function () {
  assert.deepStrictEqual(ids(A.candidateList(MENUS, SAMPLE, [], T0)), ["m01", "m06", "m02", "m04", "m08"]);
  assert.strictEqual(A.positionText(0, 5), "메뉴 5개 중 1번째예요");
  assert.strictEqual(A.navTarget("pa-m", "more", 2, "b"), "pa-m");
  assert.strictEqual(A.navTarget("pa-m", "back", 3, "b"), "pa-m");
  assert.strictEqual(A.navTarget("pa-m", "back", 1, "b"), "pa-1");
  assert.strictEqual(A.navTarget("pa-m", "back"), "pa-1");      // A안 그대로
  assert.strictEqual(A.navTarget("pa-1", "more", null, "b"), "pa-m");
  const v4 = A.bCardView(SAMPLE, [], T0, 4);
  assert.ok(v4.isLast && v4.card.id === "m08" && v4.position === "메뉴 5개 중 5번째예요");
  assert.strictEqual(A.bCardView(SAMPLE, [], T0, 99).i, 4);
  const aSet = ids(A.recommend(MENUS, SAMPLE, [], T0)).concat(ids(A.moreMenus(MENUS, SAMPLE, [], T0))).sort();
  assert.deepStrictEqual(ids(A.candidateList(MENUS, SAMPLE, [], T0)).sort(), aSet);
});

/* ---------------- L 로그인 ---------------- */
t("AC-V4-L01", "demo_accounts.json 형식, 가족 번호 6자리 숫자, 내장 DEMO_ACCOUNTS 와 같음", function () {
  assert.ok(DEMO.guardian.id && DEMO.guardian.password && DEMO.guardian.name && DEMO.parent.name);
  assert.ok(/^\d{6}$/.test(DEMO.parent.familyCode));
  assert.deepStrictEqual(A.DEMO_ACCOUNTS, DEMO);
});

t("AC-V4-L02", "세션: 로그인은 다른 역할을 지우지 않음(같은 가족), logout 은 그 역할만, 둘 다 없으면 키 삭제", function () {
  const s = fresh();
  A.loginGuardian(A.findAccount(DEMO.guardian.id), T0);
  A.loginParent(DEMO.parent.familyCode, T0 + 1);
  const ss = A.getSession();
  assert.deepStrictEqual(ss.guardian, { id: "demo" });
  assert.deepStrictEqual(ss.parent, { familyCode: DEMO.parent.familyCode });
  assert.strictEqual(ss.loggedInAt, T0 + 1);
  A.logout("guardian");
  assert.ok(!A.getSession().guardian && A.getSession().parent);
  A.logout("parent");
  assert.strictEqual(s.getItem("neulbab_session"), null);
});

t("AC-V4-L03", "guardRedirect 표 (index·parent·child·login·signup)", function () {
  const G = { guardian: { id: "demo" } }, P = { parent: { familyCode: "246810" } }, B = Object.assign({}, G, P);
  assert.strictEqual(A.guardRedirect("index", B), null);
  assert.strictEqual(A.guardRedirect("index", G), "child.html");
  assert.strictEqual(A.guardRedirect("index", P), "parent.html");
  assert.strictEqual(A.guardRedirect("index", {}), "login.html");
  assert.strictEqual(A.guardRedirect("index", null), "login.html");
  assert.strictEqual(A.guardRedirect("parent", G), "login.html");
  assert.strictEqual(A.guardRedirect("parent", P), null);
  assert.strictEqual(A.guardRedirect("child", P), "login.html");
  assert.strictEqual(A.guardRedirect("child", G), null);
  assert.strictEqual(A.guardRedirect("login", {}), null);
  assert.strictEqual(A.guardRedirect("signup", {}), null);
  assert.strictEqual(A.guardRedirect("login", B), null);
});

t("AC-V4-L05", "activateFamily: 빈 저장소+데모 → SAMPLE(+familyCode), A→B→A 복원, 같은 번호면 그대로, familyCode 없는 설정은 데모", function () {
  const s = fresh();
  A.activateFamily(DEMO.parent.familyCode);
  assert.deepStrictEqual(A.loadSettings(), Object.assign({}, SAMPLE, { familyCode: DEMO.parent.familyCode }));
  A.createOrder(MENUS[0], A.loadSettings(), T0, "parent");
  const before = s.dump();
  assert.strictEqual(A.activateFamily(DEMO.parent.familyCode), false);
  assert.strictEqual(s.dump(), before);
  A.activateFamily("217204");
  assert.strictEqual(A.loadSettings(), null);
  assert.deepStrictEqual(A.loadOrders(), []);
  A.saveSettings(Object.assign({}, OPEN, { parentName: "아버지" }), T0);
  assert.strictEqual(A.loadSettings().familyCode, "217204");
  A.activateFamily(DEMO.parent.familyCode);
  assert.strictEqual(A.loadSettings().parentName, "어머니");
  assert.strictEqual(A.loadOrders().length, 1);
  A.activateFamily("217204");
  assert.strictEqual(A.loadSettings().parentName, "아버지");
  fresh();
  A.saveSettings(OPEN, T0);
  assert.strictEqual(A.currentFamily(), DEMO.parent.familyCode);
});

t("AC-V4-L08", "checkGuardianLogin: 빈칸 empty, 틀림 mismatch, 데모 ok(대소문자·공백 무시), 새 계정은 해시 비교, 문구", function () {
  assert.deepStrictEqual(A.checkGuardianLogin("", "", [], DEMO), { ok: false, error: "empty" });
  assert.deepStrictEqual(A.checkGuardianLogin("demo", "demo1234x", [], DEMO), { ok: false, error: "mismatch" });
  const r = A.checkGuardianLogin(" DEMO ", "demo1234", [], DEMO);
  assert.ok(r.ok && r.account.familyCode === DEMO.parent.familyCode);
  const acc = [{ id: "mina01", passwordHash: A.mockHash("abcd"), familyCode: "217204" }];
  assert.ok(A.checkGuardianLogin("mina01", "abcd", acc, DEMO).ok);
  assert.strictEqual(A.checkGuardianLogin("mina01", "abce", acc, DEMO).ok, false);
  assert.strictEqual(A.LOGIN_TEXT.mismatch, "아이디나 비밀번호가 맞지 않아요. 다시 확인해 주세요");
  assert.strictEqual(A.LOGIN_TEXT.empty, "아이디와 비밀번호를 넣어 주세요");
  assert.strictEqual(A.mockHash("abcd"), A.mockHash("abcd"));
  assert.ok(/^[0-9a-f]{8}$/.test(A.mockHash("abcd")));
});

t("AC-V4-L09", "checkFamilyCode: 6자리 아니면 short, 모르는 번호 mismatch, 데모·가입 번호 ok", function () {
  assert.strictEqual(A.checkFamilyCode("24681", [], DEMO).error, "short");
  assert.strictEqual(A.checkFamilyCode("24681a", [], DEMO).error, "short");
  assert.strictEqual(A.checkFamilyCode("111111", [], DEMO).error, "mismatch");
  assert.deepStrictEqual(A.checkFamilyCode("246810", [], DEMO), { ok: true, familyCode: "246810" });
  assert.ok(A.checkFamilyCode("217204", [{ familyCode: "217204" }], DEMO).ok);
});

t("AC-V4-L13", "validateSignup: 빈 이름·아이디 형식·중복(demo 포함)·짧은 비밀번호 문구", function () {
  const e = A.validateSignup({ name: "", id: "AB", password: "12" }, [], DEMO).errors;
  assert.deepStrictEqual(e, { name: "이름을 넣어 주세요", id: "아이디는 영어 소문자와 숫자로 4~12자예요", password: "비밀번호는 4자 이상이에요" });
  assert.strictEqual(A.validateSignup({ name: "민아", id: "demo", password: "1234" }, [], DEMO).errors.id, "이미 있는 아이디예요. 다른 아이디를 넣어 주세요");
  assert.strictEqual(A.validateSignup({ name: "민아", id: "mina01", password: "1234" }, [{ id: "mina01" }], DEMO).ok, false);
  assert.strictEqual(A.validateSignup({ name: "민아", id: "mina01", password: "1234" }, [], DEMO).ok, true);
});

t("AC-V4-L14", "issueFamilyCode: ([],1761271317204)=217204, 겹치면 +1, 데모 번호 피함, 999999 다음 100000", function () {
  assert.strictEqual(A.issueFamilyCode([], 1761271317204), "217204");
  assert.strictEqual(A.issueFamilyCode(["217204"], 1761271317204), "217205");
  const t1 = 146810;  // 100000 + 146810 = 246810 (데모)
  assert.strictEqual(A.issueFamilyCode([], t1), "246811");
  assert.strictEqual(A.issueFamilyCode(["999999"], 899999), "100000");
  assert.strictEqual(A.familyCodeText("217204"), "217 204");
});

t("AC-V4-L15", "새 계정 흐름: 가입 → 설정 없음 → 저장 → 로그아웃 → 다시 로그인 → 어르신 새 번호 → 그 설정으로 추천, 비밀번호 원문 없음", function () {
  const s = fresh();
  const r = A.registerAccount({ name: "민아", id: "Mina01", password: "pw1234" }, "아버지", 1761271317204);
  assert.ok(r.ok && r.account.familyCode === "217204");
  assert.strictEqual(A.loadSettings(), null);   // 첫 설정으로 간다
  assert.deepStrictEqual(A.getSession().guardian, { id: "mina01" });
  A.saveSettings(Object.assign({}, OPEN, { parentName: "아버지", preferredCategories: ["죽"], healthConditions: ["chewing"] }), T0);
  A.logout("guardian");
  const lg = A.checkGuardianLogin("mina01", "pw1234", A.loadAccounts(), DEMO);
  assert.ok(lg.ok);
  A.loginGuardian(lg.account, T0 + 1);
  const pc = A.checkFamilyCode("217204", A.loadAccounts(), DEMO);
  assert.ok(pc.ok);
  A.loginParent(pc.familyCode, T0 + 2);
  const ses = A.getSession();
  assert.ok(ses.guardian && ses.parent.familyCode === "217204");
  assert.strictEqual(A.loadSettings().parentName, "아버지");
  const rec = A.recommend(MENUS, A.loadSettings(), A.loadOrders(), T0);
  assert.ok(rec.length > 0 && rec[0].category === "죽", ids(rec));   // 그 가족 설정(죽 선호·씹기)으로 고름
  assert.ok(rec.every(function (m) { return m.nutritionTags.indexOf("부드러운음식") >= 0; }), ids(rec));
  assert.ok(s.getItem("neulbab_accounts").indexOf("pw1234") < 0);
  // 데모 가족으로 어르신 로그인하면 다른 가족 보호자 세션은 지운다
  A.loginParent(DEMO.parent.familyCode, T0 + 3);
  assert.ok(!A.getSession().guardian);
  assert.strictEqual(A.loadSettings().parentName, "어머니");
});

t("AC-V4-L18", "orderHistory: 최근 것 먼저, 상태 이름·설명·시각 문구", function () {
  const orders = [{ id: "o1", menuId: "m01", menuName: "들깨미역국 정식", createdAt: T0 - 3600000 },
    { id: "o2", menuId: "m02", menuName: "고등어구이 정식", createdAt: T0, cancelled: true, cancelledAt: T0 + 1000 }];
  const h = A.orderHistory(orders, T0 + 5000);
  assert.deepStrictEqual(h.map(function (x) { return x.order.id; }), ["o2", "o1"]);
  assert.strictEqual(h[0].statusLabel, "취소했어요");
  assert.strictEqual(h[1].statusLabel, "도착");
  assert.strictEqual(h[1].whenText, "11월 5일 오전 11시 3분");
});

t("AC-V4-L19", "noticeList: e=25초면 주문됨·조리중·배달중(도착 없음), 최근 것 먼저, 시각 = createdAt+단계 초, 취소는 두 개만", function () {
  const o = { id: "o1", menuId: "m01", menuName: "들깨미역국 정식", orderedBy: "parent", createdAt: T0 };
  const n = A.noticeList([o], T0 + 25000, SAMPLE);
  assert.deepStrictEqual(n.map(function (x) { return x.status; }), ["delivering", "cooking", "received"]);
  assert.deepStrictEqual(n.map(function (x) { return x.at; }), [T0 + 20000, T0 + 10000, T0]);
  assert.strictEqual(n[2].text, "어머님이 들깨미역국 정식을 주문하셨어요");
  const c = Object.assign({}, o, { cancelled: true, cancelledAt: T0 + 3000 });
  assert.deepStrictEqual(A.noticeList([c], T0 + 60000, SAMPLE).map(function (x) { return x.status; }), ["cancelled", "received"]);
});

t("AC-V4-L20", "resetAll 은 로그인 세션·가입 계정·디자인 변형을 남기고 설정·주문만 지운다", function () {
  const s = fresh();
  A.loginGuardian(A.findAccount("demo"), T0);
  s.setItem("neulbab_variant", "b");
  A.createOrder(MENUS[0], A.loadSettings(), T0, "parent");
  A.resetAll();
  assert.strictEqual(A.loadSettings(), null);
  assert.deepStrictEqual(A.loadOrders(), []);
  assert.ok(A.getSession().guardian);
  assert.strictEqual(A.getVariant(), "b");
});

process.exitCode = fail ? 1 : 0;
