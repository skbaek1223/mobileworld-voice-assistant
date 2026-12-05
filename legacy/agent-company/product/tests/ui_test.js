/* 밥마중 common.js 동작 테스트: 아주 작은 가짜 DOM 으로 메뉴 카드·타임라인 함수를 실제로 실행한다.
 * 출력 형식은 logic_test.js 와 같다 ("AC-xx ok: ..."). run_tests.py 가 호출한다. */
"use strict";
const path = require("path");
const fs = require("fs");
const assert = require("assert");
const vm = require("vm");

const APP = path.join(__dirname, "..", "app");
let fail = 0;
function t(ac, name, fn) {
  try { fn(); console.log(ac + " ok: " + name); }
  catch (e) { fail++; console.log(ac + " FAIL: " + name + " — " + (e && e.message ? e.message.split("\n")[0] : e)); }
}

/* 가짜 DOM: 테스트에 필요한 만큼만 */
function Node(tag) {
  this.tagName = tag.toUpperCase();
  this.className = "";
  this.dataset = {};
  this.attrs = {};
  this.children = [];
  this.listeners = {};
  this._text = "";
  this.hidden = false;
}
Node.prototype.appendChild = function (c) { this.children.push(c); return c; };
Node.prototype.setAttribute = function (k, v) { this.attrs[k] = String(v); };
Node.prototype.getAttribute = function (k) { return k === "src" ? (this.src || null) : (k in this.attrs ? this.attrs[k] : null); };
Node.prototype.removeAttribute = function (k) { delete this.attrs[k]; };
Node.prototype.addEventListener = function (ev, fn) { this.listeners[ev] = fn; };
Node.prototype.click = function () { if (this.listeners.click) this.listeners.click(); };
Object.defineProperty(Node.prototype, "textContent", {
  get: function () { return this._text + this.children.map(function (c) { return c.textContent; }).join(""); },
  set: function (v) { this._text = String(v); this.children = []; }
});
Node.prototype.all = function () {
  return this.children.reduce(function (acc, c) { return acc.concat([c], c.all()); }, []);
};
Node.prototype.querySelector = function (sel) {
  const m = sel.match(/^\[data-step="(\w+)"\]$/);
  const cls = sel.match(/^\.([\w-]+)$/);
  return this.all().find(function (n) {
    if (m) return n.attrs["data-step"] === m[1];
    if (cls) return n.className.split(" ").indexOf(cls[1]) >= 0;
    return false;
  }) || null;
};

const sandbox = { document: { createElement: function (tag) { return new Node(tag); } }, window: {} };
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync(path.join(APP, "common.js"), "utf8"), sandbox);
const U = sandbox.window.NeulbapUI;
const A = require(path.join(APP, "mock_api.js"));
const SAMPLE = JSON.parse(fs.readFileSync(path.join(APP, "data", "sample_settings.json"), "utf8"));

t("AC-6", "menuCard: 카드 전체가 <button class='choice menu-card'> 하나, 그림·menu-name·가격, 누르면 바로 선택", function () {
  const card = A.pa1View(SAMPLE, [], Date.now()).cards[0];
  let picked = null;
  const b = U.menuCard(card, function (id) { picked = id; });
  assert.strictEqual(b.tagName, "BUTTON");
  assert.deepStrictEqual(b.className.split(" "), ["choice", "menu-card"]);
  assert.strictEqual(b.dataset.testid, "menu-card");
  assert.strictEqual(b.dataset.menuId, "m01");
  const nodes = b.all();
  const img = nodes.find(function (n) { return n.tagName === "IMG"; });
  assert.strictEqual(img.src, "assets/menus/m01.svg");
  assert.ok(img.alt && img.alt.indexOf("들깨미역국 정식") === 0, "alt 비어 있지 않음");
  const name = nodes.find(function (n) { return n.dataset.testid === "menu-name"; });
  assert.strictEqual(name.textContent, "들깨미역국 정식");
  assert.ok(b.textContent.indexOf("8,500원") >= 0);
  assert.ok(!nodes.some(function (n) { return n.tagName === "BUTTON"; }), "카드 안에 다른 버튼 없음");
  b.click();
  assert.strictEqual(picked, "m01");
});

