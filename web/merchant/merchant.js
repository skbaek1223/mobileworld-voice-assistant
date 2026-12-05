/* 음식점 관리자 화면(T032, 화면 명세 M-01~M-07, 계약 12·15절). 상태 변경 가능 여부는 서버가 정한다 — 409 면 다시 읽는다. */
(function () {
  "use strict";
  const { esc, icon, badge, TEST_BADGE } = UI;
  const $ = (s, r = document) => r.querySelector(s);
  const main = $("#main");
  const S = { me: null, rests: [], rid: null, rest: null, tab: "orders", orderTab: "new", seenPaid: new Set(), newIds: new Set(), primed: false, poller: null, connOk: true };
  const TABS = [["orders", "주문"], ["menus", "메뉴"], ["hours", "영업시간"], ["sales", "판매·정산"], ["inquiries", "문의·리뷰"], ["info", "가게 정보"]];
  const ST = { paid: ["brand", "bell"], accepted: ["brand", "status-received"], cooking: ["brand", "status-cooking"], ready: ["warning", "check"],
    delivering: ["brand", "status-delivering"], delivered: ["success", "check-circle"], picked_up: ["success", "check-circle"], canceled: ["danger", "x-circle"], store_rejected: ["danger", "x-circle"] };
  const REASONS = [["sold_out", "재료가 떨어졌어요(품절)"], ["closing", "곧 문을 닫아요"], ["too_busy", "주문이 너무 많아요"], ["etc", "그 밖의 이유"]];
  const ALLERGENS = ["달걀", "우유", "메밀", "땅콩", "대두", "밀", "고등어", "게", "새우", "돼지고기", "복숭아", "토마토", "아황산류", "호두", "닭고기", "쇠고기", "오징어", "조개류", "잣"];
  const WEEK = ["월", "화", "수", "목", "금", "토", "일"];
  const store = { get(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }, set(k, v) { try { localStorage.setItem(k, v); } catch (e) { /* 저장 못 해도 화면은 된다 */ } } };
  const live = (msg) => { const el = $("#live"); el.textContent = ""; setTimeout(() => (el.textContent = msg), 50); };
  const API = (m, p, b, o) => BM.api(m, p, b, o);
  const R = () => "/api/merchant/restaurants/" + S.rid;

  /* ───────── 시작·로그인 ───────── */
  const applyBox = `<div class="bm-card bm-stack bm-stack--tight"><h2 class="bm-h3">아직 입점하지 않으셨나요?</h2>
    <p class="bm-sub">신청하면 운영자가 심사해요. 승인 전에는 주문을 받을 수 없어요.</p>
    <a class="bm-btn" href="#apply" data-apply>${icon("store")}입점 신청하기</a></div>`;
  main.addEventListener("click", (ev) => { const a = ev.target.closest("[data-apply]"); if (a) { ev.preventDefault(); location.hash = "apply"; showApply(); } });
  $("#logout").addEventListener("click", () => UI.logout());
  function boot() {
    if (location.hash === "#apply") return showApply();
    UI.boot({ role: "merchant", mount: main, onReady: start, loginExtra: applyBox, title: "가게 사장님 들어가기" });
  }

  /* M-01 입점 신청: 계정 만들기 + 신청(POST /api/merchant/applications) */
  function showApply() {
    $("#logout").hidden = true;
    main.innerHTML = `<section class="bm-stack bm-stack--loose ui-login" style="max-width:720px" aria-labelledby="ap-h">
      <h1 class="bm-h1" id="ap-h">입점 신청</h1>
      <p class="bm-notice">${icon("info")}<span class="bm-notice__main"><span class="bm-notice__title">신청만으로는 주문을 받을 수 없어요</span><span class="bm-notice__body">운영자 심사 뒤에 입점이 진행돼요. 실제 제휴 계약은 회사 대표(CEO) 승인이 필요한 일이에요. 지금은 테스트 서비스라 실제 결제·정산이 없어요.</span></span></p>
      <form class="bm-card bm-stack" id="ap-form" novalidate>
        <h2 class="bm-h3">가게 정보</h2>
        ${UI.field("business_name", "가게 이름", { required: true })}
        ${UI.field("road_address", "도로명 주소", { required: true, hint: "예: 서울 성북구 ○○로 00" })}
        ${UI.field("phone", "가게 연락처", { type: "tel", attrs: 'autocomplete="tel"' })}
        ${UI.field("category", "음식 종류", { hint: "예: 죽, 한식·백반, 국밥·탕" })}
        ${UI.field("message", "운영자에게 남길 말", { type: "textarea", hint: "영업시간·사업자 확인 자료는 심사 때 따로 받아요." })}
        <h2 class="bm-h3">사장님 계정</h2>
        ${UI.field("owner_name", "사장님 이름", { required: true, attrs: 'autocomplete="name"' })}
        ${UI.field("login_id", "아이디", { required: true, hint: "영어 소문자·숫자 4~20자", attrs: 'autocomplete="username" autocapitalize="none"' })}
        ${UI.field("password", "비밀번호", { type: "password", required: true, hint: "8자 이상, 아이디와 다르게", attrs: 'autocomplete="new-password"' })}
        <label class="bm-check"><input type="checkbox" name="agree_terms"><span class="bm-check__box"></span><span>이용약관에 동의해요 (꼭) — <a class="bm-link" href="/shared/legal/terms.html" target="_blank" rel="noopener">보기</a></span></label>
        <label class="bm-check"><input type="checkbox" name="agree_privacy"><span class="bm-check__box"></span><span>개인정보 처리방침에 동의해요 (꼭) — <a class="bm-link" href="/shared/legal/privacy.html" target="_blank" rel="noopener">보기</a></span></label>
        <p class="bm-error-text" id="ap-err" hidden></p>
        <div class="bm-actions bm-actions--row"><button type="submit" class="bm-btn bm-btn--primary">신청하기</button><a class="bm-btn" href="/merchant/" id="ap-back">로그인으로</a></div>
      </form></section>`;
    $("#ap-back").addEventListener("click", (ev) => { ev.preventDefault(); history.replaceState(null, "", "/merchant/"); boot(); });
    const f = $("#ap-form");
    f.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const err = $("#ap-err"); err.hidden = true;
      f.querySelectorAll("[data-field-err]").forEach((x) => x.remove());
      const body = { login_id: UI.val(f, "login_id"), password: f.querySelector("[name=password]").value, owner_name: UI.val(f, "owner_name"),
        business_name: UI.val(f, "business_name"), road_address: UI.val(f, "road_address"), agree_terms: UI.val(f, "agree_terms"), agree_privacy: UI.val(f, "agree_privacy") };
      ["phone", "category", "message"].forEach((k) => { const v = UI.val(f, k); if (v) body[k] = v; });
      const btn = f.querySelector("button[type=submit]"); btn.disabled = true;
      try {
        await API("POST", "/api/merchant/applications", body, { noRedirect: true });
        history.replaceState(null, "", "/merchant/");
        main.innerHTML = `<div class="bm-state" data-state="applied"><img class="bm-state__art" src="/shared/illust/sent.svg" alt="" width="240" height="180">
          <p class="bm-state__title">신청을 받았어요. 심사 결과를 알려 드릴게요.</p><p class="bm-state__desc">심사 상태는 이 화면에서 볼 수 있어요.</p>
          <button type="button" class="bm-btn bm-btn--primary" id="ap-go">심사 상태 보기</button></div>`;
        $("#ap-go").addEventListener("click", boot);
      } catch (e) {
        err.innerHTML = icon("alert") + esc(e.code === "already_applied" ? "이미 신청한 기록이 있어요. 로그인해서 심사 상태를 봐 주세요." : UI.errorText(e));
        err.hidden = false;
        if (e.fields) Object.entries(e.fields).forEach(([k, m]) => {
          const inp = f.querySelector(`[name="${k}"]`) || (k === "agree" ? f.querySelector("[name=agree_terms]") : null);
          if (!inp) return; const p = document.createElement("p"); p.className = "bm-error-text"; p.dataset.fieldErr = "1"; p.innerHTML = icon("alert") + esc(m);
          (inp.closest(".bm-field") || inp.closest(".bm-check") || inp).after(p);
        });
      } finally { btn.disabled = false; }
    });
  }

  async function start(me) {
    S.me = me;
    $("#logout").hidden = false;
    main.innerHTML = UI.stateLoading(2);
    try {
      const r = await API("GET", "/api/merchant/restaurants");
      S.rests = r.restaurants || [];
    } catch (e) {
      if (e.status === 401) return;
      main.innerHTML = `<h1 class="bm-h1">가게 관리</h1>` + UI.stateError(e, "GET /api/merchant/restaurants");
      const b = main.querySelector("[data-retry]"); if (b) b.addEventListener("click", () => start(me));
      return;
    }
    if (!S.rests.length) return showNoStore();
    const saved = Number(store.get("bm_merchant_rid"));
    S.rid = (S.rests.find((x) => x.id === saved) || S.rests[0]).id;
    S.rest = S.rests.find((x) => x.id === S.rid);
    S.poller = UI.events({ onEvents, onStatus: setConn });
    await S.poller.ready;
    renderShell();
    const h = location.hash.slice(1);
    showTab(TABS.some(([v]) => v === h) ? h : "orders");
    checkNew();
    setInterval(checkNew, 20000);
    setInterval(tickDeadlines, 1000);
  }

  /* 가게가 아직 없으면 신청 상태(GET applications/mine)를 보인다 */
  function showNoStore() {
    main.innerHTML = `<section class="bm-stack bm-stack--loose"><h1 class="bm-h1">입점 심사 상태</h1><div id="apps"></div>
      <p class="bm-notice">${icon("info")}<span class="bm-notice__main"><span class="bm-notice__title">승인돼야 가게가 열려요</span><span class="bm-notice__body">운영자가 승인하면 가게 관리 화면이 열려요. 승인 전에는 손님 화면에 "입점 준비 중"으로만 보여요.</span></span></p></section>`;
    const el = $("#apps");
    UI.load(el, () => API("GET", "/api/merchant/applications/mine"), (r) => {
      const list = r.applications || [];
      if (!list.length) { el.innerHTML = UI.stateEmpty("신청한 기록이 없어요", "입점 신청을 먼저 해 주세요.", `<a class="bm-btn bm-btn--primary" href="#apply" data-apply>입점 신청하기</a>`); return; }
      const lab = { submitted: ["심사 기다림", "warning"], reviewing: ["심사 중", "warning"], approved: ["승인", "success"], rejected: ["반려", "danger"], withdrawn: ["취소함", ""] };
      el.innerHTML = `<ul class="bm-list">${list.map((a) => { const [t, k] = lab[a.status] || [a.status, ""]; return `<li><div class="bm-list-row"><div class="bm-list-row__main">
        <p class="bm-list-row__title">${esc(a.business_name)} ${badge(t, k)}</p><p class="bm-list-row__sub">신청 ${esc(UI.kstFull(a.created_at))}${a.review_note ? " · " + (a.status === "rejected" ? "반려 이유: " : "메모: ") + esc(a.review_note) : ""}</p></div></div></li>`; }).join("")}</ul>`;
    }, "GET /api/merchant/applications/mine");
  }

  function renderShell() {
    const r = S.rest;
    $("#store-name").textContent = r.name;
    $("#store-badges").innerHTML = (r.is_demo || r.status === "demo" ? badge("데모 가게", "demo") : "") + (r.status && r.status !== "partner" && r.status !== "demo" ? " " + badge(r.status_label || r.status, "prep") : "");
    document.title = "밥마중 가게 관리 · " + r.name;
    renderOpenState();
    main.innerHTML = `<h1 class="bm-sr-only">${esc(r.name)} 가게 관리</h1>
      ${S.rests.length > 1 ? `<div class="ui-filters">${UI.selectField("rid", "관리할 가게", S.rests.map((x) => [x.id, x.name]), S.rid)}</div>` : ""}
      <div class="ui-shell ui-shell--side"><nav class="bm-tabs ui-nav" role="tablist" aria-label="가게 관리 메뉴" id="nav"></nav><section class="ui-panel" id="panel" aria-live="polite"></section></div>`;
    const sel = main.querySelector("[name=rid]");
    if (sel) sel.addEventListener("change", () => { store.set("bm_merchant_rid", sel.value); S.rid = Number(sel.value); S.rest = S.rests.find((x) => x.id === S.rid); S.seenPaid.clear(); S.newIds.clear(); S.primed = false; renderShell(); showTab(S.tab); checkNew(); });
    renderNav();
  }
  function renderNav(newCount) {
    const n = newCount ?? S.newCount ?? 0;
    UI.tabs($("#nav"), TABS.map(([v, t]) => [v, t, v === "orders" && n ? " " + badge(n + "건", "brand") : ""]), S.tab, (v) => showTab(v));
  }
  function showTab(v) {
    S.tab = v;
    history.replaceState(null, "", "#" + v);
    $("#nav").querySelectorAll("[data-tab]").forEach((x) => x.setAttribute("aria-selected", String(x.dataset.tab === v)));
    ({ orders: panelOrders, menus: panelMenus, hours: panelHours, sales: panelSales, inquiries: panelInquiries, info: panelInfo })[v]();
  }

  /* 머리줄 영업 상태: PUT open-state (auto 주문 받는 중 / paused 잠시 쉬기 / closed_today 오늘 휴무) */
  function renderOpenState() {
    const r = S.rest;
    const cur = r.open_state || (r.not_orderable_reason === "paused" ? "paused" : "auto");
    $("#store-state").hidden = false;
    UI.segment($("#open-seg"), [["auto", "주문 받는 중"], ["paused", "잠시 쉬기"], ["closed_today", "오늘 휴무"]], cur, async (v) => {
      try {
        const res = await UI.act(null, () => API("PUT", R() + "/open-state", { open_state: v }), v === "auto" ? "주문을 다시 받아요" : v === "paused" ? "잠시 주문을 받지 않아요" : "오늘은 문을 닫았어요");
        if (res && res.restaurant) S.rest = Object.assign(S.rest, res.restaurant);
        S.rest.open_state = v;
      } catch (e) { /* 실패하면 원래 값으로 */ }
      renderOpenState();
    });
  }

  /* ───────── 실시간: 이벤트 → 다시 읽기 ───────── */
  function onEvents(evs) {
    const touch = evs.some((e) => /^order\.|^delivery\.|^payment\.refund/.test(e.type));
    if (evs.some((e) => e.type === "order.cancel_requested")) live("손님이 취소를 요청했어요");
    if (touch) { checkNew(); if (S.tab === "orders") loadOrders(true); }
    if (evs.some((e) => /^inquiry\.|^review\./.test(e.type)) && S.tab === "inquiries") panelInquiries();
  }
  function setConn(ok) {
    S.connOk = ok;
    const n = $("#conn"); if (n) n.hidden = ok;
  }
  /* 새 주문(paid) 확인: 화면을 연 뒤에 들어온 주문만 "새로 들어옴"으로 강조(소리는 내지 않는다) */
  async function checkNew() {
    if (!S.rid) return;
    try {
      const r = await API("GET", R() + "/orders?status=new&limit=100", undefined, { noRedirect: true });
      const fresh = [];
      (r.orders || []).forEach((o) => { if (!S.seenPaid.has(o.id)) { S.seenPaid.add(o.id); if (S.primed) { S.newIds.add(o.id); fresh.push(o); } } });
      S.primed = true;
      S.newCount = (r.counts && r.counts.new) ?? (r.orders || []).length;
      renderNav();
      document.title = (S.newCount ? `(${S.newCount}) ` : "") + "밥마중 가게 관리 · " + S.rest.name;
      if (fresh.length) { live(`새 주문이 ${fresh.length}건 들어왔어요`); BM.toast(`새 주문 ${fresh.length}건이 들어왔어요`); if (S.tab === "orders") loadOrders(true); }
      if (!S.connOk) setConn(true);
    } catch (e) { if (UI.isNotReady(e)) return; setConn(false); }
  }

  /* ───────── M-02 주문 접수 ───────── */
  function panelOrders() {
    $("#panel").innerHTML = `<div class="bm-section-head"><h2 class="bm-h2">주문</h2><button type="button" class="bm-btn bm-btn--sm" id="o-reload">${icon("refresh")}다시 불러오기</button></div>
      <div class="bm-notice bm-notice--danger" id="conn" role="alert"${S.connOk ? " hidden" : ""}>${icon("x-circle")}<div class="bm-notice__main"><p class="bm-notice__title">주문을 받지 못하고 있어요. 연결을 확인해 주세요.</p><p class="bm-notice__body">다시 연결되면 저절로 새 주문을 불러와요.</p></div></div>
      <div class="bm-stats" id="o-stats"></div>
      <div class="bm-tabs" role="tablist" aria-label="주문 상태" id="o-tabs"></div>
      <div id="o-list"></div>
      <p class="bm-caption">모두 테스트 주문이에요. 실제 돈이 오가지 않아요. 새 주문은 정해진 시간 안에 접수하지 않으면 자동으로 취소되고 환불돼요.</p>`;
    $("#o-reload").addEventListener("click", () => { checkNew(); loadOrders(); });
    UI.tabs($("#o-tabs"), [["new", "새 주문"], ["in_progress", "진행 중"], ["done", "끝남"], ["all", "전체"]], S.orderTab, (v) => { S.orderTab = v; loadOrders(); });
    $("#o-list").addEventListener("click", onOrderClick);
    loadOrders();
  }
  async function loadOrders(quiet) {
    const el = $("#o-list"); if (!el) return;
    const today = UI.kstDate();
    const fetcher = async () => {
      const [list, done] = await Promise.all([
        API("GET", `${R()}/orders?status=${S.orderTab}&limit=50`),
        API("GET", `${R()}/orders?status=done&date=${today}&limit=100`).catch(() => null),
      ]);
      return { list, done };
    };
    const render = ({ list, done }) => {
      const c = list.counts || {};
      const doneN = done ? (done.orders || []).length + (done.has_more ? "+" : "") : "—";
      $("#o-stats").innerHTML = stat("새 주문", c.new ?? "—", "건") + stat("진행 중", c.in_progress ?? "—", "건") + stat("오늘 끝난 주문", doneN, "건");
      const orders = list.orders || [];
      if (!orders.length) { el.innerHTML = UI.stateEmpty(S.orderTab === "new" ? "새 주문이 없어요" : "이 목록에는 주문이 없어요", S.orderTab === "new" ? "새 주문이 들어오면 여기에 바로 보여요." : ""); return; }
      el.innerHTML = `<div class="bm-table-wrap"><table class="bm-table bm-table--stack"><thead><tr><th scope="col">주문 번호</th><th scope="col">시각</th><th scope="col">손님·받는 방법</th><th scope="col">메뉴</th><th scope="col" class="is-num">금액</th><th scope="col">상태</th><th scope="col">처리</th></tr></thead><tbody>${orders.map(orderRow).join("")}</tbody></table></div>`;
      tickDeadlines();
    };
    if (quiet && el.querySelector("table")) { try { render(await fetcher()); } catch (e) { /* 조용히 다음 기회에 */ } return; }
    UI.load(el, fetcher, render, "GET /api/merchant/restaurants/{rid}/orders");
  }
  const stat = (label, v, unit) => `<div class="bm-stat"><p class="bm-stat__label">${esc(label)}</p><p class="bm-stat__value ui-num">${esc(v)}<span class="bm-stat__unit">${esc(unit)}</span></p></div>`;
  function custBadge(label) {
    if (!label) return "";
    if (/어르신/.test(label)) return badge(label, "role-senior");
    if (/어린이|아동|아이/.test(label)) return badge(label, "role-child");
    return badge(label, "");
  }
  function orderRow(o) {
    const [kind, ic] = ST[o.status] || ["", "info"];
    const items = (o.items || []).map((i) => `${esc(i.name)} ${esc(i.quantity)}`).join(", ");
    const delivery = o.fulfillment === "pickup" ? badge("포장", "") : badge("배달", "");
    const cr = o.cancel_request && o.cancel_request.status === "pending";
    return `<tr data-id="${esc(o.id)}" class="${S.newIds.has(o.id) ? "is-new" : ""}">
      <td data-label="주문 번호" class="is-strong"><button type="button" class="bm-link" data-act="detail" data-id="${esc(o.id)}">${esc(o.id)}</button>${S.newIds.has(o.id) ? " " + badge("방금 들어옴", "brand") : ""}</td>
      <td data-label="시각">${esc(BM.kst(o.created_at))}</td>
      <td data-label="손님">${custBadge(o.customer_label)} ${delivery}${o.request_note ? `<span class="ui-note"><strong>문 앞 요청:</strong> ${esc(o.request_note)}</span>` : ""}</td>
      <td data-label="메뉴">${items}</td>
      <td data-label="금액" class="is-num">${esc(BM.won(o.amounts && o.amounts.total_amount))} ${o.is_test !== false ? TEST_BADGE : ""}</td>
      <td data-label="상태">${badge(o.status_label || o.status, kind, ic)}${cr ? " " + badge("취소 요청", "danger", "alert") : ""}${o.status === "paid" && o.accept_deadline_at ? `<br><span class="ui-deadline" data-deadline="${esc(o.accept_deadline_at)}"></span>` : ""}${o.est_prep_minutes ? `<br><span class="bm-caption">조리 ${esc(o.est_prep_minutes)}분 예상</span>` : ""}</td>
      <td><div class="bm-table__actions">${actionsFor(o)}</div></td></tr>`;
  }
  function actionsFor(o) {
    const b = (act, label, cls = "") => `<button type="button" class="bm-btn bm-btn--sm ${cls}" data-act="${act}" data-id="${esc(o.id)}" data-f="${esc(o.fulfillment)}">${esc(label)}</button>`;
    const out = [];
    if (o.cancel_request && o.cancel_request.status === "pending") out.push(b("cr-approve", "취소 요청 받아들이기", "bm-btn--danger"), b("cr-reject", "취소 요청 거절"));
    switch (o.status) {
      case "paid": out.push(b("accept", "접수", "bm-btn--primary"), b("reject", "거절", "bm-btn--danger")); break;
      case "accepted": out.push(b("start", "조리 시작", "bm-btn--primary"), b("cancel", "취소", "bm-btn--danger")); break;
      case "cooking": out.push(b("ready", "조리 끝", "bm-btn--primary"), b("cancel", "취소", "bm-btn--danger")); break;
      case "ready":
        if (o.fulfillment === "pickup") out.push(b("complete", "손님이 가져갔어요", "bm-btn--primary"));
        else out.push(b("dispatch", "가게에서 직접 배달 출발", "bm-btn--primary"), b("testdel", "테스트 배달 요청"));
        out.push(b("cancel", "취소", "bm-btn--danger")); break;
      case "delivering": out.push(b("complete", "배달 끝(도착)", "bm-btn--primary")); break;
    }
    out.push(b("detail", "자세히"));
    return out.join("");
  }
  function tickDeadlines() {
    document.querySelectorAll("[data-deadline]").forEach((el) => {
      const left = Math.round((new Date(el.dataset.deadline).getTime() - Date.now()) / 1000);
      el.classList.toggle("is-late", left <= 60);
      el.textContent = left <= 0 ? "접수 시간이 지났어요(곧 자동 취소·환불)" : left >= 3600 ? "접수 남은 시간 1시간 넘게" : `접수 남은 시간 ${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")}`;
    });
  }
  async function onOrderClick(ev) {
    const btn = ev.target.closest("[data-act]"); if (!btn) return;
    const id = btn.dataset.id, a = btn.dataset.act, O = "/api/merchant/orders/" + encodeURIComponent(id);
    S.newIds.delete(id);
    const after = () => { loadOrders(true); checkNew(); };
    const run = async (fn, ok) => { try { await UI.act(btn, fn, ok); } catch (e) { /* 토스트로 알림 */ } after(); };
    if (a === "detail") return showOrder(id);
    if (a === "accept") {
      const def = (S.rest && S.rest.prep_minutes_default) || 15;
      const r = await UI.sheet({ title: "이 주문을 접수할까요?", desc: "음식이 준비되는 데 걸릴 시간을 골라 주세요. 손님 화면에 보여요.",
        body: `<div class="bm-field"><span class="bm-label" id="pm-l">예상 조리 시간</span><div class="bm-segment" role="group" aria-labelledby="pm-l" id="pm-seg"></div></div>${UI.field("prep_minutes", "직접 적기(분)", { type: "number", value: def, attrs: 'min="1" max="180" inputmode="numeric"' })}`,
        onOpen: (box) => UI.segment(box.querySelector("#pm-seg"), [[10, "10분"], [15, "15분"], [20, "20분"], [30, "30분"]], def, (v) => (box.querySelector("[name=prep_minutes]").value = v)),
        submit: { label: "접수하기", run: (box) => API("POST", O + "/accept", { prep_minutes: Number(UI.val(box, "prep_minutes")) }) } });
      if (r) BM.toast("접수했어요"); return after();
    }
    if (a === "reject" || a === "cancel") {
      const r = await UI.sheet({ title: a === "reject" ? "이 주문을 거절할까요?" : "이 주문을 취소할까요?", role: "alertdialog",
        desc: "손님에게 전액 환불돼요(테스트 결제). 이유를 골라 주세요.",
        body: `<div class="bm-stack" role="radiogroup" aria-label="이유">${REASONS.map(([v, t], i) => `<label class="bm-check"><input type="radio" name="reason_code" value="${v}"${i === 0 ? " checked" : ""}><span class="bm-check__box"></span><span>${esc(t)}</span></label>`).join("")}</div>${UI.field("note", "손님에게 남길 말(선택)", { type: "textarea" })}`,
        submit: { label: a === "reject" ? "거절하기" : "취소하기", kind: "bm-btn--danger-fill", run: (box) => {
          const body = { reason_code: box.querySelector("[name=reason_code]:checked").value }; const n = UI.val(box, "note"); if (n) body.note = n;
          return API("POST", O + (a === "reject" ? "/reject" : "/cancel"), body); } }, cancelLabel: "그대로 두기" });
      if (r) BM.toast(a === "reject" ? "거절했어요. 환불을 시작했어요" : "취소했어요. 환불을 시작했어요"); return after();
    }
    if (a === "cr-approve" || a === "cr-reject") {
      const yes = a === "cr-approve";
      const r = await UI.sheet({ title: yes ? "손님의 취소 요청을 받아들일까요?" : "취소 요청을 거절할까요?", desc: yes ? "주문이 취소되고 전액 환불돼요(테스트 결제)." : "주문은 계속 진행되고 손님에게 알려요.",
        body: UI.field("note", "손님에게 남길 말(선택)", { type: "textarea" }), role: "alertdialog",
        submit: { label: yes ? "받아들이기" : "거절하기", kind: yes ? "bm-btn--danger-fill" : "bm-btn--primary", run: (box) => { const n = UI.val(box, "note"); return API("POST", O + "/cancel-request/" + (yes ? "approve" : "reject"), n ? { note: n } : {}); } } });
      if (r) BM.toast(yes ? "취소 요청을 받아들였어요" : "취소 요청을 거절했어요"); return after();
    }
    if (a === "start") return run(() => API("POST", O + "/start-cooking"), "조리를 시작했어요");
    if (a === "ready") return run(() => API("POST", O + "/ready"), "조리가 끝났어요");
    if (a === "dispatch") return run(() => API("POST", O + "/dispatch"), "배달을 출발했어요");
    if (a === "complete") return run(() => API("POST", O + "/complete"), "주문을 마쳤어요");
    if (a === "testdel") return run(() => API("POST", "/api/delivery/test/orders/" + encodeURIComponent(id) + "/advance", { to: "assigned" }), "테스트 배달을 요청했어요(실제 배달 아님)");
  }

  /* M-03 주문 상세 + 테스트 배달 손으로 넘기기 */
  async function showOrder(id) {
    let o;
    try { o = (await API("GET", "/api/merchant/orders/" + encodeURIComponent(id))).order; }
    catch (e) { if (e.status !== 401) BM.toast(UI.errorText(e)); return; }
    const hist = (o.history || []).map((h, i, arr) => `<li class="bm-timeline__item ${i === arr.length - 1 ? "is-current" : "is-done"}"><span class="bm-timeline__dot"></span><div class="bm-timeline__main"><p class="bm-timeline__title">${esc(h.label || h.status)}${h.demo_auto ? " " + badge("데모 자동 진행", "demo") : ""}</p><p class="bm-timeline__meta">${esc(BM.kst(h.at))}${h.reason_code ? " · 이유 " + esc(h.reason_code) : ""}</p></div></li>`).join("");
    const a = o.amounts || {};
    const body = `<p>${custBadge(o.customer_label)} ${badge(o.fulfillment === "pickup" ? "포장" : "배달", "")} ${TEST_BADGE}</p>
      <dl class="bm-summary">${(o.items || []).map((i) => `<div class="bm-summary__row"><dt>${esc(i.name)} ${esc(i.quantity)}개${(i.options || []).length ? " (" + i.options.map((x) => esc(x.name)).join(", ") + ")" : ""}</dt><dd>${esc(BM.won(i.line_amount))}</dd></div>`).join("")}
        <div class="bm-summary__row"><dt>배달비</dt><dd>${esc(BM.won(a.delivery_fee))}</dd></div>
        ${a.discount_amount ? `<div class="bm-summary__row"><dt>할인</dt><dd>-${esc(BM.won(a.discount_amount))}</dd></div>` : ""}
        <div class="bm-summary__row bm-summary__row--total"><dt>합계(테스트 결제)</dt><dd>${esc(BM.won(a.total_amount))}</dd></div></dl>
      ${o.request_note ? `<p class="bm-notice bm-notice--warning">${icon("info")}<span class="bm-notice__main"><span class="bm-notice__title">문 앞 요청</span><span class="bm-notice__body">${esc(o.request_note)}</span></span></p>` : ""}
      ${o.address_text ? `<dl class="ui-kv"><dt>받는 곳</dt><dd>${esc(o.address_text)}</dd></dl>` : ""}
      <h3 class="bm-h3">진행 기록</h3><ol class="bm-timeline">${hist || "<li>기록이 없어요</li>"}</ol>
      ${o.fulfillment !== "pickup" ? `<h3 class="bm-h3">테스트 배달</h3><div id="dl-box">${UI.stateLoading(1)}</div>` : ""}`;
    UI.sheet({ title: "주문 " + o.id, body, onOpen: (box) => {
      const dl = box.querySelector("#dl-box"); if (!dl) return;
      const draw = () => API("GET", "/api/orders/" + encodeURIComponent(o.id) + "/delivery").then((r) => {
        const d = r.delivery;
        dl.innerHTML = `<p class="bm-notice bm-notice--demo">${icon("info")}<span class="bm-notice__main"><span class="bm-notice__title">${esc(r.notice || "테스트 배달이에요. 실제로 배달되지 않아요.")}</span></span></p>
          <p>${d ? `배달 상태: <strong>${esc(d.status)}</strong> (${esc(d.adapter === "test" ? "테스트 배달 어댑터" : "가게 직접 배달")})${d.eta_at ? " · 도착 예상 " + esc(BM.kst(d.eta_at)) : ""}` : "아직 배달 요청이 없어요."}</p>
          <div class="bm-actions bm-actions--row">${[["assigned", "배달원 배정"], ["picked_up", "음식 가져감"], ["delivered", "도착"], ["failed", "배달 실패"]].map(([v, t]) => `<button type="button" class="bm-btn bm-btn--sm" data-adv="${v}">${t}</button>`).join("")}</div>`;
        dl.querySelectorAll("[data-adv]").forEach((b) => b.addEventListener("click", async () => {
          try { await UI.act(b, () => API("POST", "/api/delivery/test/orders/" + encodeURIComponent(o.id) + "/advance", { to: b.dataset.adv }), "테스트 배달 상태를 바꿨어요"); draw(); loadOrders(true); } catch (e) { /* 토스트 */ }
        }));
      }).catch((e) => { dl.innerHTML = UI.stateError(e, "GET /api/orders/{id}/delivery"); });
      draw();
    } });
  }

  /* ───────── M-04 메뉴 관리 ───────── */
  function panelMenus() {
    $("#panel").innerHTML = `<div class="bm-section-head"><h2 class="bm-h2">메뉴</h2><button type="button" class="bm-btn bm-btn--primary" id="m-add">${icon("plus")}메뉴 추가</button></div>
      <p class="bm-caption">알레르기 재료를 비워 두면 손님 화면에 "알레르기 정보 없음"으로 보여요. "표시할 재료 없음"은 따로 골라야 해요.</p><div id="m-list"></div>`;
    $("#m-add").addEventListener("click", () => menuForm(null));
    loadMenus();
  }
  function loadMenus() {
    const el = $("#m-list");
    UI.load(el, () => API("GET", R() + "/menus"), (r) => {
      S.cats = r.menu_categories || [];
      const menus = r.menus || [];
      S.menus = menus;
      if (!menus.length) { el.innerHTML = UI.stateEmpty("등록한 메뉴가 없어요", "메뉴를 추가하면 손님이 고를 수 있어요.", `<button type="button" class="bm-btn bm-btn--primary" data-add>메뉴 추가</button>`); el.querySelector("[data-add]").addEventListener("click", () => menuForm(null)); return; }
      el.innerHTML = `<div class="bm-table-wrap"><table class="bm-table bm-table--stack"><thead><tr><th scope="col">메뉴</th><th scope="col">분류</th><th scope="col" class="is-num">가격</th><th scope="col">알레르기 재료</th><th scope="col">판매</th><th scope="col">품절</th><th scope="col">처리</th></tr></thead><tbody>${menus.map((m) => `<tr data-mid="${m.id}">
        <td data-label="메뉴" class="is-strong">${esc(m.name)}${m.image_is_example ? " " + badge("예시 이미지", "sample") : ""}${m.description ? `<br><span class="bm-caption">${esc(m.description)}</span>` : ""}${(m.option_groups || []).length ? `<br><span class="bm-caption">고르기 ${m.option_groups.length}묶음</span>` : ""}</td>
        <td data-label="분류">${esc((m.category && m.category.name) || "—")}</td>
        <td data-label="가격" class="is-num">${esc(BM.won(m.price))}</td>
        <td data-label="알레르기">${m.allergen_status === "unknown" || m.allergens == null ? badge("정보 없음", "warning") : m.allergens.length ? esc(m.allergens.join(", ")) : "표시할 재료 없음(가게가 알림)"}</td>
        <td data-label="판매"><label class="bm-switch"><span class="bm-sr-only">${esc(m.name)} 판매</span><input type="checkbox" role="switch" data-avail="${m.id}"${m.is_available !== false ? " checked" : ""}><span class="bm-switch__track"></span></label></td>
        <td data-label="품절"><label class="bm-switch"><span class="bm-sr-only">${esc(m.name)} 품절</span><input type="checkbox" role="switch" data-soldout="${m.id}"${m.sold_out ? " checked" : ""}><span class="bm-switch__track"></span></label></td>
        <td><div class="bm-table__actions"><button type="button" class="bm-btn bm-btn--sm" data-medit="${m.id}">${icon("edit")}고치기</button><button type="button" class="bm-btn bm-btn--sm" data-mopt="${m.id}">고르기 묶음</button><button type="button" class="bm-btn bm-btn--sm bm-btn--danger" data-mdel="${m.id}">${icon("trash")}지우기</button></div></td></tr>`).join("")}</tbody></table></div>`;
      el.querySelectorAll("[data-avail]").forEach((c) => c.addEventListener("change", async () => {
        try { await UI.act(c, () => API("PATCH", "/api/merchant/menus/" + c.dataset.avail, { is_available: c.checked }), c.checked ? "판매를 다시 시작했어요" : "판매를 멈췄어요"); } catch (e) { c.checked = !c.checked; }
      }));
      el.querySelectorAll("[data-soldout]").forEach((c) => c.addEventListener("change", async () => {
        try { await UI.act(c, () => API("PUT", "/api/merchant/menus/" + c.dataset.soldout + "/sold-out", { sold_out: c.checked }), c.checked ? "품절로 바꿨어요" : "다시 팔아요"); } catch (e) { c.checked = !c.checked; }
      }));
      el.querySelectorAll("[data-medit]").forEach((b) => b.addEventListener("click", () => menuForm(S.menus.find((m) => String(m.id) === b.dataset.medit))));
      el.querySelectorAll("[data-mopt]").forEach((b) => b.addEventListener("click", () => optionForm(S.menus.find((m) => String(m.id) === b.dataset.mopt))));
      el.querySelectorAll("[data-mdel]").forEach((b) => b.addEventListener("click", async () => {
        const m = S.menus.find((x) => String(x.id) === b.dataset.mdel);
        if (!(await UI.confirm(`'${m.name}' 메뉴를 지울까요?`, "손님 화면에서 사라져요. 이미 들어온 주문 기록은 남아요.", "지우기"))) return;
        try { await UI.act(b, () => API("DELETE", "/api/merchant/menus/" + m.id), "메뉴를 지웠어요"); } catch (e) { /* 토스트 */ }
        loadMenus();
      }));
    }, "GET /api/merchant/restaurants/{rid}/menus");
  }
  async function menuForm(m) {
    const unknown = m ? m.allergens == null : true;
    const have = new Set((m && m.allergens) || []);
    const body = `${UI.field("name", "메뉴 이름", { value: m ? m.name : "", required: true })}
      ${UI.field("price", "가격(원)", { type: "number", value: m && m.price != null ? m.price : "", required: true, attrs: 'min="0" step="100" inputmode="numeric"' })}
      ${UI.field("description", "설명", { type: "textarea", value: (m && m.description) || "" })}
      ${UI.field("category_name", "메뉴 분류", { value: (m && m.category && m.category.name) || "", attrs: 'list="cat-list"', hint: "예: 죽, 정식, 반찬" })}<datalist id="cat-list">${(S.cats || []).map((c) => `<option value="${esc(c.name)}">`).join("")}</datalist>
      ${UI.field("tags", "특징(쉼표로 나눠 적기)", { value: ((m && m.tags) || []).join(", "), hint: "예: 부드러움, 순한 맛" })}
      <fieldset class="bm-field" style="border:0;padding:0;margin:0"><legend class="bm-label">알레르기 재료</legend>
        <label class="bm-check"><input type="radio" name="al_mode" value="unknown"${unknown ? " checked" : ""}><span class="bm-check__box"></span><span>정보 없음(모름) — 손님에게 "알레르기 정보가 확인되지 않았어요"로 보여요</span></label>
        <label class="bm-check"><input type="radio" name="al_mode" value="declared"${unknown ? "" : " checked"}><span class="bm-check__box"></span><span>가게가 알리는 재료(아래에서 고르기, 하나도 없으면 "표시할 재료 없음")</span></label>
        <div class="bm-chips" role="group" aria-label="알레르기 재료" id="al-chips">${ALLERGENS.map((x) => `<button type="button" class="bm-chip" data-al="${esc(x)}" aria-pressed="${have.has(x)}">${esc(x)}</button>`).join("")}</div></fieldset>
      ${UI.field("ingredients_text", "들어간 재료(선택)", { type: "textarea", value: (m && m.ingredients_text) || "" })}`;
    const r = await UI.sheet({ title: m ? "메뉴 고치기" : "메뉴 추가", body, onOpen: (box) => {
      box.querySelectorAll("[data-al]").forEach((c) => c.addEventListener("click", () => { c.setAttribute("aria-pressed", String(c.getAttribute("aria-pressed") !== "true")); box.querySelector("[name=al_mode][value=declared]").checked = true; }));
    }, submit: { label: m ? "저장하기" : "추가하기", run: (box) => {
      const body = { name: UI.val(box, "name"), price: UI.numOrNull(UI.val(box, "price")), description: UI.val(box, "description") || null };
      const cat = UI.val(box, "category_name"); if (cat) body.category_name = cat;
      body.tags = UI.val(box, "tags").split(",").map((s) => s.trim()).filter(Boolean);
      body.allergens = box.querySelector("[name=al_mode]:checked").value === "unknown" ? null : [...box.querySelectorAll("[data-al][aria-pressed=true]")].map((c) => c.dataset.al);
      const ing = UI.val(box, "ingredients_text"); if (ing) body.ingredients_text = ing;
      return m ? API("PATCH", "/api/merchant/menus/" + m.id, body) : API("POST", R() + "/menus", body);
    } } });
    if (r) { BM.toast(m ? "메뉴를 고쳤어요" : "메뉴를 추가했어요"); loadMenus(); }
  }
  /* 고르기 묶음(옵션) 통째 교체: PUT /api/merchant/menus/{id}/option-groups */
  async function optionForm(m) {
    const groupHtml = (g = { name: "", min_select: 0, max_select: 1, options: [] }) => `<div class="ui-optgroup bm-stack bm-stack--tight" data-og>
      ${UI.field("og_name", "묶음 이름", { value: g.name, hint: "예: 밥 양, 맵기" })}
      <div class="bm-row">${UI.field("og_min", "최소 고르기", { type: "number", value: g.min_select, attrs: 'min="0" inputmode="numeric"' })}${UI.field("og_max", "최대 고르기", { type: "number", value: g.max_select, attrs: 'min="1" inputmode="numeric"' })}</div>
      ${UI.field("og_opts", "고를 것(한 줄에 하나: 이름, 추가 금액)", { type: "textarea", value: (g.options || []).map((o) => `${o.name}, ${o.price_delta || 0}${o.is_available === false ? ", 품절" : ""}`).join("\n"), hint: "예: 곱빼기, 1000  /  끝에 ', 품절' 을 붙이면 고를 수 없게 돼요" })}
      <button type="button" class="bm-btn bm-btn--sm bm-btn--danger" data-og-del>이 묶음 빼기</button></div>`;
    const r = await UI.sheet({ title: `'${m.name}' 고르기 묶음`, desc: "저장하면 이 메뉴의 고르기 묶음이 아래 내용으로 통째로 바뀌어요.",
      body: `<div class="bm-stack" id="og-list">${(m.option_groups || []).map(groupHtml).join("")}</div><button type="button" class="bm-btn" id="og-add">${icon("plus")}묶음 더하기</button>`,
      onOpen: (box) => {
        const list = box.querySelector("#og-list");
        const bindDel = () => list.querySelectorAll("[data-og-del]").forEach((b) => (b.onclick = () => b.closest("[data-og]").remove()));
        box.querySelector("#og-add").addEventListener("click", () => { list.insertAdjacentHTML("beforeend", groupHtml()); bindDel(); });
        bindDel();
      },
      submit: { label: "저장하기", run: (box) => {
        const groups = [...box.querySelectorAll("[data-og]")].map((g) => ({
          name: UI.val(g, "og_name"), min_select: Number(UI.val(g, "og_min") || 0), max_select: Number(UI.val(g, "og_max") || 1),
          options: UI.val(g, "og_opts").split("\n").map((l) => l.split(",").map((s) => s.trim())).filter((p) => p[0]).map((p) => {
            const o = { name: p[0], price_delta: Number(p[1] || 0) }; if (p[2] === "품절") o.is_available = false; return o; }),
        }));
        return API("PUT", "/api/merchant/menus/" + m.id + "/option-groups", { option_groups: groups });
      } } });
    if (r) { BM.toast("고르기 묶음을 저장했어요"); loadMenus(); }
  }

  /* ───────── M-05 영업시간 ───────── */
  function panelHours() {
    $("#panel").innerHTML = `<h2 class="bm-h2">영업시간</h2>
      <p class="bm-sub">요일마다 여는 시각과 닫는 시각을 적어요. 오늘만 쉬려면 위쪽 "오늘 휴무"를 눌러요.</p><div id="h-box"></div>`;
    const el = $("#h-box");
    UI.load(el, () => API("GET", R()), (r) => {
      const rest = r.restaurant || r; S.rest = Object.assign(S.rest, rest);
      const hours = rest.hours || [];
      const row = (d) => { const h = hours.find((x) => x.weekday === d) || { weekday: d, closed: !hours.length ? false : true, open_time: "", close_time: "" };
        return `<div class="ui-hours__row" data-wd="${d}"><strong>${WEEK[d]}요일</strong>${UI.switchField("open_" + d, "영업", !h.closed, "여는 날", "쉬는 날")}
          ${UI.field("ot_" + d, "여는 시각", { type: "time", value: h.open_time || "" })}${UI.field("ct_" + d, "닫는 시각", { type: "time", value: h.close_time || "" })}
          ${UI.field("bs_" + d, "쉬는 시간 시작", { type: "time", value: h.break_start || "" })}${UI.field("be_" + d, "쉬는 시간 끝", { type: "time", value: h.break_end || "" })}</div>`; };
      el.innerHTML = `${hours.length ? "" : `<p class="bm-notice bm-notice--warning">${icon("alert")}<span class="bm-notice__main"><span class="bm-notice__title">영업시간이 아직 없어요</span><span class="bm-notice__body">영업시간이 없으면 손님 화면에 "영업시간 미확인"으로 보이고 주문을 받을 수 없어요.</span></span></p>`}
        <form class="bm-card ui-hours" id="h-form">${[0, 1, 2, 3, 4, 5, 6].map(row).join("")}<p class="bm-error-text" id="h-err" hidden></p>
        <button type="submit" class="bm-btn bm-btn--primary">영업시간 저장</button></form>`;
      $("#h-form").addEventListener("submit", async (ev) => {
        ev.preventDefault(); const f = ev.target, err = $("#h-err"); err.hidden = true;
        const body = { hours: [0, 1, 2, 3, 4, 5, 6].map((d) => { const open = UI.val(f, "open_" + d);
          const h = { weekday: d, closed: !open, open_time: UI.val(f, "ot_" + d) || null, close_time: UI.val(f, "ct_" + d) || null };
          const bs = UI.val(f, "bs_" + d), be = UI.val(f, "be_" + d); if (bs) h.break_start = bs; if (be) h.break_end = be; return h; }) };
        try { const res = await UI.act(f.querySelector("button[type=submit]"), () => API("PUT", R() + "/hours", body), "영업시간을 저장했어요"); if (res && res.restaurant) S.rest = Object.assign(S.rest, res.restaurant); }
        catch (e) { err.innerHTML = icon("alert") + esc(e.code === "invalid_hours" ? (e.message || "시각을 다시 확인해 주세요") : "저장하지 못했어요. " + UI.errorText(e)); err.hidden = false; }
      });
    }, "GET /api/merchant/restaurants/{rid}");
  }

  /* ───────── M-06 판매·정산(테스트 결제 기준) ───────── */
  function panelSales() {
    $("#panel").innerHTML = `<h2 class="bm-h2">판매·정산</h2>
      <p class="bm-notice bm-notice--demo">${icon("info")}<span class="bm-notice__main"><span class="bm-notice__title">테스트 주문 기준이에요. 실제 정산이 아니에요.</span><span class="bm-notice__body">수수료와 실제 정산은 계약 전이라 정해지지 않았어요.</span></span></p>
      <div class="ui-filters"><div class="bm-field"><span class="bm-label" id="sp-l">기간</span><div class="bm-segment" role="group" aria-labelledby="sp-l" id="sp-seg"></div></div>
        <div class="bm-field"><span class="bm-label" id="sg-l">나눠 보기</span><div class="bm-segment" role="group" aria-labelledby="sg-l" id="sg-seg"></div></div></div>
      <div class="bm-stats" id="s-stats"></div><div id="s-rows"></div>
      <div class="bm-section-head"><h3 class="bm-h3">월별 정산(테스트)</h3><div class="bm-field"><label class="bm-label" for="st-m">달</label><input class="bm-input" type="month" id="st-m" value="${UI.kstDate().slice(0, 7)}"></div></div>
      <div id="s-settle"></div>`;
    S.salesPeriod = S.salesPeriod || "week"; S.salesGroup = S.salesGroup || "day";
    UI.segment($("#sp-seg"), [["today", "오늘"], ["week", "최근 7일"], ["month", "최근 30일"]], S.salesPeriod, (v) => { S.salesPeriod = v; loadSales(); });
    UI.segment($("#sg-seg"), [["day", "날짜별"], ["menu", "메뉴별"]], S.salesGroup, (v) => { S.salesGroup = v; loadSales(); });
    $("#st-m").addEventListener("change", loadSettle);
    loadSales(); loadSettle();
  }
  function loadSales() {
    const to = UI.kstDate(), from = S.salesPeriod === "today" ? to : UI.addDays(to, S.salesPeriod === "week" ? -6 : -29);
    const el = $("#s-rows");
    UI.load(el, () => API("GET", `${R()}/sales?from=${from}&to=${to}&group=${S.salesGroup}`), (r) => {
      const s = r.summary || {};
      $("#s-stats").innerHTML = stat("주문 수", s.order_count ?? 0, "건") + stat("매출", (s.gross_amount ?? 0).toLocaleString("ko-KR"), "원") + stat("환불·취소", (s.refund_amount ?? 0).toLocaleString("ko-KR"), "원") + stat("환불 뺀 금액", (s.net_amount ?? 0).toLocaleString("ko-KR"), "원");
      const rows = r.rows || [];
      if (!rows.length) { el.innerHTML = UI.stateEmpty("이 기간에는 판매한 주문이 없어요", ""); return; }
      const key = (x) => x.date || x.day || x.menu_name || x.name || x.label || "";
      el.innerHTML = `<div class="bm-table-wrap"><table class="bm-table bm-table--stack"><thead><tr><th scope="col">${S.salesGroup === "menu" ? "메뉴" : "날짜"}</th><th scope="col" class="is-num">주문 수</th><th scope="col" class="is-num">매출</th><th scope="col" class="is-num">환불</th><th scope="col" class="is-num">환불 뺀 금액</th></tr></thead><tbody>${rows.map((x) => `<tr>
        <td data-label="${S.salesGroup === "menu" ? "메뉴" : "날짜"}" class="is-strong">${esc(key(x))}</td><td data-label="주문 수" class="is-num">${esc(x.order_count ?? x.quantity ?? "—")}</td>
        <td data-label="매출" class="is-num">${esc(BM.won(x.gross_amount))}</td><td data-label="환불" class="is-num">${esc(x.refund_amount == null ? "—" : BM.won(x.refund_amount))}</td><td data-label="환불 뺀 금액" class="is-num">${esc(x.net_amount == null ? "—" : BM.won(x.net_amount))}</td></tr>`).join("")}</tbody></table></div>`;
    }, "GET /api/merchant/restaurants/{rid}/sales");
  }
  function loadSettle() {
    const el = $("#s-settle"), month = $("#st-m").value;
    UI.load(el, () => API("GET", `${R()}/settlements?month=${month}`), (r) => {
      const list = r.settlements || [];
      if (!list.length) { el.innerHTML = UI.stateEmpty("이 기간에는 정산할 주문이 없어요", r.note || ""); return; }
      el.innerHTML = `<div class="bm-table-wrap"><table class="bm-table bm-table--stack"><thead><tr><th scope="col">기간</th><th scope="col" class="is-num">주문 수</th><th scope="col" class="is-num">매출</th><th scope="col" class="is-num">환불</th><th scope="col" class="is-num">수수료</th><th scope="col" class="is-num">정산 금액</th></tr></thead><tbody>${list.map((x) => `<tr>
        <td data-label="기간" class="is-strong">${esc(x.period_start)} ~ ${esc(x.period_end)} ${TEST_BADGE}</td><td data-label="주문 수" class="is-num">${esc(x.order_count)}</td><td data-label="매출" class="is-num">${esc(BM.won(x.gross_amount))}</td>
        <td data-label="환불" class="is-num">${esc(BM.won(x.refund_amount))}</td><td data-label="수수료" class="is-num">${x.fee_amount == null ? "계약 전(정해지지 않음)" : esc(BM.won(x.fee_amount))}</td><td data-label="정산 금액" class="is-num">${esc(BM.won(x.net_amount))}</td></tr>`).join("")}</tbody></table></div>${r.note ? `<p class="bm-caption">${esc(r.note)}</p>` : ""}`;
    }, "GET /api/merchant/restaurants/{rid}/settlements");
  }

  /* ───────── M-07 문의·리뷰 ───────── */
  function panelInquiries() {
    $("#panel").innerHTML = `<h2 class="bm-h2">손님 문의</h2><div id="q-list"></div><h2 class="bm-h2">리뷰</h2><div id="rv-list"></div>`;
    const el = $("#q-list");
    const ST_Q = { open: ["답을 기다려요", "warning"], answered: ["답했어요", "success"], closed: ["끝남", ""] };
    UI.load(el, () => API("GET", R() + "/inquiries"), (r) => {
      const list = r.inquiries || [];
      if (!list.length) { el.innerHTML = UI.stateEmpty("들어온 문의가 없어요", ""); return; }
      el.innerHTML = `<ul class="bm-list">${list.map((q) => { const [t, k] = ST_Q[q.status] || [q.status, ""]; return `<li><button type="button" class="bm-list-row" data-q="${q.id}"><span class="bm-list-row__main">
        <span class="bm-list-row__title">${esc(q.title)} ${badge(t, k)}</span><span class="bm-list-row__sub">${esc(UI.kstFull(q.created_at))}${q.order_id ? " · 주문 " + esc(q.order_id) : ""}${q.category ? " · " + esc(q.category) : ""}</span></span><span class="bm-list-row__chev">${icon("chevron-right")}</span></button></li>`; }).join("")}</ul>`;
      el.querySelectorAll("[data-q]").forEach((b) => b.addEventListener("click", async () => {
        const q = list.find((x) => String(x.id) === b.dataset.q);
        const msgs = (q.messages || []).map((m) => `<div class="ui-msg${m.author_role === "merchant" ? " ui-msg--mine" : ""}"><p class="bm-caption">${esc(m.author_role === "merchant" ? "우리 가게" : "손님")} · ${esc(BM.kst(m.created_at))}</p><p>${esc(m.body)}</p></div>`).join("");
        const ok = await UI.sheet({ title: q.title, body: `<div class="ui-msgs">${msgs || (q.body ? `<div class="ui-msg"><p>${esc(q.body)}</p></div>` : "<p class=\"bm-sub\">내용을 불러오지 못했어요</p>")}</div>${UI.field("body", "답변", { type: "textarea" })}`,
          submit: { label: "답변 보내기", run: (box) => API("POST", "/api/merchant/inquiries/" + q.id + "/reply", { body: UI.val(box, "body") }) } });
        if (ok) { BM.toast("답변을 보냈어요"); panelInquiries(); }
      }));
    }, "GET /api/merchant/restaurants/{rid}/inquiries");
    const rv = $("#rv-list");
    UI.load(rv, () => API("GET", "/api/restaurants/" + S.rid + "/reviews?limit=30"), (r) => {
      const list = r.reviews || [];
      if (!list.length) { rv.innerHTML = UI.stateEmpty("아직 리뷰가 없어요", "별점은 리뷰가 있을 때만 보여요."); return; }
      rv.innerHTML = `<ul class="bm-list">${list.map((x) => `<li><div class="bm-list-row"><div class="bm-list-row__main"><p class="bm-list-row__title">${esc(x.author_name)} · 별 ${esc(x.rating)}개${x.is_demo ? " " + badge("데모 리뷰", "demo") : ""}</p>
        <p class="bm-list-row__sub">${esc(x.body || "")}</p>${x.merchant_reply ? `<p class="bm-caption">사장님 답글: ${esc(x.merchant_reply)}</p>` : ""}</div><div class="bm-list-row__trail"><button type="button" class="bm-btn bm-btn--sm" data-rv="${x.id}">${x.merchant_reply ? "답글 고치기" : "답글 달기"}</button></div></div></li>`).join("")}</ul>`;
      rv.querySelectorAll("[data-rv]").forEach((b) => b.addEventListener("click", async () => {
        const x = list.find((y) => String(y.id) === b.dataset.rv);
        const ok = await UI.sheet({ title: "리뷰 답글", desc: x.body || "", body: UI.field("body", "답글", { type: "textarea", value: x.merchant_reply || "" }),
          submit: { label: "올리기", run: (box) => API("POST", "/api/merchant/reviews/" + x.id + "/reply", { body: UI.val(box, "body") }) } });
        if (ok) { BM.toast("답글을 올렸어요"); panelInquiries(); }
      }));
    }, "GET /api/restaurants/{id}/reviews");
  }

  /* ───────── 가게 정보 ───────── */
  function panelInfo() {
    $("#panel").innerHTML = `<h2 class="bm-h2">가게 정보</h2><div id="i-box"></div><h2 class="bm-h2">입점 신청 기록</h2><div id="i-apps"></div>`;
    const el = $("#i-box");
    UI.load(el, () => API("GET", R()), (r) => {
      const x = r.restaurant || r; S.rest = Object.assign(S.rest, x);
      const tri = (v) => (v == null ? "" : v ? "1" : "0");
      const triOpts = [["", "확인 안 됨"], ["1", "가능"], ["0", "안 함"]];
      el.innerHTML = `<form class="bm-card bm-stack" id="i-form">
        <p>${badge(x.status_label || x.status, x.status === "demo" ? "demo" : x.status === "partner" ? "success" : "prep")} ${x.orderable ? badge("지금 주문 받을 수 있어요", "success") : badge("지금 주문 못 받아요" + (x.not_orderable_reason ? " (" + x.not_orderable_reason + ")" : ""), "warning")}</p>
        ${UI.field("name", "가게 이름", { value: x.name })}${UI.field("description", "가게 소개", { type: "textarea", value: x.description || "" })}
        ${UI.field("category", "음식 종류", { value: x.category || "" })}${UI.field("phone", "가게 연락처", { type: "tel", value: x.phone || "" })}
        ${UI.field("road_address", "도로명 주소", { value: x.road_address || "" })}
        <div class="bm-grid">${UI.selectField("delivery_available", "배달", triOpts, tri(x.delivery_available))}${UI.selectField("takeout_available", "포장", triOpts, tri(x.takeout_available))}
        ${UI.field("min_order_amount", "최소 주문 금액(원)", { type: "number", value: x.min_order_amount ?? "", hint: "비워 두면 '확인 안 됨'(0원이 아니에요)", attrs: 'min="0" step="100"' })}
        ${UI.field("delivery_fee", "배달비(원)", { type: "number", value: x.delivery_fee ?? "", hint: "비워 두면 '확인 안 됨'", attrs: 'min="0" step="100"' })}
        ${UI.field("prep_minutes_default", "기본 조리 시간(분)", { type: "number", value: x.prep_minutes_default ?? "", attrs: 'min="1" max="180"' })}</div>
        <p class="bm-error-text" id="i-err" hidden></p><button type="submit" class="bm-btn bm-btn--primary">저장하기</button></form>
        ${x.status === "demo" || x.is_demo ? `<div class="bm-card bm-stack bm-stack--tight">${UI.switchField("demo_auto", "데모 자동 진행", !!x.demo_auto_progress, "켜짐 — 결제 뒤 정해진 시간마다 주문이 저절로 넘어가요", "꺼짐 — 버튼을 눌러야 넘어가요")}<p class="bm-caption">데모 가게에서만 쓸 수 있어요. 자동으로 넘어간 단계는 기록에 "데모 자동 진행"으로 남아요.</p></div>` : ""}`;
      const f = $("#i-form");
      f.addEventListener("submit", async (ev) => {
        ev.preventDefault(); const err = $("#i-err"); err.hidden = true;
        const t = (v) => (v === "" ? null : v === "1");
        const body = { name: UI.val(f, "name"), description: UI.val(f, "description") || null, category: UI.val(f, "category") || null, phone: UI.val(f, "phone") || null,
          road_address: UI.val(f, "road_address") || null, delivery_available: t(UI.val(f, "delivery_available")), takeout_available: t(UI.val(f, "takeout_available")),
          min_order_amount: UI.numOrNull(UI.val(f, "min_order_amount")), delivery_fee: UI.numOrNull(UI.val(f, "delivery_fee")), prep_minutes_default: UI.numOrNull(UI.val(f, "prep_minutes_default")) };
        try { const res = await UI.act(f.querySelector("button[type=submit]"), () => API("PATCH", R(), body), "가게 정보를 저장했어요"); if (res && res.restaurant) { S.rest = Object.assign(S.rest, res.restaurant); $("#store-name").textContent = S.rest.name; } }
        catch (e) { err.innerHTML = icon("alert") + esc(UI.errorText(e)); err.hidden = false; }
      });
      const da = el.querySelector("[name=demo_auto]");
      if (da) da.addEventListener("change", async () => {
        try { await UI.act(da, () => API("PUT", R() + "/demo-auto-progress", { enabled: da.checked }), da.checked ? "데모 자동 진행을 켰어요" : "데모 자동 진행을 껐어요"); }
        catch (e) { da.checked = !da.checked; da.parentNode.querySelector(".bm-switch__state").textContent = da.checked ? da.dataset.on : da.dataset.off; }
      });
    }, "GET /api/merchant/restaurants/{rid}");
    const ap = $("#i-apps");
    UI.load(ap, () => API("GET", "/api/merchant/applications/mine"), (r) => {
      const list = r.applications || [];
      ap.innerHTML = list.length ? `<ul class="bm-list">${list.map((a) => `<li><div class="bm-list-row"><div class="bm-list-row__main"><p class="bm-list-row__title">${esc(a.business_name)} · ${esc(a.status)}</p><p class="bm-list-row__sub">${esc(UI.kstFull(a.created_at))}${a.review_note ? " · " + esc(a.review_note) : ""}</p></div></div></li>`).join("")}</ul>` : `<p class="bm-sub">신청 기록이 없어요(시드로 만든 데모 가게일 수 있어요).</p>`;
    }, "GET /api/merchant/applications/mine");
  }

  window.addEventListener("hashchange", () => { if (location.hash === "#apply" && !S.me) showApply(); });
  boot();
})();
