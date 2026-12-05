/* 밥마중 보호자 화면 (v4)
 * CH-1(사전 설정·첫 설정) <-> CH-2(홈: 주문 상태, 실시간 + 변경 배너) -> CH-3(대리 주문 메뉴) -> CH-4(대리 주문 확인)
 * (v4 H) CH-1 건강 상태, CH-4 영양 정보, CH-5 메뉴 영양 정보 / (v4 P) CH-1 배달앱, CH-2 주문한 곳
 * (v4 L) 아래 탭: 홈(CH-2)·주문 내역(CH-H)·알림(CH-N)·내 정보(CH-MY, 로그아웃)
 * 되돌아가기는 상단 "뒤로" 하나 (U2): CH-1(설정이 있을 때), CH-3, CH-4, CH-5.
 * 상태는 Date.now() 로 계산하고 1초마다 + storage 이벤트로 다시 그린다. */
(function () {
  "use strict";
  const A = window.NeulbapAPI;
  const U = window.NeulbapUI;
  const $ = function (id) { return document.getElementById(id); };
  const BACK_SCREENS = ["ch-3", "ch-4", "ch-5"];
  const TAB_SCREENS = ["ch-2", "ch-h", "ch-n", "ch-my"];
  let current = null;
  let selected = null;   // 대리 주문으로 고른 메뉴
  let lastKey;           // CH-2 가 마지막으로 그린 "주문 id:상태" (undefined = 아직 안 그림)
  let onboarding = false;

  function show(id, back) {
    document.querySelectorAll("section.screen").forEach(function (s) { s.hidden = s.id !== id; });
    const backOn = BACK_SCREENS.indexOf(id) >= 0 || (id === "ch-1" && !!A.loadSettings() && !onboarding);
    $("btn-nav-back").hidden = !backOn;
    const tab = TAB_SCREENS.indexOf(id) >= 0;
    $("tabbar").hidden = !tab;
    document.body.classList.toggle("has-tabbar", tab);
    document.querySelectorAll("#tabbar .tab").forEach(function (b) {
      if (b.dataset.tab === id) b.setAttribute("aria-current", "page"); else b.removeAttribute("aria-current");
    });
    if (current !== id || back) U.enter($(id), back);
    current = id;
    window.scrollTo(0, 0);
  }

  /* ---------- CH-1 ---------- */
  function setPressed(btn, on) {
    btn.setAttribute("aria-pressed", on ? "true" : "false");
    btn.querySelector(".opt-mark").hidden = !on; // 색만으로 구분하지 않고 " (골랐어요)" 글자도 붙인다
  }

  document.querySelectorAll(".options").forEach(function (group) {
    group.addEventListener("click", function (ev) {
      const btn = ev.target.closest(".option");
      if (!btn) return;
      const on = btn.getAttribute("aria-pressed") !== "true";
      if (group.dataset.single === "true") {
        group.querySelectorAll(".option").forEach(function (b) { setPressed(b, false); });
        setPressed(btn, true);
      } else {
        setPressed(btn, on);
      }
      if (group.dataset.group === "healthConditions" || group.dataset.group === "requiredTags" || group.dataset.group === "allergies") updateZeroWarning();
    });
  });

  function groupValues(name) {
    const g = document.querySelector('.options[data-group="' + name + '"]');
    return Array.prototype.filter.call(g.querySelectorAll(".option"), function (b) {
      return b.getAttribute("aria-pressed") === "true";
    }).map(function (b) { return b.dataset.value; });
  }

  function formValues() {
    return {
      parentName: $("input-parent-name").value,
      guardianTitle: groupValues("guardianTitle")[0] || A.DEFAULT_GUARDIAN_TITLE,
      address: $("input-address").value,
      payment: groupValues("payment")[0] || "",
      preferredCategories: groupValues("preferredCategories"),
      allergies: groupValues("allergies"),
      requiredTags: groupValues("requiredTags"),
      preferredTags: groupValues("preferredTags"),
      healthConditions: groupValues("healthConditions"),
      platform: groupValues("platform")[0] || A.PLATFORMS[0].id
    };
  }

  /* 고른 조건을 모두 지키는 메뉴가 0개면 경고 (저장은 막지 않는다) */
  function updateZeroWarning() {
    const s = formValues();
    const ok = s.healthConditions.length === 0 || A.MENUS.some(function (m) { return A.passesFilter(m, s); });
    $("health-zero-warning").hidden = ok;
  }

  function myAccount() {
    const sess = A.getSession();
    return sess.guardian ? A.findAccount(sess.guardian.id) : null;
  }

  function fillForm(s) {
    const acc = myAccount();
    $("input-parent-name").value = s ? s.parentName : ((acc && acc.parentName) || "어머니");
    $("input-address").value = s ? s.address : "";
    const values = {
      guardianTitle: [A.guardianTitle(s)],
      payment: s ? [s.payment] : [],
      preferredCategories: s ? s.preferredCategories : [],
      allergies: s ? s.allergies : [],
      requiredTags: s ? s.requiredTags : [],
      preferredTags: s ? s.preferredTags : [],
      healthConditions: A.healthConditionsOf(s),
      platform: [A.getPlatform(s).id]
    };
    document.querySelectorAll(".options").forEach(function (g) {
      const list = values[g.dataset.group] || [];
      g.querySelectorAll(".option").forEach(function (b) { setPressed(b, list.indexOf(b.dataset.value) >= 0); });
    });
    showErrors({});
    updateZeroWarning();
  }

  function showErrors(errors) {
    ["address", "payment"].forEach(function (f) {
      const el = $("error-" + f);
      el.textContent = errors[f] || "";
      el.hidden = !errors[f]; // 다시 [저장하기]를 누를 때까지 사라지지 않는다
    });
  }

  function openCh1() {
    const s = A.loadSettings();
    onboarding = !s || /setup/.test(window.location.hash);
    $("setup-intro").hidden = !onboarding;
    fillForm(s);
    show("ch-1");
  }

  $("btn-save").addEventListener("click", function () {
    let result;
    try { result = A.saveSettings(formValues(), Date.now()); }
    catch (e) { result = { ok: false, errors: { address: A.TEXT.errSave } }; }
    showErrors(result.errors);
    if (!result.ok) {
      const first = result.errors.address ? $("input-address") : document.querySelector('[data-group="payment"] .option');
      first.focus();
      return;
    }
    if (onboarding && window.history && window.history.replaceState) window.history.replaceState(null, "", "child.html");
    onboarding = false;
    openCh2();
  });

  /* ---------- CH-2 ---------- */
  function openCh2(back) { show("ch-2", back); renderCh2(); }

  function renderBanner(order, status) {
    const key = order ? order.id + ":" + status : "";
    const banner = $("status-banner");
    if (lastKey !== undefined && key !== lastKey) {
      if (order) {
        banner.hidden = false; // 저절로 사라지지 않고, 다음 변경 때 내용만 바뀐다
        banner.dataset.status = status;
        $("banner-text").textContent = A.bannerText(status);
        U.setPic($("banner-pic"), A.statusPic(status === "cancelled" ? "received" : status), A.STATUS_LABELS[status] + " 그림");
      } else {
        banner.hidden = true;
      }
    }
    lastKey = key;
  }

  function renderCh2() {
    const settings = A.loadSettings();
    if (!settings) { lastKey = undefined; openCh1(); return; }
    const order = A.getLatestOrder();
    const t = Date.now();
    const v = A.childView(order, t, settings);
    renderBanner(order, v.status);
    $("ch2-title").textContent = settings.parentName + " 주문 상태";
    $("ch2-empty").hidden = !v.empty;
    $("ch2-order-line").hidden = !!v.empty;
    $("ch2-ordered-by").hidden = !!v.empty;
    $("order-status").hidden = !!v.empty;
    $("status-desc").hidden = !!v.empty;
    $("order-platform-block").hidden = !!v.empty;
    if (!v.empty) {
      U.setPic($("ch2-pic"), v.pic, order.menuName + " 그림");
      U.fillLines($("ch2-order"), v.orderLines);
      $("ch2-ordered-by").textContent = v.orderedByText;
      $("ch2-ordered-by").dataset.orderedBy = v.orderedBy;
      $("order-status").textContent = v.statusText;
      $("status-desc").textContent = v.statusDesc;
      $("order-platform").dataset.platform = order.platform || "";
      $("order-platform-text").textContent = A.platformText(order);
      $("order-platform-no").textContent = order.platformOrderId ? "주문번호 " + order.platformOrderId : "";
      $("order-platform-no").hidden = !order.platformOrderId;
      $("order-platform-pic").hidden = !order.platform;
      if (order.platform) U.setPic($("order-platform-pic"), A.platformPic(order.platform), A.platformText(order));
    }
    $("order-status").dataset.status = v.status || "";
    U.renderSteps($("status-steps"), v.steps);
    U.fillLines($("ch2-address"), A.ch2DetailView(order, settings));
    const can = A.canGuardianOrder(A.loadOrders(), t);
    $("guardian-order-start").hidden = !can;
    $("guardian-order-blocked").hidden = can;
  }

  $("btn-edit-settings").addEventListener("click", openCh1);
  $("btn-nutrition").addEventListener("click", openCh5);
  /* 처음 상태로 되돌리기: 내 정보(CH-MY) 화면에서 한 번 더 묻는다 (T50: 홈에서 옮김) */
  $("btn-reset").addEventListener("click", function () {
    $("my-actions").hidden = true;
    $("reset-confirm").hidden = false;
  });
  $("btn-reset-no").addEventListener("click", function () {
    $("reset-confirm").hidden = true;
    $("my-actions").hidden = false;
  });
  $("btn-reset-yes").addEventListener("click", function () {
    A.resetAll(); // 밥마중 키만 지운다 (로그인은 남긴다)
    lastKey = undefined;
    $("status-banner").hidden = true;
    openCh1();
  });

  /* ---------- CH-3 대리 주문: 메뉴 고르기 ---------- */
  $("guardian-order-start").addEventListener("click", openCh3);

  function openCh3(back) {
    const settings = A.loadSettings();
    if (!settings) { openCh1(); return; }
    const honor = A.parentHonorific(settings);
    $("ch3-title").textContent = honor + "께 보낼 메뉴를 골라 주세요";
    const cards = A.pa1View(settings, A.loadOrders(), Date.now()).cards; // PA-1(A안) 과 같은 추천 3장
    U.fillCards($("ch3-cards"), cards, openCh4);
    $("ch3-empty").hidden = cards.length > 0;
    show("ch-3", back);
  }

  /* 영양 표 + 조건별 결과 (CH-4, CH-5 공통) */
  function fillNutrition(rowsBox, resultsBox, menu, settings) {
    rowsBox.textContent = "";
    A.nutritionRows(menu.id).forEach(function (r) {
      const row = U.el("div", "nutri-row");
      row.appendChild(U.el("dt", "", r.label));
      row.appendChild(U.el("dd", r.text === "모름" ? "nutri-unknown" : "", r.text));
      rowsBox.appendChild(row);
    });
    resultsBox.textContent = "";
    A.healthResultLines(menu, A.healthConditionsOf(settings)).forEach(function (r) {
      const p = U.el("p", "nutri-result nutri-" + r.result, r.text);
      p.dataset.conditionId = r.conditionId;
      resultsBox.appendChild(p);
    });
  }

  /* ---------- CH-4 대리 주문: 확인 ---------- */
  function openCh4(menuId) {
    const settings = A.loadSettings();
    selected = A.MENUS.find(function (m) { return m.id === menuId; });
    if (!selected || !settings) { openCh2(); return; }
    const v = A.ch4View(selected, settings);
    $("ch4-title").textContent = v.title;
    U.setPic($("ch4-pic"), v.pic, v.menuName + " 그림");
    U.fillLines($("ch4-menu"), [v.menuName, v.priceText]);
    U.fillLines($("ch4-detail"), v.detail);
    $("ch4-reason").textContent = v.reason;
    $("ch4-guide").textContent = v.guide;
    $("ch4-error").hidden = true;
    $("guardian-btn-order").disabled = false;
    fillNutrition($("ch4-rows"), $("ch4-results"), selected, settings);
    show("ch-4");
  }

  $("guardian-btn-order").addEventListener("click", function () {
    const btn = $("guardian-btn-order");
    if (btn.disabled || !selected) return;
    btn.disabled = true;
    if (!A.canGuardianOrder(A.loadOrders(), Date.now())) { openCh2(); return; } // 그 사이 부모님이 주문함
    try {
      A.createOrder(selected, A.loadSettings(), Date.now(), "guardian");
    } catch (e) {
      $("ch4-error").hidden = false;
      btn.disabled = false;
      return;
    }
    selected = null;
    openCh2();
  });

  /* ---------- CH-5 메뉴 영양 정보 ---------- */
  function openCh5() {
    const settings = A.loadSettings();
    const box = $("ch5-list");
    box.textContent = "";
    A.nutritionItems(settings).forEach(function (it) {
      const item = U.el("div", "nutri-item");
      item.dataset.testid = "nutrition-item";
      item.dataset.menuId = it.id;
      const head = U.el("div", "nutri-head");
      head.appendChild(U.pic(it.pic, it.name + " 그림", "nutri-pic", 72));
      head.appendChild(U.el("h2", "nutri-name", it.name));
      item.appendChild(head);
      const box2 = U.el("div", "nutri-box");
      const dl = U.el("dl", "nutri-table");
      const res = U.el("div", "");
      fillNutrition(dl, res, A.MENUS.find(function (m) { return m.id === it.id; }), settings);
      box2.appendChild(dl);
      box2.appendChild(U.el("p", "nutri-note", "추정치예요"));
      box2.appendChild(res);
      item.appendChild(box2);
      const det = U.el("details", "nutri-basis");
      det.dataset.testid = "nutrition-basis";
      det.appendChild(U.el("summary", "", "계산 방법과 출처 보기"));
      det.appendChild(U.el("p", "basis-text", it.basis));
      it.sources.forEach(function (s) {
        const src = U.el("p", "nutri-source");
        src.dataset.testid = "nutrition-source";
        src.appendChild(U.el("span", "source-name", s.name));
        src.appendChild(U.el("span", "source-url", s.url)); // 글자로만 (앱 밖으로 나가는 링크를 만들지 않는다)
        det.appendChild(src);
      });
      item.appendChild(det);
      box.appendChild(item);
    });
    show("ch-5");
  }

  /* ---------- CH-H 주문 내역 ---------- */
  function renderHistory() {
    const settings = A.loadSettings();
    const list = A.orderHistory(A.loadOrders(), Date.now());
    const box = $("chh-list");
    const key = list.map(function (h) { return h.order.id + ":" + h.status; }).join(",");
    $("chh-empty").hidden = list.length > 0;
    if (box.dataset.key === key) return;
    box.dataset.key = key;
    box.textContent = "";
    list.forEach(function (h) {
      const o = h.order;
      const row = U.el("div", "history-row");
      row.dataset.testid = "order-history-item";
      row.dataset.orderId = o.id;
      row.appendChild(U.pic(A.menuPic(o.menuId), o.menuName + " 그림", "row-pic", 72));
      const t = U.el("p", "lines");
      t.appendChild(U.el("span", "line row-name", o.menuName));
      t.appendChild(U.el("span", "line row-sub", h.whenText));
      t.appendChild(U.el("span", "line", A.orderedByText(o, settings, "guardian")));
      t.appendChild(U.el("span", "line row-sub", A.platformText(o)));
      t.appendChild(U.el("span", "line row-status", h.status === "cancelled" ? h.statusLabel : h.statusLabel + " 단계예요. " + h.statusDesc));
      row.appendChild(t);
      box.appendChild(row);
    });
  }

  /* ---------- CH-N 알림 ---------- */
  function renderNotices() {
    const list = A.noticeList(A.loadOrders(), Date.now(), A.loadSettings());
    const box = $("chn-list");
    const key = list.map(function (n) { return n.orderId + ":" + n.status; }).join(",");
    $("chn-empty").hidden = list.length > 0;
    if (box.dataset.key === key) return;
    box.dataset.key = key;
    box.textContent = "";
    list.forEach(function (n) {
      const row = U.el("div", "notice-row");
      row.dataset.testid = "notice-item";
      row.dataset.status = n.status;
      row.appendChild(U.pic(A.statusPic(n.status === "cancelled" ? "received" : n.status), A.STATUS_LABELS[n.status] + " 그림", "row-pic-sm", 48));
      const t = U.el("p", "lines");
      t.appendChild(U.el("span", "line", n.text));
      t.appendChild(U.el("span", "line row-sub", A.clockText(n.at)));
      row.appendChild(t);
      box.appendChild(row);
    });
  }

  /* ---------- CH-MY 내 정보 ---------- */
  function renderMy() {
    const sess = A.getSession();
    const acc = myAccount();
    const id = sess.guardian ? sess.guardian.id : "";
    $("my-account").textContent = acc ? acc.name + "님으로 들어와 있어요. 아이디는 " + acc.id + "예요" : "아이디 " + id + "로 들어와 있어요";
    const honor = A.parentHonorific(A.loadSettings());
    $("my-code-help").textContent = honor + "이 들어오실 때 누르는 번호예요";
    $("my-family-code").textContent = A.familyCodeText(A.currentFamily());
    $("btn-parent-logout").textContent = honor + " 화면 로그아웃";
  }
  $("btn-my-settings").addEventListener("click", openCh1);
  $("btn-parent-logout").addEventListener("click", function () {
    A.logout("parent");
    $("my-done").textContent = A.parentHonorific(A.loadSettings()) + " 화면이 로그아웃됐어요";
    $("my-done").hidden = false;
  });
  /* 로그아웃: 확인 창 없이 보호자 세션만 지우고 로그인 화면으로 (어르신 세션·설정·주문은 남김) */
  $("btn-logout").addEventListener("click", function () {
    A.logout("guardian");
    window.location.href = "login.html";
  });

  const OPEN_TAB = {
    "ch-2": function () { openCh2(); },
    "ch-h": function () { show("ch-h"); renderHistory(); },
    "ch-n": function () { show("ch-n"); renderNotices(); },
    "ch-my": function () { $("my-done").hidden = true; $("reset-confirm").hidden = true; $("my-actions").hidden = false; show("ch-my"); renderMy(); }
  };
  document.querySelectorAll("#tabbar .tab").forEach(function (b) {
    b.addEventListener("click", function () { OPEN_TAB[b.dataset.tab](); });
  });

  /* 상단 "뒤로": CH-1 -> CH-2(저장하지 않음), CH-3 -> CH-2, CH-4 -> CH-3, CH-5 -> CH-2 */
  const OPEN = { "ch-2": openCh2, "ch-3": openCh3 };
  $("btn-nav-back").addEventListener("click", function () {
    selected = null;
    (OPEN[A.navTarget(current, "back")] || openCh2)(true);
  });

  /* 새로고침 없이 갱신 (다른 탭에서 로그아웃하면 로그인 화면으로) */
  function refresh() {
    if (!A.getSession().guardian) { window.location.replace("login.html"); return; }
    if (current === "ch-2") renderCh2();
    else if (current === "ch-h") renderHistory();
    else if (current === "ch-n") renderNotices();
  }
  setInterval(refresh, 1000);
  window.addEventListener("storage", refresh);

  if (/setup/.test(window.location.hash) || A.childStartScreen(A.loadSettings()) !== "ch-2") openCh1(); else openCh2();
})();
