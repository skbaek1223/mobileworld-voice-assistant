/* 밥마중 어르신 화면 (S-01~S-10). 계약: docs/03_api_contract.md, 화면: docs/06_screen_specs.md 2절.
 * 판단(한도·승인·알레르기·취소 가능 여부·주문 상태)은 하지 않고 서버 응답을 그대로 보여 준다.
 * 흐름: 추천 3개(GET /api/recommendations) → 한 번 누르기(POST /api/cart/quick) → 확인(Cart) → POST /api/orders → 승인 기다림/상태. */
(function () {
  "use strict";
  const $main = document.getElementById("main");
  const $top = document.getElementById("top-actions");
  const $host = document.getElementById("sheet-host");
  const esc = BM.esc, won = BM.won;
  const ic = (n) => `<svg class="bm-icon" aria-hidden="true"><use href="/shared/icons/sprite.svg#${n}"></use></svg>`;
  const S = { me: null, link: null, route: "", param: "", reco: null, moreAt: 0, pick: null, cart: null,
              orderKey: null, cancelKey: null, order: null, flash: null, opts: null, lastFocus: null, pending: [], later: new Set() };
  const ACTIVE_DONE = ["paid", "accepted", "cooking", "ready", "delivering", "delivered", "picked_up"];
  const ENDED = ["canceled", "store_rejected", "payment_failed", "approval_rejected", "approval_expired"];
  const NOW_TEXT = { paid: "가게에 주문을 보냈어요", accepted: "주문을 받았어요", cooking: "음식을 만들고 있어요", ready: "음식이 다 됐어요",
                     delivering: "음식이 오고 있어요", delivered: "음식이 도착했어요", picked_up: "음식을 찾아가셨어요",
                     canceled: "주문을 취소했어요", store_rejected: "가게에서 주문을 받지 못했어요", payment_failed: "결제가 되지 않았어요" };
  const BLOCK_TEXT = { payment_paused: "지금은 주문을 잠시 멈춰 두었어요.", payment_revoked: "지금은 주문할 수 없게 해 두었어요.",
                       outside_allowed_hours: "지금은 주문할 수 있는 시간이 아니에요.", no_payer: "결제해 줄 가족이 아직 연결되지 않았어요.",
                       limit_per_order_exceeded: "한 번에 주문할 수 있는 금액을 넘었어요.", limit_daily_exceeded: "오늘은 주문할 수 있는 금액을 다 썼어요.",
                       limit_weekly_exceeded: "이번 주에 주문할 수 있는 금액을 다 썼어요.", limit_monthly_exceeded: "이번 달에 주문할 수 있는 금액을 다 썼어요." };

  BM.onAuthRequired = () => { location.href = "/?next=" + encodeURIComponent("/senior/"); };

  /* ── 공통 조각 ── */
  const who = () => (S.link && S.link.guardian_title) || "보호자";
  /* 받침 있으면 "이", 없으면 "가" — "따님가" 같은 틀린 조사를 막는다 */
  const ga = (w) => { const k = String(w).replace(/[^가-힣]+$/, ""); const c = k.charCodeAt(k.length - 1); return w + (c >= 0xac00 && c <= 0xd7a3 && (c - 0xac00) % 28 ? "이" : "가"); };
  const whoName = () => { const g = S.link && S.link.guardians && S.link.guardians[0]; return g ? `${who()}(${g.display_name})` : who(); };
  const notice = (kind, icon, title, body, extra = "") =>
    `<div class="bm-notice${kind ? " bm-notice--" + kind : ""}" role="${kind === "danger" ? "alert" : "status"}">${ic(icon)}<div class="bm-notice__main"><p class="bm-notice__title">${esc(title)}</p>${body ? `<p class="bm-notice__body">${esc(body)}</p>` : ""}${extra}</div></div>`;
  const ICON_OF = { success: "check-circle", warning: "alert", danger: "x-circle", demo: "info", "": "info" };
  const flashHtml = () => (S.flash ? notice(S.flash.kind, ICON_OF[S.flash.kind] || "info", S.flash.title, S.flash.body) : "");
  const setFlash = (kind, title, body) => { S.flash = { kind, title, body, route: S.route }; };
  const photo = (url, isExample, cls = "") => url
    ? `<span class="bm-photo ${cls}"><img src="${esc(url)}" alt="">${isExample ? '<span class="bm-photo__label">예시</span>' : ""}</span>`
    : `<span class="bm-photo bm-photo--placeholder ${cls}">${ic("cat-korean")}</span>`;
  /* 데모 가게 메뉴는 옛 id(code m01~m12)로 예시 사진을 쓴다(디자인 시스템 8절, 계약 2절 Menu.code). 실제 가게에는 쓰지 않는다 */
  const imgOf = (m) => {
    if (!m) return [null, false];
    if (m.image_url) return [m.image_url, !!m.image_is_example];
    const demo = (m.restaurant && m.restaurant.is_demo) || m.restaurant_is_demo;
    return demo && /^m(0[1-9]|1[0-2])$/.test(m.code || "") ? [`/shared/img/sample_menus/${m.code}.jpg`, true] : [null, false];
  };
  const demoBadge = (r) => (r && r.is_demo ? '<span class="bm-badge bm-badge--demo">데모 가게</span>' : "");
  const loadingHtml = () => '<div class="bm-loading" role="status"><span class="bm-spinner" aria-hidden="true"></span>불러오는 중이에요</div>';
  const itemsText = (items) => (items && items.length ? `${items[0].name} ${items[0].quantity || 1}개${items.length > 1 ? ` 외 ${items.length - 1}가지` : ""}` : "");

  function errorHtml(e, missing) {
    let art = "error", title = "잠깐 문제가 생겼어요", desc = e.message || "다시 해 주세요.", btn = '<button type="button" class="bm-btn bm-btn--primary" data-act="retry">다시 해 보기</button>';
    if (e.code === "network") { title = "연결이 끊겼어요"; desc = "인터넷 연결을 확인하고 다시 해 주세요."; }
    else if (e.status === 404 && missing) { art = "empty"; title = missing; desc = "처음 화면으로 돌아가 주세요."; btn = '<button type="button" class="bm-btn bm-btn--primary" data-act="go" data-to="home">처음으로</button>'; }
    else if (e.status === 404 || e.status === 501) { art = "empty"; title = "아직 준비 중인 기능이에요"; desc = "지금 만들고 있어요. 조금 뒤에 다시 해 주세요."; }
    else if (e.status === 403) { title = "이 화면을 볼 수 없어요"; btn = '<a class="bm-btn bm-btn--primary" href="/">처음으로</a>'; }
    return `<div class="bm-state" role="alert"><img class="bm-state__art" src="/shared/illust/${art}.svg" alt="" width="240" height="180"><p class="bm-state__title">${esc(title)}</p><p class="bm-state__desc">${esc(desc)}</p>${btn}</div>`;
  }

  /* ── 화면 설정(D09) ── */
  const near = (v, list) => list.reduce((a, b) => (Math.abs(b[0] - v) < Math.abs(a[0] - v) ? b : a))[1];
  function applyUi(u) {
    if (!u) return;
    document.documentElement.dataset.fontScale = near(u.font_scale || 1, [[1, "md"], [1.25, "lg"], [1.5, "xl"]]);
    document.documentElement.dataset.buttonScale = near(u.button_scale || 1, [[1, "md"], [1.2, "lg"], [1.47, "xl"]]);
  }
  function speak(text) {
    try {
      if (!("speechSynthesis" in window) || !window.SpeechSynthesisUtterance) return false;
      speechSynthesis.cancel();
      const u = new SpeechSynthesisUtterance(text);
      u.lang = "ko-KR"; u.rate = (S.me && S.me.ui_settings && S.me.ui_settings.voice_rate) || 0.8;
      speechSynthesis.speak(u); return true;
    } catch (e) { return false; }
  }
  function readScreen() {
    const u = S.me && S.me.ui_settings;
    if (!u || !u.voice_enabled || !u.voice_autoplay) return;
    const h = $main.querySelector("h1"); const btns = [...$main.querySelectorAll("button:not([disabled])")].map((b) => b.textContent.trim()).slice(0, 6);
    speak([h && h.textContent, ...btns].filter(Boolean).join(". "));
  }

  /* ── 이동 ── */
  function go(route, param) {
    const h = "#" + route + (param ? "/" + param : "");
    if (location.hash === h) render(); else location.hash = h;
  }
  function setTop() {
    $top.innerHTML = S.route === "home"
      ? `<button type="button" class="bm-btn" data-nav="settings" data-act="go" data-to="settings">${ic("settings")}설정</button>`
      : '<button type="button" class="bm-btn" data-nav="home" data-act="go" data-to="home">처음으로</button>';
  }
  async function render(quiet) {
    const [route, param] = (location.hash.slice(1) || "home").split("/");
    const changed = route !== S.route || (param || "") !== S.param;
    S.route = route; S.param = param || "";
    $main.classList.toggle("sr-main--list", route === "home" || route === "more" || !SCREENS[route]);
    if (changed && S.flash && S.flash.route !== route) S.flash = null;
    setTop();
    const fn = SCREENS[route] || SCREENS.home;
    let focusKey = null;
    if (quiet) { const a = document.activeElement; if (a && $main.contains(a) && a.dataset.act) focusKey = a.dataset.act + "|" + (a.dataset.id || a.dataset.idx || a.dataset.v || ""); }
    const y = window.scrollY;
    let t = null;
    if (!quiet) t = setTimeout(() => { $main.innerHTML = loadingHtml(); }, 700);
    try { $main.innerHTML = flashHtml() + (await fn(S.param)); }
    catch (e) { if (e.status === 401) return; $main.innerHTML = flashHtml() + `<h1 class="bm-h1">${esc(TITLES[route] || TITLES.home)}</h1>` + errorHtml(e); }
    finally { clearTimeout(t); }
    if (quiet) {
      window.scrollTo(0, y);
      if (focusKey) { const [act, id] = focusKey.split("|"); const el = [...$main.querySelectorAll(`[data-act="${act}"]`)].find((x) => (x.dataset.id || x.dataset.idx || x.dataset.v || "") === id); if (el) el.focus(); }
    } else {
      window.scrollTo(0, 0);
      const h = $main.querySelector("h1"); if (h) { h.tabIndex = -1; h.focus({ preventScroll: true }); }
      readScreen();
    }
  }

  /* ── S-01 홈 ── */
  /* D36: 줄형(왼쪽 사진 96px · 이름 · 가격 · 가게 · 오른쪽 화살표, 추천 이유는 줄 맨 아래 한 줄). 390×844 에서 3줄이 스크롤 없이 보이게 */
  function menuCard(m, src, idx) {
    const store = (m.restaurant && m.restaurant.name) || m.restaurant_name || "";
    /* 가게 이름에 이미 '데모'가 있으면 [데모 가게] 표를 또 붙이지 않는다(한 줄 절약). 이름에 없으면 붙인다. 확인 화면에는 항상 붙는다 */
    return `<button type="button" class="bm-menu-card sr-row" data-act="pick" data-src="${src}" data-idx="${idx}">
      ${photo(...imgOf(m), "bm-menu-card__photo sr-row__photo")}
      <span class="bm-menu-card__text sr-row__text"><span class="bm-menu-card__name">${esc(m.name)}</span>
        <span class="bm-price">${won(m.price)}</span>
        <span class="sr-row__store"><span class="bm-sub">${esc(store)}</span>${m.restaurant && m.restaurant.is_demo && !/데모/.test(store) ? demoBadge(m.restaurant) : ""}</span></span>
      ${ic("chevron-right").replace('class="bm-icon"', 'class="bm-icon bm-menu-card__chev"')}
      ${m.reason ? `<span class="bm-sub sr-reason sr-row__reason">${ic(/★|별점|좋아했/.test(m.reason) ? "star" : "check")}<span>${esc(m.reason)}</span></span>` : ""}</button>`;
  }
  function activeNotice(o) {
    const waiting = o.status === "awaiting_approval" || o.status === "awaiting_payment";
    const title = waiting ? `${who()}께 허락을 구하고 있어요` : "주문한 음식이 오고 있어요";
    return notice("", waiting ? "hourglass" : "status-delivering", title, `${itemsText(o.items)} · ${o.status_label || ""}`,
      `<button type="button" class="bm-btn bm-btn--block" data-act="open-order" data-id="${esc(o.id)}" data-st="${esc(o.status)}">주문 보기</button>`);
  }
  async function screenHome() {
    const [reco, active, lim] = await Promise.allSettled([
      BM.api("GET", "/api/recommendations?include_more=true"),
      BM.api("GET", "/api/orders/active"),
      BM.api("GET", "/api/limits/me"),
    ]);
    let h = '<h1 class="bm-h1">오늘 뭐 드실래요?</h1>';
    if (active.status === "fulfilled" && active.value && (active.value.orders || []).length) h += activeNotice(active.value.orders[0]);
    if (lim.status === "fulfilled" && lim.value && lim.value.status && lim.value.status.orderable_now === false) {
      const c = lim.value.status.block_code;
      h += notice("warning", "alert", BLOCK_TEXT[c] || lim.value.message || "지금은 주문할 수 없어요.", `${who()}께 물어봐 주세요.`);
    }
    const pr = S.pending.find((x) => !S.later.has(String(x.order_id)));
    if (pr) h += notice("", "star", `방금 드신 ${pr.name || "음식"} 어떠셨어요?`, "", `<button type="button" class="bm-btn bm-btn--block" data-act="go" data-to="rate/${esc(pr.order_id)}">별점 주기</button>`);
    if (reco.status === "rejected") { if (reco.reason.status === 401) throw reco.reason; return h + errorHtml(reco.reason); }
    S.reco = reco.value || {};
    const cards = (S.reco.cards || []).filter((m) => m.price != null).slice(0, 3);
    if (!cards.length) {
      return h + `<div class="bm-state"><img class="bm-state__art" src="/shared/illust/empty.svg" alt="" width="240" height="180">
        <p class="bm-state__title">지금은 주문할 수 있는 음식이 없어요</p><p class="bm-state__desc">${esc(who())}께 도움을 요청해 보세요.</p>
        <button type="button" class="bm-btn bm-btn--primary" data-act="help">도움 요청</button></div>`;
    }
    h += `<div class="sr-section">${cards.map((m, i) => menuCard(m, "cards", i)).join("")}</div>`;
    const more = (S.reco.more || []).filter((m) => m.price != null);
    h += '<div class="sr-section">';
    h += more.length ? '<button type="button" class="bm-btn bm-btn--block" data-act="go" data-to="more">다른 메뉴 보기</button>' : '<p class="bm-sub">더 보여 드릴 메뉴가 없어요.</p>';
    h += '<button type="button" class="bm-btn bm-btn--block" data-act="go" data-to="recent">최근에 먹은 것</button></div>';
    /* D36: 안내(보호자가 볼 수 있음·건강 기준 안내)는 메뉴 3줄 아래로 */
    if (S.reco.health_note) h += `<p class="bm-sub">${esc(S.reco.health_note)}</p>`;
    if (S.link && S.link.monitoring_notice) h += notice("demo", "eye", `${ga(who())} 주문 내역을 볼 수 있어요`, "");
    if (S.reco.disclaimer) h += `<p class="bm-photo-credit">${esc(S.reco.disclaimer)}</p>`;
    h += '<p class="bm-photo-credit">음식 사진은 예시예요. 실제 가게 음식 사진이 아니에요.</p>';
    return h;
  }

  /* ── S-02 다른 메뉴 ── */
  async function screenMore() {
    if (!S.reco) S.reco = await BM.api("GET", "/api/recommendations?include_more=true");
    const more = (S.reco.more || []).filter((m) => m.price != null);
    let h = '<h1 class="bm-h1">다른 메뉴예요</h1>';
    if (!more.length) return h + `<div class="bm-state"><img class="bm-state__art" src="/shared/illust/empty.svg" alt="" width="240" height="180"><p class="bm-state__title">더 보여 드릴 메뉴가 없어요</p><button type="button" class="bm-btn bm-btn--primary" data-act="go" data-to="home">처음으로</button></div>`;
    const at = Math.min(S.moreAt, Math.floor((more.length - 1) / 3) * 3);
    const page = more.slice(at, at + 3);
    /* D36: 3줄을 제목 바로 아래에 두고, 몇 번째인지·마지막 안내는 [앞 메뉴][다음 메뉴] 아래로 */
    h += `<div class="sr-section">${page.map((m, i) => menuCard(m, "more", at + i)).join("")}</div>`;
    h += `<div class="bm-actions bm-actions--row sr-pager">
      <button type="button" class="bm-btn" data-act="more-page" data-v="-3" ${at === 0 ? "disabled" : ""}>${ic("arrow-left")}앞 메뉴</button>
      <button type="button" class="bm-btn" data-act="more-page" data-v="3" ${at + 3 >= more.length ? "disabled" : ""}>다음 메뉴${ic("arrow-right")}</button></div>`;
    h += `<p class="bm-key sr-pos">메뉴 ${more.length}개 중 ${at + 1}~${at + page.length}번째예요</p>`;
    if (at + 3 >= more.length) h += notice("", "info", "이게 마지막 메뉴예요", "");
    return h;
  }

  /* ── S-03 확인 ── */
  async function screenConfirm() {
    if (!S.cart) S.cart = (await BM.api("GET", "/api/cart")).cart;
    const c = S.cart || {}; const it = (c.items || [])[0];
    if (!it) return `<h1 class="bm-h1">이대로 주문할까요?</h1><div class="bm-state"><img class="bm-state__art" src="/shared/illust/empty.svg" alt="" width="240" height="180"><p class="bm-state__title">고른 음식이 없어요</p><button type="button" class="bm-btn bm-btn--primary" data-act="go" data-to="home">처음으로</button></div>`;
    if (!S.orderKey) S.orderKey = BM.newKey();
    const pick = S.pick && S.pick.id === it.menu_id ? S.pick : null;
    const lim = c.limit || null, problems = (c.checks && c.checks.problems) || [];
    const blocked = lim && lim.allowed === false;
    const canOrder = !(c.checks && c.checks.can_order === false) && !blocked;
    const needAp = lim && lim.requires_approval;
    const a = c.amounts || {};
    let h = '<h1 class="bm-h1">이대로 주문할까요?</h1>';
    h += `<div class="sr-item">${photo(...imgOf(pick))}
      <div class="sr-item__text"><span class="bm-h3">${esc(it.name)} ${it.quantity}개</span>
      <span class="sr-card-meta"><span class="bm-sub">${esc((c.restaurant && c.restaurant.name) || "")}</span>${demoBadge(c.restaurant)}</span>
      <span class="bm-price">${won(a.total_amount)}</span></div></div>`;
    h += `<button type="button" class="bm-btn bm-btn--primary bm-btn--lg bm-btn--block" data-act="order" ${canOrder ? "" : "disabled"}>${needAp ? `${esc(who())}께 물어보고 주문하기` : "주문하기"}</button>`;
    if (needAp) {
      const rs = lim.approval_reasons || [];
      const why = rs.includes("over_limit") ? "정해 둔 금액보다 많아요." : rs.includes("threshold") ? "정해 둔 금액 이상이에요." : rs.includes("payment_request") ? `${ga(who())} 직접 결제해요.` : rs.includes("same_item_qty") ? "같은 음식을 여러 개 시키려고 해요." : "";
      h += notice("warning", "alert", `${who()}께 허락을 구할게요`, `${why ? why + " " : ""}${ga(who())} 허락하면 주문이 들어가요.`);
    }
    ((c.checks && c.checks.warnings) || []).forEach((w) => { if (w && w.message) h += notice("", "info", w.message, ""); });
    if (!canOrder) {
      const msg = problems.map((p) => p.message).filter(Boolean).join(" ") || BLOCK_TEXT[lim && lim.block_code] || "지금은 주문할 수 없어요.";
      h += notice("danger", "x-circle", "지금은 주문할 수 없어요", msg + " 아래 [도움 요청]을 눌러 주세요.");
    }
    h += '<button type="button" class="bm-btn bm-btn--block" data-nav="back" data-act="go" data-to="home">뒤로</button>';
    h += `<dl class="bm-summary">
      <div class="bm-summary__row"><dt>음식 값</dt><dd>${won(a.items_amount)}</dd></div>
      <div class="bm-summary__row"><dt>배달비</dt><dd>${a.delivery_fee == null ? "확인된 정보가 없어요" : won(a.delivery_fee)}</dd></div>
      ${a.discount_amount ? `<div class="bm-summary__row"><dt>할인</dt><dd>-${won(a.discount_amount)}</dd></div>` : ""}
      <div class="bm-summary__row"><dt>결제하는 사람</dt><dd>${esc(who())} <span class="bm-badge bm-badge--test">테스트 결제</span></dd></div>
      <div class="bm-summary__row bm-summary__row--total"><dt>모두 합쳐서</dt><dd>${won(a.total_amount)}</dd></div></dl>`;
    const ac = it.allergy_check;
    if (!ac || ac.result === "unknown" || ac.info === "unknown") h += notice("", "info", "알레르기 정보가 확인되지 않았어요", "걱정되면 도움 요청을 눌러 가족에게 물어봐 주세요.");
    h += notice("demo", "info", "테스트 결제예요", "실제 돈은 나가지 않고, 음식도 오지 않아요.");
    if (imgOf(pick)[1]) h += '<p class="bm-photo-credit">음식 사진은 예시예요. 이 가게의 실제 음식이 아니에요.</p><a class="bm-btn bm-btn--block" href="#credits">사진 출처 보기</a>';
    return h;
  }

  /* ── 주문 한 건 그리기 ── */
  const orderLine = (o) => `<div class="sr-item">${photo(null, false)}<div class="sr-item__text"><span class="bm-key">${esc(itemsText(o.items))}</span>
      <span class="sr-card-meta"><span class="bm-sub">${esc((o.restaurant && o.restaurant.name) || "")}</span>${demoBadge(o.restaurant)}</span>
      <span class="bm-price">${won(o.amounts && o.amounts.total_amount)}</span></div></div>`;

  /* ── S-04 승인 기다림 ── */
  async function screenWait(id) {
    const o = (S.order = (await BM.api("GET", "/api/orders/" + encodeURIComponent(id))).order);
    if (ACTIVE_DONE.includes(o.status) || ["canceled", "store_rejected", "payment_failed"].includes(o.status)) { setTimeout(() => go("status", o.id), 0); return loadingHtml(); }
    let h = '<h1 class="bm-h1">주문을 기다리고 있어요</h1>';
    if (o.status === "approval_rejected") {
      h += `<div class="bm-status"><p class="bm-status__now is-cancelled">${esc(ga(who()))} 이번 주문은 하지 않기로 했어요</p><p class="bm-status__desc">다른 메뉴를 골라 보실 수 있어요.</p></div>`;
      h += orderLine(o) + '<button type="button" class="bm-btn bm-btn--primary bm-btn--block" data-act="go" data-to="home">다른 메뉴 보기</button>';
      return h;
    }
    if (o.status === "approval_expired") {
      h += `<div class="bm-status"><p class="bm-status__now is-cancelled">답이 없어서 주문이 끝났어요</p><p class="bm-status__desc">다시 물어볼 수 있어요.</p></div>`;
      const mid = o.items && o.items[0] && o.items[0].menu_id;
      h += orderLine(o) + (mid ? `<button type="button" class="bm-btn bm-btn--primary bm-btn--block" data-act="reask" data-id="${esc(mid)}">다시 물어보기</button>` : "");
      return h;
    }
    const pay = o.status === "awaiting_payment";
    h += `<button type="button" class="bm-btn bm-btn--danger bm-btn--block" data-act="cancel">주문 그만두기</button>`;
    h += `<div class="bm-status"><p class="bm-status__now">${pay ? `${esc(ga(who()))} 결제하면 주문이 들어가요` : `${esc(who())}께 물어보고 있어요`}</p><p class="bm-status__desc">답이 오면 알려 드릴게요.</p></div>`;
    h += notice("success", "check-circle", `${who()}께 알렸어요`, "");
    h += orderLine(o) + notice("demo", "info", "테스트 주문이에요", "실제 돈은 나가지 않고, 음식도 오지 않아요.");
    return h;
  }

  /* ── S-05 주문 상태 ── */
  function steps(o) {
    const pickup = o.fulfillment === "pickup";
    const names = pickup ? ["접수", "조리 중", "준비 끝", "찾아감"] : ["접수", "조리 중", "배달 중", "도착"];
    const icons = ["status-received", "status-cooking", pickup ? "bag" : "status-delivering", "status-arrived"];
    const cur = o.timeline_step;
    return `<ol class="bm-steps" aria-label="주문 진행 상태">${names.map((n, i) => {
      const done = cur != null && i < cur, now = cur === i;
      return `<li class="bm-step${done ? " is-done" : ""}${now ? " is-current" : ""}${now && i === 3 ? " is-final" : ""}"${now ? ' aria-current="step"' : ""}><span class="bm-step__dot">${ic(icons[i])}</span><span>${n}</span><span class="bm-sr-only">${done ? "끝" : now ? "지금" : "아직"}</span></li>`;
    }).join("")}</ol>`;
  }
  async function screenStatus(id) {
    const o = (S.order = (await BM.api("GET", "/api/orders/" + encodeURIComponent(id))).order);
    if (o.status === "awaiting_approval" || o.status === "awaiting_payment" || o.status === "approval_rejected" || o.status === "approval_expired") { setTimeout(() => go("wait", o.id), 0); return loadingHtml(); }
    const arrived = o.status === "delivered" || o.status === "picked_up";
    const ended = ENDED.includes(o.status);
    let h = '<h1 class="bm-h1">주문 상태</h1>';
    if (o.is_active) {
      const cr = o.cancel_request;
      if (cr && cr.status === "pending") h += notice("", "hourglass", "취소를 요청했어요", "가게에서 확인하고 있어요. 허락하면 취소돼요.");
      else if (o.cancel_mode === "direct") h += '<button type="button" class="bm-btn bm-btn--danger bm-btn--block" data-act="cancel">주문 취소</button>';
      else if (o.cancel_mode === "request") h += '<button type="button" class="bm-btn bm-btn--danger bm-btn--block" data-act="cancel">취소 요청하기</button><p class="bm-sub">가게가 주문을 받아서, 가게가 허락하면 취소돼요.</p>';
      else h += `<p class="bm-key">이미 만들기 시작해서 취소할 수 없어요.</p><button type="button" class="bm-btn bm-btn--block" data-act="help">${esc(who())}께 연락 요청</button>`;
      if (cr && cr.status === "rejected") h += notice("warning", "alert", "가게에서 취소 요청을 받지 않았어요", "주문은 계속돼요.");
    }
    const now = NOW_TEXT[o.status] || o.status_label || "";
    h += `<div class="bm-status"><p class="bm-status__now${arrived ? " is-arrived" : ended ? " is-cancelled" : ""}">${esc(now)}</p><p class="bm-status__desc">${esc(o.status_desc || "")}</p></div>`;
    if (!ended) h += steps(o);
    if (o.est_ready_at && !arrived && !ended) h += `<p class="bm-key">${esc(BM.kst(o.est_ready_at))}쯤 준비될 예정이에요</p>`;
    if (ended && (o.refund_pending || (o.payment && /refund/.test(o.payment.status || "")))) h += notice("", "info", "낸 돈은 돌려 드려요", "테스트 결제라서 실제로 나간 돈은 없어요.");
    if (arrived) {
      if (!o.acknowledged_at) h += '<button type="button" class="bm-btn bm-btn--primary bm-btn--lg bm-btn--block" data-act="ack">잘 받았어요</button>';
      else h += notice("success", "check-circle", "잘 받았다고 알렸어요", "");
      if (!o.review_id) h += `<button type="button" class="bm-btn bm-btn--block" data-act="go" data-to="rate/${esc(o.id)}">${ic("star")}별점 주기</button>`;
    }
    h += orderLine(o);
    if ((o.history || []).some((x) => x.demo_auto)) h += '<p class="bm-sub">데모 가게라서 단계가 자동으로 넘어가요.</p>';
    h += notice("demo", "info", "테스트 주문이에요", (o.delivery && o.delivery.is_test) || o.is_test ? "실제로 배달되지 않아요. 실제 돈도 나가지 않아요." : "");
    return h;
  }

  /* ── S-11 별점(D32): 큰 별 0~5개. 0개도 고를 수 있다. 글은 받지 않는다(어르신은 누르기만) ── */
  const RATE_WORD = ["별로였어요", "조금 아쉬웠어요", "그저 그랬어요", "괜찮았어요", "맛있었어요", "아주 좋았어요"];
  const starRow = (n) => `<span class="sr-stars" aria-hidden="true">${[1, 2, 3, 4, 5].map((i) => `<span class="${i <= n ? "is-on" : ""}">${ic("star")}</span>`).join("")}</span>`;
  async function screenRate(id) {
    const o = (S.order = (await BM.api("GET", "/api/orders/" + encodeURIComponent(id))).order);
    const nm = itemsText(o.items).replace(/ 1개$/, "");
    if (o.review_id) return `<h1 class="bm-h1">별점을 주셨어요</h1>${notice("success", "check-circle", "고맙습니다", "주신 별점은 다른 분들 추천에 쓰여요.")}<button type="button" class="bm-btn bm-btn--primary bm-btn--block" data-act="go" data-to="home">처음으로</button>`;
    let h = `<h1 class="bm-h1">방금 드신 ${esc(nm)} 어떠셨어요?</h1><p class="bm-body">별을 골라 눌러 주세요. 0개부터 5개까지예요.</p>`;
    h += '<div class="sr-section" role="group" aria-label="별점 고르기">' + [5, 4, 3, 2, 1, 0].map((n) =>
      `<button type="button" class="bm-btn bm-btn--block sr-rate-btn" data-act="rate-do" data-v="${n}">${starRow(n)}<span>별 ${n}개 · ${RATE_WORD[n]}</span></button>`).join("") + "</div>";
    h += `<button type="button" class="bm-btn bm-btn--block" data-act="rate-later" data-id="${esc(o.id)}">나중에 하기</button>`;
    if (o.restaurant && o.restaurant.is_demo) h += '<p class="bm-sub">데모 가게 주문이에요. 별점은 데모 별점으로 표시돼요.</p>';
    return h;
  }

  /* ── S-09 설정 ── */
  const segBtn = (k, cur, o) => `<button type="button" data-act="set" data-k="${k}" data-v="${o.value}" aria-pressed="${Math.abs(o.value - cur) < 0.01}">${esc(o.label)}</button>`;
  async function screenSettings() {
    if (!S.opts) S.opts = (await BM.api("GET", "/api/ui-settings/options")).options;
    const u = (await BM.api("GET", "/api/ui-settings")).ui_settings; S.me.ui_settings = u; applyUi(u);
    const o = S.opts;
    let h = '<h1 class="bm-h1">설정</h1><p class="bm-sub">누르면 바로 바뀌어요.</p>';
    h += `<div class="sr-settings-group"><span class="bm-h2" id="l-fs">글자 크기</span><div class="bm-segment" role="group" aria-labelledby="l-fs">${o.font_scale.map((x) => segBtn("font_scale", u.font_scale, x)).join("")}</div></div>`;
    h += `<div class="sr-settings-group"><span class="bm-h2" id="l-bs">버튼 크기</span><div class="bm-segment" role="group" aria-labelledby="l-bs">${o.button_scale.map((x) => segBtn("button_scale", u.button_scale, x)).join("")}</div></div>`;
    h += `<div class="sr-settings-group"><label class="bm-switch"><span class="bm-switch__text"><span>음성 안내</span><span class="bm-switch__state">${u.voice_enabled ? "켜져 있어요" : "꺼져 있어요"}</span></span><input type="checkbox" role="switch" data-act="set-voice" ${u.voice_enabled ? "checked" : ""}><span class="bm-switch__track"></span></label></div>`;
    h += `<div class="sr-settings-group"><span class="bm-h2" id="l-vr">음성 안내 속도</span><div class="bm-segment" role="group" aria-labelledby="l-vr">${o.voice_rate.map((x) => segBtn("voice_rate", u.voice_rate, x)).join("")}</div>
      <button type="button" class="bm-btn bm-btn--block" data-act="listen-test">${ic("speaker")}들어 보기</button></div>`;
    if (S.link && S.link.status === "active") {
      h += `<div class="sr-settings-group"><span class="bm-h2">가족 연결</span><p class="bm-body">${esc(ga(whoName()))} 주문 내역을 볼 수 있어요.</p>
        ${S.link.can_unlink ? '<button type="button" class="bm-btn bm-btn--danger bm-btn--block" data-act="unlink">연결 끊기</button>' : ""}</div>`;
    }
    return h;
  }

  /* ── S-10 최근에 먹은 것 ── */
  async function screenRecent() {
    const r = await BM.api("GET", "/api/orders?limit=20");
    const list = (r.orders || []).filter((o) => !o.is_active && (o.status === "delivered" || o.status === "picked_up")).slice(0, 3);
    let h = '<h1 class="bm-h1">최근에 먹은 것</h1>';
    if (!list.length) return h + `<div class="bm-state"><img class="bm-state__art" src="/shared/illust/empty.svg" alt="" width="240" height="180"><p class="bm-state__title">아직 주문한 적이 없어요</p><button type="button" class="bm-btn bm-btn--primary" data-act="go" data-to="home">처음으로</button></div>`;
    h += '<div class="sr-section">' + list.map((o) => `<button type="button" class="bm-menu-card" data-act="reorder" data-id="${esc(o.id)}">
      <span class="bm-menu-card__text"><span class="bm-menu-card__name">${esc(itemsText(o.items))}</span>
      <span class="sr-card-meta"><span class="bm-sub">${esc((o.restaurant && o.restaurant.name) || "")} · ${esc(BM.kst(o.created_at))}</span>${demoBadge(o.restaurant)}</span>
      <span class="bm-price">${won(o.amounts && o.amounts.total_amount)}</span></span>${photo(null, false, "bm-menu-card__photo")}</button>`).join("") + "</div>";
    h += '<p class="bm-sub">누르면 같은 음식으로 확인 화면을 보여 드려요. 가격이 바뀌었을 수 있어요.</p>';
    return h;
  }

  /* ── 가족 연결 동의(계약 6절) ── */
  async function screenConsent() {
    const l = S.link;
    if (!l || !l.needs_consent) { setTimeout(() => go("home"), 0); return loadingHtml(); }
    return `<h1 class="bm-h1">가족 연결 요청이 왔어요</h1>
      <p class="bm-body">${esc(ga(whoName()))} 가족으로 연결하려고 해요. 연결하면 ${esc(ga(who()))} 주문 내역을 볼 수 있어요.</p>
      <p class="bm-sub">연결한 뒤에도 설정에서 언제든 끊을 수 있어요.</p>
      <button type="button" class="bm-btn bm-btn--primary bm-btn--lg bm-btn--block" data-act="link-accept">연결하기</button>
      <button type="button" class="bm-btn bm-btn--block" data-act="link-decline">연결하지 않기</button>`;
  }

  /* ── 사진 출처(X-04) ── */
  async function screenCredits() {
    const res = await fetch("/shared/img/sample_menus/credits.json");
    if (!res.ok) throw Object.assign(new Error("사진 출처를 불러오지 못했어요"), { status: res.status });
    const list = await res.json();
    return '<h1 class="bm-h1">사진 출처</h1><button type="button" class="bm-btn bm-btn--block" data-nav="back" data-act="hist-back">뒤로</button><p class="bm-sub">메뉴 사진은 위키미디어 공용의 예시 사진이에요. 실제 가게 음식이 아니에요.</p>' +
      list.map((c) => `<div class="sr-credit"><span class="bm-key">${esc(c.id)}</span><span class="bm-sub">작가: ${esc(c.author)}</span><span class="bm-sub">사용 조건: ${esc(c.license)}</span><span class="bm-sub">원본: ${esc(c.page)}</span></div>`).join("");
  }

  const TITLES = { home: "오늘 뭐 드실래요?", more: "다른 메뉴예요", confirm: "이대로 주문할까요?", wait: "주문을 기다리고 있어요", status: "주문 상태",
                   settings: "설정", recent: "최근에 먹은 것", consent: "가족 연결 요청이 왔어요", credits: "사진 출처", rate: "어떠셨어요?" };
  const SCREENS = { home: screenHome, more: screenMore, confirm: screenConfirm, wait: screenWait, status: screenStatus,
                    settings: screenSettings, recent: screenRecent, consent: screenConsent, credits: screenCredits, rate: screenRate };

  /* ── 확인 시트 ── */
  function openSheet(html) {
    S.lastFocus = document.activeElement;
    $host.innerHTML = html; $host.hidden = false;
    const f = $host.querySelector("button"); if (f) f.focus();
  }
  function closeSheet() {
    $host.hidden = true; $host.innerHTML = "";
    if (S.lastFocus && document.contains(S.lastFocus)) S.lastFocus.focus();
  }
  const sheet = (title, desc, buttons, role = "dialog") =>
    `<div class="bm-sheet bm-sheet--dialog" role="${role}" aria-modal="true" aria-labelledby="sh-t"><h2 class="bm-sheet__title" id="sh-t">${esc(title)}</h2>${desc}<div class="bm-actions">${buttons}</div></div>`;

  /* ── 음성(18절). voice-lead 의 /shared/voice/voice.js(BMVoice.mount)를 시트 안에 붙인다.
       위젯이 보내는 window 이벤트 bm:changed → 지금 화면 다시 읽기, bm:ui → 화면 이동 ── */
  const loadVoiceModule = () => new Promise((ok) => {
    if (window.BMVoice && window.BMVoice.mount) return ok(true);
    const s = document.createElement("script"); s.src = "/shared/voice/voice.js";
    s.onload = () => ok(!!(window.BMVoice && window.BMVoice.mount)); s.onerror = () => ok(false);
    document.head.appendChild(s);
  });
  const voiceNotReady = (why) => openSheet(sheet("음성 비서 준비 중이에요", `<p class="bm-sheet__desc">${esc(why || "지금은 말로 하기가 어려워요. 화면을 눌러 주세요.")}</p>`,
    '<button type="button" class="bm-btn bm-btn--primary bm-btn--block" data-act="sheet-close">알겠어요</button>'));
  async function openVoice() {
    let cfg;
    try { cfg = await BM.api("GET", "/api/voice/config"); } catch (e) { return voiceNotReady(); }
    if (!cfg.available) return voiceNotReady();
    if (cfg.needs_consent) {
      return openSheet(sheet("말로 주문하려면 동의가 필요해요", '<p class="bm-sheet__desc">말한 내용이 음성 비서(외부 인공지능)로 보내져요. 동의하지 않아도 화면으로 주문할 수 있어요.</p>',
        '<button type="button" class="bm-btn bm-btn--primary bm-btn--block" data-act="voice-consent">동의하기</button><button type="button" class="bm-btn bm-btn--block" data-act="sheet-close">그만두기</button>'));
    }
    if (!(await loadVoiceModule())) return voiceNotReady();
    openSheet(sheet("말로 하기", '<p class="bm-sheet__desc">들은 말은 확인한 뒤에만 주문으로 넘어가요.</p><div id="voice-host"></div>',
      '<button type="button" class="bm-btn bm-btn--block" data-act="sheet-close">닫기</button>'));
    try { window.BMVoice.mount(document.getElementById("voice-host"), { slot: "senior", senior: true }); }
    catch (e) { closeSheet(); voiceNotReady(); }
  }
  window.addEventListener("bm:changed", () => { if ($host.hidden) render(true); });
  window.addEventListener("bm:ui", (e) => {
    const m = e.detail || {};
    if (m.screen && SCREENS[m.screen]) { closeSheet(); go(m.screen, m.order_id); }
  });

  /* ── 동작 ── */
  async function busy(btn, fn) {
    if (btn.classList.contains("is-loading")) return;
    btn.classList.add("is-loading"); btn.disabled = true; btn.setAttribute("aria-busy", "true");
    try { await fn(); } finally { if (document.contains(btn)) { btn.classList.remove("is-loading"); btn.disabled = false; btn.removeAttribute("aria-busy"); } }
  }
  const fail = (e, title) => { if (e.status === 401) return; setFlash("danger", title, e.code === "network" ? "인터넷 연결을 확인하고 다시 해 주세요." : (e.status === 404 && e.code === "not_found" ? "이 기능은 아직 준비 중이에요." : e.message)); render(true); };

  const ACTS = {
    go: (b) => { const [r, id] = b.dataset.to.split("/"); go(r, id); },
    retry: () => render(),
    "hist-back": () => (history.length > 1 ? history.back() : go("home")),
    "sheet-close": () => closeSheet(),
    "rate-later": (b) => { S.later.add(String(b.dataset.id)); go("home"); },
    "rate-do": (b) => busy(b, async () => {
      const id = S.order.id, v = Number(b.dataset.v);
      try {
        await BM.api("POST", "/api/orders/" + encodeURIComponent(id) + "/review", { rating: v });
        dropPending(id); S.route = "home"; setFlash("success", `별 ${v}개를 주셨어요. 고맙습니다`, "주신 별점은 다른 분들 추천에 쓰여요."); go("home");
      } catch (e) {
        if (e.code === "review_exists") { dropPending(id); S.route = "home"; setFlash("success", "이미 별점을 주셨어요", ""); return go("home"); }
        fail(e, "별점을 저장하지 못했어요");
      }
    }),
    "open-order": (b) => go(b.dataset.st === "awaiting_approval" || b.dataset.st === "awaiting_payment" ? "wait" : "status", b.dataset.id),
    "more-page": (b) => { S.moreAt = Math.max(0, S.moreAt + Number(b.dataset.v)); render(); },
    pick: (b) => busy(b, async () => {
      const list = b.dataset.src === "more" ? S.reco.more : S.reco.cards;
      const m = list[Number(b.dataset.idx)]; if (!m) return;
      S.pick = m;
      BM.api("POST", "/api/recommendations/feedback", { log_id: S.reco.log_id, menu_id: m.id, action: "selected" }).catch(() => {});
      try { S.cart = (await BM.api("POST", "/api/cart/quick", { menu_id: m.id, quantity: 1 })).cart; S.orderKey = null; go("confirm"); }
      catch (e) { fail(e, "이 음식은 지금 주문할 수 없어요"); }
    }),
    reask: (b) => busy(b, async () => {
      try { S.cart = (await BM.api("POST", "/api/cart/quick", { menu_id: Number(b.dataset.id) || b.dataset.id, quantity: 1 })).cart; S.orderKey = null; S.pick = null; go("confirm"); }
      catch (e) { fail(e, "다시 물어보지 못했어요"); }
    }),
    reorder: (b) => busy(b, async () => {
      try {
        const r = await BM.api("POST", "/api/orders/" + encodeURIComponent(b.dataset.id) + "/reorder", { replace: true });
        S.cart = r.cart; S.pick = null; S.orderKey = null;
        if ((r.skipped || []).length) { S.route = "confirm"; setFlash("warning", "지금 주문할 수 없는 음식은 뺐어요", r.skipped.map((x) => x.name).join(", ")); }
        go("confirm");
      } catch (e) { fail(e, "다시 주문하지 못했어요"); }
    }),
    order: (b) => busy(b, async () => {
      if (!S.orderKey) S.orderKey = BM.newKey();
      try {
        const r = await BM.api("POST", "/api/orders", { confirm: true }, { idempotent: true, idempotencyKey: S.orderKey });
        S.orderKey = null; S.cart = null;
        const o = r.order, act = r.next && r.next.action;
        go(act === "wait_approval" || act === "wait_guardian_payment" || /^awaiting/.test(o.status) ? "wait" : "status", o.id);
      } catch (e) {
        if (e.code !== "network" && e.code !== "idempotency_in_progress") S.orderKey = null;
        fail(e, "주문하지 못했어요");
      }
    }),
    cancel: () => {
      const o = S.order; if (!o) return;
      S.cancelKey = BM.newKey();
      const req = o.cancel_mode === "request";
      openSheet(sheet(req ? "취소를 요청할까요?" : "이 주문을 취소할까요?",
        `<p class="bm-sheet__desc">${esc(itemsText(o.items))} · ${won(o.amounts && o.amounts.total_amount)}</p>${req ? '<p class="bm-sub">가게에서 허락하면 취소돼요.</p>' : ""}`,
        `<button type="button" class="bm-btn bm-btn--danger-fill bm-btn--block" data-act="cancel-do">${req ? "취소 요청하기" : "취소하기"}</button><button type="button" class="bm-btn bm-btn--block" data-act="sheet-close">그대로 두기</button>`, "alertdialog"));
    },
    "cancel-do": (b) => busy(b, async () => {
      const o = S.order;
      try {
        const r = await BM.api("POST", "/api/orders/" + encodeURIComponent(o.id) + "/cancel", { reason_code: "changed_mind" }, { idempotent: true, idempotencyKey: S.cancelKey });
        closeSheet();
        if (r.result === "cancel_requested") setFlash("success", "취소를 요청했어요", "가게에서 확인하면 알려 드릴게요.");
        else setFlash("success", "주문을 취소했어요", "");
        render(true);
      } catch (e) { closeSheet(); fail(e, "취소하지 못했어요"); }
    }),
    ack: (b) => busy(b, async () => {
      try { await BM.api("POST", "/api/orders/" + encodeURIComponent(S.order.id) + "/ack"); setFlash("success", "잘 받았다고 알렸어요", ""); render(true); }
      catch (e) { fail(e, "알리지 못했어요"); }
    }),
    help: () => openSheet(sheet(`${who()}께 알림을 보낼까요?`, '<p class="bm-sheet__desc">도움이 필요하다고 알려 드려요.</p>',
      '<button type="button" class="bm-btn bm-btn--primary bm-btn--block" data-act="help-do">보내기</button><button type="button" class="bm-btn bm-btn--block" data-act="sheet-close">그만두기</button>')),
    "help-do": (b) => busy(b, async () => {
      const body = { screen: S.route };
      if ((S.route === "status" || S.route === "wait") && S.order) body.order_id = S.order.id;
      try { await BM.api("POST", "/api/help-requests", body); closeSheet(); setFlash("success", `${who()}께 알렸어요`, "답이 오면 여기에서 알려 드릴게요. 다시 보내도 돼요."); render(true); }
      catch (e) {
        closeSheet();
        if (e.code === "no_guardian") { setFlash("danger", "연결된 보호자가 없어요", "가족에게 가족 번호를 받아 연결해 주세요."); render(true); }
        else fail(e, "알리지 못했어요. 다시 해 주세요.");
      }
    }),
    voice: (b) => busy(b, openVoice),
    "voice-consent": (b) => busy(b, async () => {
      try { await BM.api("POST", "/api/consents", { kind: "voice_llm", granted: true }); closeSheet(); openVoice(); }
      catch (e) { closeSheet(); fail(e, "동의를 저장하지 못했어요"); }
    }),
    set: (b) => busy(b, async () => {
      const k = b.dataset.k, v = Number(b.dataset.v), before = { ...S.me.ui_settings };
      S.me.ui_settings[k] = v; applyUi(S.me.ui_settings);
      try { S.me.ui_settings = (await BM.api("PUT", "/api/ui-settings", { [k]: v })).ui_settings; applyUi(S.me.ui_settings); S.flash = null; }
      catch (e) { S.me.ui_settings = before; applyUi(before); setFlash("danger", "저장하지 못했어요. 다시 눌러 주세요.", ""); }
      render(true);
    }),
    "listen-test": () => { if (!speak("이 빠르기로 읽어 드려요. 오늘 뭐 드실래요?")) { setFlash("", "이 기기에서는 소리를 들어 볼 수 없어요", ""); render(true); } },
    unlink: () => openSheet(sheet("가족 연결을 끊을까요?", `<p class="bm-sheet__desc">끊으면 ${esc(ga(who()))} 주문 내역을 볼 수 없고, ${esc(who())}의 결제로 주문할 수 없어요.</p>`,
      '<button type="button" class="bm-btn bm-btn--danger-fill bm-btn--block" data-act="unlink-do">연결 끊기</button><button type="button" class="bm-btn bm-btn--block" data-act="sheet-close">그대로 두기</button>', "alertdialog")),
    "unlink-do": (b) => busy(b, async () => {
      try { await BM.api("POST", `/api/me/family-links/${S.link.id}/unlink`); closeSheet(); await loadLink(); setFlash("success", "가족 연결을 끊었어요", ""); render(true); }
      catch (e) { closeSheet(); fail(e, "연결을 끊지 못했어요"); }
    }),
    "link-accept": (b) => busy(b, async () => {
      try { await BM.api("POST", `/api/me/family-links/${S.link.id}/accept`); await loadLink(); setFlash("success", "가족과 연결했어요", ""); go("home"); }
      catch (e) { fail(e, "연결하지 못했어요"); }
    }),
    "link-decline": (b) => busy(b, async () => {
      try { await BM.api("POST", `/api/me/family-links/${S.link.id}/decline`); await loadLink(); go("home"); }
      catch (e) { fail(e, "처리하지 못했어요"); }
    }),
  };
  document.addEventListener("click", (e) => {
    const b = e.target.closest("[data-act]");
    if (!b || b.tagName === "INPUT" || b.disabled || b.getAttribute("aria-disabled") === "true") return;
    const fn = ACTS[b.dataset.act]; if (fn) { e.preventDefault(); fn(b); }
  });
  document.addEventListener("change", (e) => {
    const t = e.target; if (t.dataset.act !== "set-voice") return;
    const before = { ...S.me.ui_settings }, v = t.checked;
    S.me.ui_settings.voice_enabled = v;
    BM.api("PUT", "/api/ui-settings", { voice_enabled: v })
      .then((r) => { S.me.ui_settings = r.ui_settings; S.flash = null; })
      .catch(() => { S.me.ui_settings = before; setFlash("danger", "저장하지 못했어요. 다시 눌러 주세요.", ""); })
      .finally(() => render(true));
  });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !$host.hidden) closeSheet(); });
  $host.addEventListener("click", (e) => { if (e.target === $host) closeSheet(); });

  /* ── 실시간(이벤트 폴링, D05) ── */
  let refreshT = null;
  function onEvents(all) {
    /* BM.poll 은 이제 처음에 last_id 만 받는다(skipBacklog, T034). 아래 거르기는 이중 안전장치로 남겨 둔다 */
    const evs = all.filter((ev) => !S.since || (ev.created_at || "") > S.since);
    if (!evs.length) return;
    let flashed = false;
    for (const ev of evs) {
      if (ev.type === "help.seen") flashed = true;
      if (ev.type === "help.seen") setFlash("success", `${ga(who())} 도움 요청을 봤어요`, "");
      if (ev.type === "ui_settings.changed") BM.api("GET", "/api/ui-settings").then((r) => { S.me.ui_settings = r.ui_settings; applyUi(r.ui_settings); }).catch(() => {});
      if (/^family\./.test(ev.type)) loadLink().catch(() => {});
      if (ev.type === "review.prompt") reviewPrompt(normPending(ev.payload || {}));
    }
    clearTimeout(refreshT);
    refreshT = setTimeout(() => { if ($host.hidden && (flashed || ["home", "wait", "status", "recent"].includes(S.route))) render(true); }, 300);
  }
  /* ── 별점 요청(D32): review.prompt 이벤트·GET /api/reviews/pending. 음성이 켜져 있으면 소리로도 묻고,
       음성 위젯에는 bm:review-prompt 이벤트로 알린다(위젯이 rate_order 로 대화를 이어 간다) ── */
  const normPending = (x) => ({ order_id: x.order_id || x.id, name: (x.menu_names && x.menu_names[0]) || (x.items && x.items[0] && x.items[0].name) || x.menu_name || "" });
  const dropPending = (id) => { S.pending = S.pending.filter((x) => String(x.order_id) !== String(id)); };
  async function loadPending() {
    try { const r = await BM.api("GET", "/api/reviews/pending", undefined, { noRedirect: true }); S.pending = (r.orders || r.pending || r.items || []).map(normPending).filter((x) => x.order_id); }
    catch (e) { S.pending = []; }
  }
  function reviewPrompt(p) {
    if (!p.order_id || S.later.has(String(p.order_id))) return;
    if (!S.pending.some((x) => String(x.order_id) === String(p.order_id))) S.pending.unshift(p);
    const q = `방금 드신 ${p.name || "음식"} 어떠셨어요? 별 0개에서 5개 중에 몇 개 주실래요?`;
    try { window.dispatchEvent(new CustomEvent("bm:review-prompt", { detail: { order_id: p.order_id, menu_name: p.name, question: q } })); } catch (e) { /* 위젯 없음 */ }
    const u = S.me && S.me.ui_settings;
    if (u && u.voice_enabled) speak(q);
    if ($host.hidden && ["home", "status", "recent"].includes(S.route)) go("rate", p.order_id);
  }
  async function loadLink() {
    try { const r = await BM.api("GET", "/api/me/family-links"); S.link = (r.links || []).find((l) => l.status !== "ended") || null; }
    catch (e) { if (e.status === 401) throw e; S.link = null; }
  }

  async function boot() {
    try { S.me = await BM.api("GET", "/api/me"); }
    catch (e) { if (e.status !== 401) $main.innerHTML = errorHtml(e); return; }
    if (S.me.user.role !== "senior") {
      $top.innerHTML = ""; document.querySelector(".sr-dock").hidden = true;
      $main.innerHTML = `<h1 class="bm-h1">이 화면을 볼 수 없어요</h1><div class="bm-state"><img class="bm-state__art" src="/shared/illust/error.svg" alt="" width="240" height="180"><p class="bm-state__title">어르신 계정으로 들어와야 볼 수 있어요</p><a class="bm-btn bm-btn--primary" href="${esc(S.me.user.home_path || "/")}">처음으로</a></div>`;
      return;
    }
    applyUi(S.me.ui_settings);
    try { S.since = (await BM.api("GET", "/api/events?limit=1")).server_time || null; } catch (e) { S.since = new Date().toISOString(); }
    BM.poll(onEvents);
    await loadLink();
    await loadPending();
    window.addEventListener("hashchange", () => render());
    if (S.link && S.link.needs_consent && location.hash !== "#consent") { location.hash = "#consent"; return; }
    if ((!location.hash || location.hash === "#home") && S.pending.length) { location.hash = "#rate/" + S.pending[0].order_id; return; }
    render();
  }
  boot();
})();
