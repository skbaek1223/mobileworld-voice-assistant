/* 밥마중 어르신 화면 (v4)
 * 기본(A안): PA-1(추천 그림 카드) -> PA-2(확인 1회) -> PA-3(상태). 터치 2번으로 주문.
 * 다른 메뉴: PA-1 -> PA-M(메뉴 카드 6개 이하, 바로) -> PA-2 -> PA-3. 갈림길 없는 한 줄 경로 (U1).
 * B안(getVariant() = "b"): PA-1·PA-M 에 큰 카드 한 장. "다른 거 볼래요"로 candidateList 다음 메뉴, 상단 뒤로는 앞 메뉴.
 * 되돌아가기는 상단 "뒤로" 하나뿐이다 (U2). 메인(index.html)으로 가는 링크는 HTML 상단 막대에 고정돼 있다.
 * (v4 H) 건강 조건이 있으면 첫 화면에 쉬운 말 안내(health-note). 걸러내기는 mock_api 의 하드 필터가 한다.
 * 상태는 Date.now() 로 계산하고 1초마다 + storage 이벤트로 다시 그린다. */
(function () {
  "use strict";
  const A = window.NeulbapAPI;
  const U = window.NeulbapUI;
  const $ = function (id) { return document.getElementById(id); };
  const VARIANT = A.getVariant();
  const BACK_SCREENS = ["pa-m", "pa-2"];   // 상단 "뒤로"가 보이는 화면
  let current = null;      // 지금 보이는 화면 id
  let selected = null;     // 고른 메뉴 (아직 주문 아님)
  let from = "pa-1";       // PA-2 로 들어온 화면
  let fromIndex = 0;       // (B안) PA-2 로 들어온 후보 번호
  let bIndex = 0;          // (B안) PA-M 에서 보고 있는 후보 번호
  let confirming = false;  // PA-3 취소 확인 질문 중인지

  function show(id, back) {
    document.querySelectorAll("section.screen").forEach(function (s) { s.hidden = s.id !== id; });
    $("btn-nav-back").hidden = BACK_SCREENS.indexOf(id) < 0;
    if (current !== id || back) U.enter($(id), back);
    current = id;
    window.scrollTo(0, 0);
  }

  function now() { return Date.now(); }

  /* 시작 화면: 진행 중 주문 -> PA-3, 그 외 -> PA-1 */
  function start() {
    confirming = false;
    if (A.parentStartScreen(A.loadSettings(), A.loadOrders()) === "pa-3") openPa3();
    else openPa1();
  }

  function setNote(text, disclaimer) {
    $("health-note").textContent = text || "";
    $("health-note").hidden = !text;
    const d = text ? (disclaimer || A.HEALTH_DISCLAIMER) : "";   // (T50 D-02) 건강 안내와 늘 함께
    $("health-disclaimer-parent").textContent = d;
    $("health-disclaimer-parent").hidden = !d;
  }
  function setMoreNote(text) {   // (T50 D-04)
    $("more-note").textContent = text || "";
    $("more-note").hidden = !text;
  }

  /* ---------- PA-1 ---------- */
  function openPa1(back) {
    if (VARIANT === "b") { openB(0, back); return; }
    const v = A.pa1View(A.loadSettings(), A.loadOrders(), now());
    U.fillCards($("pa1-cards"), v.cards, function (id) { choose(id, "pa-1"); });
    setNote(v.healthNote, v.healthDisclaimer);
    $("pa1-empty").textContent = v.empty || "";
    $("pa1-empty").hidden = !v.empty;
    $("more-menus").hidden = !v.showMore;   // 다른 메뉴가 없으면 버튼을 만들지 않는다 (빈 화면 = 막다른 길)
    setMoreNote(v.moreNote);
    show("pa-1", back);
  }
  $("more-menus").addEventListener("click", function () {
    if (VARIANT === "b") openB(1); else openPam();
  });

  /* ---------- PA-M 다른 메뉴 (A안: 카드 6개 이하) ---------- */
  function openPam(back) {
    const v = A.pamView(A.loadSettings(), A.loadOrders(), now());
    U.fillCards($("pam-cards"), v.cards, function (id) { choose(id, "pa-m"); });
    $("pam-empty").textContent = v.empty || "";
    $("pam-empty").hidden = !v.empty;
    show("pa-m", back);
  }

  /* ---------- B안: 후보 i 번째 한 장 (i = 0 이면 PA-1, 아니면 PA-M) ---------- */
  function openB(i, back) {
    const v = A.bCardView(A.loadSettings(), A.loadOrders(), now(), i);
    const onPa1 = v.i === 0;
    const sec = onPa1 ? "pa-1" : "pa-m";
    const box = onPa1 ? $("pa1-cards") : $("pam-cards");
    $(onPa1 ? "pa1-title" : "pam-title").textContent = v.title;
    if (v.card) {
      v.card.big = true;
      v.card.small = !!v.healthNote;      // 건강 안내가 있으면 그림 150px (세로 예산, design.md 10-3)
      U.fillCards(box, [v.card], function (id) { choose(id, sec, v.i); });
    } else {
      box.textContent = "";
    }
    box.className = "card-list b-list";
    const pos = $(onPa1 ? "pa1-position" : "pam-position");
    pos.textContent = v.card ? v.position : "";
    pos.hidden = !v.card;
    const more = onPa1 ? $("more-menus") : $("pam-more");
    more.textContent = "다른 거 볼래요";
    more.hidden = !v.card || v.isLast;
    if (!onPa1) $("pam-actions").hidden = !v.card || v.isLast;
    const last = $(onPa1 ? "pa1-last" : "pam-last");
    last.textContent = !v.card ? "" : (v.n === 1 ? "지금 고를 수 있는 메뉴는 이것 하나예요" : v.lastText);
    last.hidden = !(v.card && v.isLast);
    if (onPa1) {
      setNote(v.healthNote, v.healthDisclaimer);
      setMoreNote("");   // B안은 pa1-last 가 마지막 안내를 한다
      $("pa1-empty").textContent = v.empty || "";
      $("pa1-empty").hidden = !v.empty;
    } else {
      $("pam-empty").hidden = true;
      bIndex = v.i;
    }
    show(sec, back);
  }
  $("pam-more").addEventListener("click", function () { openB(bIndex + 1); });

  /* 상단 "뒤로": 주문을 만들지 않고 navTarget 이 정한 화면으로 */
  $("btn-nav-back").addEventListener("click", function () {
    selected = null;
    if (VARIANT === "b") {
      if (current === "pa-m") { const t = A.navTarget("pa-m", "back", bIndex, "b"); openB(t === "pa-1" ? 0 : bIndex - 1, true); return; }
      if (current === "pa-2") { openB(from === "pa-m" ? fromIndex : 0, true); return; }
    }
    const target = A.navTarget(current, "back", from);
    if (target === "pa-1") openPa1(true);
    else if (target === "pa-m") openPam(true);
    else start();
  });

  /* ---------- PA-2 확인 (그림·메뉴명·가격·결제 한 줄·주문하기만, U8) ---------- */
  function choose(menuId, origin, index) {
    const settings = A.loadSettings();
    selected = A.MENUS.find(function (m) { return m.id === menuId; });
    if (!selected || !settings) { start(); return; }
    from = origin;
    fromIndex = index || 0;
    const v = A.pa2View(selected);
    U.setPic($("pa2-pic"), v.pic, v.menuName + " 그림");
    $("pa2-menu").textContent = v.menuName;
    $("pa2-price").textContent = v.priceText;
    $("pa2-payment").textContent = v.payment;
    $("pa2-error").hidden = true;
    $("btn-order").disabled = false;
    show("pa-2");
  }

  /* [주문하기]: 누르는 즉시 비활성화해 주문이 2건 생기지 않게 한다 */
  $("btn-order").addEventListener("click", function () {
    const btn = $("btn-order");
    if (btn.disabled || !selected) return;
    btn.disabled = true;
    if (A.getActiveOrder()) { start(); return; } // 다른 탭(보호자)에서 이미 주문함
    try {
      A.createOrder(selected, A.loadSettings(), now(), "parent");
    } catch (e) {
      $("pa2-error").hidden = false; // 저절로 사라지지 않는다
      btn.disabled = false;
      return;
    }
    selected = null;
    openPa3();
  });

  /* ---------- PA-3 ---------- */
  function openPa3() { confirming = false; show("pa-3"); renderPa3(); }

  const actions = {
    cancel: function () { confirming = true; renderPa3(); },
    cancelNo: function () { confirming = false; renderPa3(); },
    cancelYes: function () { A.cancelOrder(now()); confirming = false; renderPa3(); }, // 조리중이면 실패 -> 취소 불가 문구
    ack: function () { A.acknowledgeOrder(now()); openPa1(); },
    restart: function () { openPa1(); }
  };

  function renderPa3() {
    const order = A.getLatestOrder();
    if (!order) { openPa1(); return; }
    const v = A.pa3View(order, now(), confirming, A.loadSettings());
    if (v.status !== "received") confirming = false;
    $("proxy-order-notice").hidden = !v.proxyNotice;
    $("proxy-text").textContent = v.proxyNotice || "";
    U.setPic($("proxy-pic"), v.pic, order.menuName + " 그림");
    $("arrival-banner").hidden = !v.arrival;
    $("pa3-title").textContent = v.title;
    U.setPic($("pa3-pic"), v.pic, order.menuName + " 그림");
    U.fillLines($("pa3-menu"), [v.menuName, v.priceText]);
    $("pa3-ordered-by").textContent = v.orderedByText;
    $("pa3-ordered-by").dataset.orderedBy = v.orderedBy;
    $("order-status").textContent = v.statusText;
    $("order-status").dataset.status = v.status;
    $("status-desc").textContent = v.statusDesc || "";
    $("status-desc").hidden = !v.statusDesc;
    U.renderSteps($("status-steps"), v.steps);
    $("cancelled-note").hidden = v.message !== "cancelled";
    $("cancel-confirm").hidden = v.message !== "confirm";
    $("cancel-unavailable").hidden = v.message !== "unavailable";

    const box = $("pa3-actions");
    box.hidden = v.buttons.length === 0;
    const key = v.buttons.map(function (b) { return b.testid; }).join(",");
    if (box.dataset.key === key) return; // 같은 버튼이면 다시 만들지 않는다 (포커스 유지)
    box.dataset.key = key;
    box.textContent = "";
    v.buttons.forEach(function (bv) {
      const b = U.el("button", "btn btn-big choice " + bv.cls, bv.label);
      b.type = "button";
      b.dataset.testid = bv.testid;
      b.addEventListener("click", actions[bv.action]);
      box.appendChild(b);
    });
  }

  /* 새로고침 없이 갱신: 진행 중 주문이 생기면(보호자 대리 주문 포함) 어느 화면에 있든 PA-3 으로.
   * (v4 L) 보호자가 다른 탭에서 어르신 세션을 지우면 로그인 화면으로 */
  function refresh() {
    if (!A.getSession().parent) { window.location.replace("login.html"); return; }
    if (current === "pa-3") { renderPa3(); return; }
    if (A.getActiveOrder()) openPa3();
  }
  setInterval(refresh, 1000);
  window.addEventListener("storage", function () {
    if (current === "pa-1" && !A.getActiveOrder() && A.getSession().parent) { openPa1(); return; } // 설정이 바뀐 경우
    refresh();
  });

  start();
})();