t("AC-34", "fillCards: 카드 수 = 추천 결과 수 (3개 이하)", function () {
  const box = new Node("div");
  const cards = A.pa1View(SAMPLE, [], Date.now()).cards;
  U.fillCards(box, cards, function () {});
  assert.strictEqual(box.children.length, cards.length);
  assert.ok(box.children.length <= 3);
});

t("AC-71", "renderSteps: 현재 칸에 '지금', 지난 칸 '끝', 상태 class", function () {
  const ol = new Node("ol");
  A.STATUS_KEYS.forEach(function (k) {
    const li = new Node("li");
    li.setAttribute("data-step", k);
    const mark = new Node("span");
    mark.className = "step-mark";
    li.appendChild(mark);
    ol.appendChild(li);
  });
  U.renderSteps(ol, A.stepsView("cooking"));
  const li = function (k) { return ol.querySelector('[data-step="' + k + '"]'); };
  const mark = function (k) { return li(k).querySelector(".step-mark"); };
  assert.strictEqual(li("received").className, "step step-done");
  assert.strictEqual(mark("received").textContent, "끝");
  assert.strictEqual(li("cooking").className, "step step-current");
  assert.strictEqual(mark("cooking").textContent, "지금");
  assert.strictEqual(mark("cooking").hidden, false);
  assert.strictEqual(li("cooking").attrs["aria-current"], "step");
  assert.strictEqual(li("arrived").className, "step step-todo");
  assert.strictEqual(mark("arrived").hidden, true);
  assert.strictEqual(ol.hidden, false);
  U.renderSteps(ol, A.stepsView("cancelled"));
  assert.strictEqual(ol.hidden, true);
});

t("AC-V3-04", "다른 메뉴 카드: 같은 <button class='choice menu-card'> + 종류 라벨(menu-category) + menu-name, 누르면 바로 선택", function () {
  const cards = A.pamView(SAMPLE, [], Date.now()).cards;
  const box = new Node("div");
  let picked = null;
  U.fillCards(box, cards, function (id) { picked = id; });
  assert.strictEqual(box.children.length, cards.length);
  assert.ok(box.children.length >= 1 && box.children.length <= 6);
  const b = box.children[0];
  assert.strictEqual(b.tagName, "BUTTON");
  assert.ok(b.className.split(" ").indexOf("choice") >= 0 && b.className.split(" ").indexOf("menu-card") >= 0);
  assert.strictEqual(b.dataset.testid, "menu-card");
  const nodes = b.all();
  const cat = nodes.find(function (n) { return n.dataset.testid === "menu-category"; });
  const name = nodes.find(function (n) { return n.dataset.testid === "menu-name"; });
  assert.strictEqual(cat.textContent, "죽");
  assert.strictEqual(name.textContent, "전복죽");
  assert.ok(nodes.find(function (n) { return n.tagName === "IMG"; }).alt.indexOf("전복죽") === 0);
  b.click();
  assert.strictEqual(picked, "m04");
});

t("AC-V3-08", "그림이 든 카드 안에 보이는 글자(메뉴명·가격)가 있다: 그림만 있는 카드 없음", function () {
  const cards = A.pa1View(SAMPLE, [], Date.now()).cards.concat(A.pamView(SAMPLE, [], Date.now()).cards);
  cards.forEach(function (c) {
    const b = U.menuCard(c, function () {});
    const text = b.all().filter(function (n) { return n.tagName === "SPAN"; }).map(function (n) { return n._text; }).join("");
    assert.ok(text.indexOf(c.name) >= 0 && text.indexOf(c.priceText) >= 0, c.id);
  });
});

t("AC-V3-15", "fillLines: 정보를 기호로 잇지 않고 줄마다 하나씩 (라벨 줄 + 값 줄)", function () {
  const box = new Node("p");
  U.fillLines(box, [{ label: "받는 곳", value: "대전시 한빛구 행복로 12" }, "8,500원"]);
  assert.deepStrictEqual(box.children.map(function (n) { return n.textContent; }), ["받는 곳", "대전시 한빛구 행복로 12", "8,500원"]);
  assert.deepStrictEqual(box.children.map(function (n) { return n.className; }), ["line line-label", "line", "line"]);
  assert.ok(box.textContent.indexOf(" · ") < 0 && box.textContent.indexOf(":") < 0);
});

process.exitCode = fail ? 1 : 0;
