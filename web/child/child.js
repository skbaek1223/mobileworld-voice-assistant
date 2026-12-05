/* 밥마중 어린이 화면 (C-01~C-06). 계약: docs/03_api_contract.md 11·16·10절, 결정 D30(아동 간편 주문)·D32(별점).
 * 흐름(D30): 그림 카드(GET /api/recommendations, 서버가 허용 메뉴만 준다) → 누르면 POST /api/cart/quick → 확인 →
 *   POST /api/orders(멱등키) → 주문 상태(그림 단계). 응답이 awaiting_approval 이면 "엄마 아빠에게 물어보고 있어요".
 * 주문·결제·한도·알레르기·승인 판단은 서버와 보호자가 한다. 이 화면에는 금액·결제수단·주소·외부 링크·타이머·재촉 문구가 없다.
 * 별점(D32): review.prompt 이벤트나 GET /api/reviews/pending → 얼굴 그림 0~5 → POST /api/orders/{id}/review {rating}(글 없음).
 * 예전 "먹고 싶어요 요청"(#req/…)은 이미 보낸 요청을 볼 수 있게 화면만 남겨 둔다. */
(function () {
  "use strict";
  const $main = document.getElementById("main");
  const $host = document.getElementById("sheet-host");
  const esc = BM.esc;
  const ic = (n) => `<svg class="bm-icon" aria-hidden="true"><use href="/shared/icons/sprite.svg#${n}"></use></svg>`;
  const S = { me: null, link: null, pre: true, cards: null, info: null, zero: null, page: 0, route: "", param: "", cart: null, pick: null,
              orderKey: null, cancelKey: null, order: null, req: null, lastFocus: null, later: new Set(), pending: [] };

  BM.onAuthRequired = () => { location.href = "/?next=" + encodeURIComponent("/child/"); };

  /* 받침 있으면 "이", 없으면 "가" */
  const ga = (w) => { const c = (w || "").charCodeAt(w.length - 1); return c >= 0xac00 && c <= 0xd7a3 && (c - 0xac00) % 28 ? w + "이" : w + "가"; };
  const parent = () => (S.link && S.link.guardian_title) || "엄마 아빠";
  /* 아동 문구표(아동 UX 5절) — [미취학, 저학년] */
  const T = {
    asking: () => [`${parent()}한테 물어보고 있어요. 기다려요.`, `${parent()}에게 물어보고 있어요. 대답을 기다려요.`],
    sent: () => [`${parent()}한테 물어봤어요. 기다려요.`, "보호자님께 물어봤어요. 대답을 기다려요."],
    approved: () => ["좋대요!", "보호자님이 좋다고 했어요."],
    ordered: () => ["좋아요! 음식을 준비해요.", "음식을 준비하고 있어요."],
    rejected: () => ["오늘은 안 먹기로 했어요. 다른 걸 골라 볼까요?", "이번에는 먹지 않기로 했어요. 다른 음식을 골라 볼 수 있어요."],
    limit: () => ["오늘은 여기까지예요.", "오늘 고를 수 있는 만큼 다 골랐어요. 내일 다시 볼 수 있어요(보호자님이 정한 날에 따라 달라요)."],
    closed_time: () => ["지금은 쉬는 시간이에요.", "지금은 음식을 고를 수 없는 시간이에요."],
    sold_out: () => ["이 음식은 지금 없어요. 다른 걸 골라요.", "지금은 이 음식을 고를 수 없어요. 다른 음식을 골라 볼까요?"],
    expired: () => ["대답이 없었어요. 나중에 다시 해요.", "시간이 지나서 끝났어요. 나중에 다시 골라 볼 수 있어요."],
    canceled: () => ["그만했어요.", "그만했어요. 다른 걸 골라 볼 수 있어요."],
    failed: () => ["이번에는 못 먹게 됐어요. 다른 걸 골라요.", "이번에는 음식이 오지 못해요. 다른 음식을 골라 볼 수 있어요."],
    test: () => ["이건 연습이에요. 진짜 음식은 안 와요.", "테스트 주문이에요. 실제 음식은 배달되지 않아요."],
    trouble: () => ["잠깐 문제가 생겼어요. 보호자님께 알려 주세요.", "잠깐 문제가 생겼어요. 보호자님께 알려 주세요."],
    /* D35: 보호자가 고른 메뉴가 없으면 주문할 수 없다 */
    no_menu: () => [`${ga(parent())} 먹을 음식을 골라 주면 고를 수 있어요.`, `${ga(parent())} 먹을 수 있는 메뉴를 골라 주면 주문할 수 있어요.`],
  };
  const H1 = { sent: "보냈어요", asking: "물어보고 있어요", approved: "좋대요!", ordered: "좋아요!", rejected: "다음에 먹어요", expired: "다음에 해요",
               limit: "오늘은 여기까지", no_menu: "아직 고를 음식이 없어요", closed_time: "쉬는 시간", sold_out: "다른 걸 골라요", canceled: "그만했어요", failed: "다음에 먹어요", trouble: "잠깐만요" };
  const t = (k) => (T[k] || T.trouble)()[S.pre ? 0 : 1];
  /* 서버 오류 코드 → 아동 문구 열쇠. 알레르기·건강·가격 문제는 아이에게 "다른 걸 골라요"로만 보인다(계약 11절 끝) */
  const CODE_KEY = { menu_not_allowed: "sold_out", outside_allowed_hours: "closed_time", closed_time: "closed_time", payment_paused: "closed_time", payment_revoked: "closed_time",
                     no_payer: "closed_time", restaurant_closed: "closed_time", restaurant_not_orderable: "sold_out", restaurant_not_allowed: "sold_out",
                     limit_per_order_exceeded: "limit", limit_daily_exceeded: "limit", limit_weekly_exceeded: "limit", limit_monthly_exceeded: "limit", limit: "limit",
                     sold_out: "sold_out", menu_unavailable: "sold_out", price_unknown: "sold_out", allergy_blocked: "sold_out", allergy_unknown: "sold_out",
                     health_blocked: "sold_out", re_request_too_soon: "sent", child_menu_not_set: "no_menu" };
  const keyOf = (code) => (code ? CODE_KEY[code] || (T[code] && code !== "test" ? code : null) : null);
  const ART = { sent: "sent", asking: "sent", approved: "approved", ordered: "approved", rejected: "choose", expired: "choose", sold_out: "choose", canceled: "choose",
                failed: "choose", no_menu: "empty", limit: "rest", closed_time: "rest", trouble: "error" };
  const DONE = ["delivered", "picked_up"];

  const listenBtn = '<button type="button" class="bm-listen" data-act="listen">' + ic("speaker") + "다시 듣기</button>";
  const head = (title) => `<div class="ch-head"><h1 class="bm-h1">${esc(title)}</h1>${listenBtn}</div>`;
  const watchNotice = () => (S.link && S.link.monitoring_notice
    ? `<p class="bm-notice bm-notice--demo">${ic("eye")}<span class="bm-notice__main"><span class="bm-notice__title">${esc(ga(parent()))} 볼 수 있어요</span></span></p>` : "");
  const withWatch = (h) => { const w = watchNotice(); if (!w) return h; const i = h.lastIndexOf('<button type="button" class="bm-btn bm-btn--block ch-stop"'); return i >= 0 ? h.slice(0, i) + w + h.slice(i) : h + w; };
  const testNotice = () => `<p class="bm-notice bm-notice--demo">${ic("info")}<span class="bm-notice__main"><span class="bm-notice__title">${esc(t("test"))}</span></span></p>`;
  const stopBtn = (act = "stop") => `<button type="button" class="bm-btn bm-btn--block ch-stop" data-act="${act}">그만할래요</button>`;
  const againBtn = '<button type="button" class="bm-btn bm-btn--primary bm-btn--lg bm-btn--block" data-act="go-pick">다른 거 고를래요</button>';
  const state = (art, title, desc, btn = "") =>
    `<div class="bm-state"><img class="bm-state__art" src="/shared/illust/${art}.svg" alt="" width="240" height="180"><p class="bm-state__title">${esc(title)}</p>${desc ? `<p class="bm-state__desc">${esc(desc)}</p>` : ""}${btn}</div>`;
  /* 데모 가게 메뉴는 옛 code(m01~m12)로 예시 사진을 쓴다(어르신 화면과 같은 규칙). 실제 가게에는 쓰지 않는다 */
  const imgOf = (m) => {
    if (!m) return [null, false];
    if (m.image_url) return [m.image_url, !!m.image_is_example];
    const demo = (m.restaurant && m.restaurant.is_demo) || m.restaurant_is_demo;
    return demo && /^m(0[1-9]|1[0-2])$/.test(m.code || "") ? [`/shared/img/sample_menus/${m.code}.jpg`, true] : [null, false];
  };
  const photo = (m, cls) => { const [src, ex] = imgOf(m); return src
    ? `<span class="bm-photo ${cls}"><img src="${esc(src)}" alt="">${ex ? '<span class="bm-photo__label">예시</span>' : ""}</span>`
    : `<span class="bm-photo bm-photo--placeholder ${cls}">${ic("cat-lunchbox")}</span>`; };
  const restName = (m) => (m && ((m.restaurant && m.restaurant.name) || m.restaurant_name)) || "";
  const loadingHtml = () => '<div class="bm-loading" role="status"><span class="bm-spinner" aria-hidden="true"></span>불러오는 중이에요</div>';
  /* 서버가 아직 아이 역할에 열지 않은 API(404·501·역할 403)는 "준비 중"으로 보인다 */
  const preparing = (e) => e && (e.status === 404 || e.status === 501 || (e.status === 403 && e.code !== "link_not_active" && !keyOf(e.code)));
  function errorHtml(e) {
    if (preparing(e)) return head("아직 준비 중이에요") + state("empty", "아직 준비 중이에요", "조금 뒤에 다시 해요.", '<button type="button" class="bm-btn bm-btn--primary" data-act="retry">다시 해 보기</button>');
    return head(H1.trouble) + state("error", t("trouble"), "", '<button type="button" class="bm-btn bm-btn--primary" data-act="retry">다시 해 보기</button>');
  }

  function speak(text) {
    try {
      if (!("speechSynthesis" in window) || !window.SpeechSynthesisUtterance) return false;
      speechSynthesis.cancel();
      const u = new SpeechSynthesisUtterance(text); u.lang = "ko-KR"; u.rate = (S.me && S.me.ui_settings && S.me.ui_settings.voice_rate) || 1;
      speechSynthesis.speak(u); return true;
    } catch (e) { return false; }
  }
  const screenText = () => [$main.querySelector("h1"), $main.querySelector(".ch-say"), $main.querySelector(".bm-state__title"), $main.querySelector(".bm-state__desc")]
    .filter(Boolean).map((x) => x.textContent.trim()).filter((x, i, a) => x && a.indexOf(x) === i).join(". ");
  /* 미취학은 글보다 그림·소리: 음성이 꺼져 있지 않으면 확인·상태·별점 화면을 읽어 준다 */
  const SAY_ROUTES = ["confirm", "order", "rate", "thanks"];

  /* ── 이동 ── */
  function go(route, param) { const h = "#" + route + (param ? "/" + param : ""); if (location.hash === h) render(); else location.hash = h; }
  async function render(quiet) {
    const [route, param] = (location.hash.slice(1) || "pick").split("/");
    S.route = route; S.param = param || "";
    const fn = SCREENS[route] || SCREENS.pick;
    let tm = quiet ? null : setTimeout(() => { $main.innerHTML = loadingHtml(); }, 700);
    /* 보호자가 볼 수 있다는 표시(T-14)는 모든 화면 같은 자리(맨 아래 그만할래요 위)에 둔다 */
    try { $main.innerHTML = withWatch(await fn(S.param)); }
    catch (e) { if (e.status === 401) return; $main.innerHTML = withWatch(errorHtml(e)); }
    finally { clearTimeout(tm); }
    if (!quiet) {
      window.scrollTo(0, 0);
      const h = $main.querySelector("h1"); if (h) { h.tabIndex = -1; h.focus({ preventScroll: true }); }
      const u = S.me.ui_settings || {};
      if (u.voice_enabled !== false && (u.voice_autoplay || (S.pre && SAY_ROUTES.includes(S.route)))) speak(screenText());
    }
  }

  /* ── C-01 고르기: 추천(허용 메뉴 안) 카드. 추천 API 가 아직 아이에게 열리지 않았으면 허용 음식 목록(11.3)을 그대로 쓴다 ── */
  async function loadCards() {
    const [reco, menus] = await Promise.allSettled([BM.api("GET", "/api/recommendations?include_more=true"), BM.api("GET", "/api/child/menus")]);
    for (const r of [reco, menus]) if (r.status === "rejected" && r.reason.status === 401) throw r.reason;
    S.info = menus.status === "fulfilled" ? menus.value : null;
    if (reco.status === "fulfilled") {
      const v = reco.value || {};
      S.cards = [...(v.cards || []), ...(v.more || [])].filter((m, i, a) => a.findIndex((x) => x.id === m.id) === i);
      S.zero = v.zero_result_reason || null;
    } else if (S.info) { S.cards = S.info.menus || []; S.zero = null; }
    else throw reco.reason;
  }
  function pendingBtn() {
    const p = S.pending.find((x) => !S.later.has(String(x.order_id)));
    if (!p) return "";
    return `<button type="button" class="bm-btn bm-btn--block" data-act="rate" data-id="${esc(p.order_id)}">${ic("smile")}${esc(p.name ? `${p.name} 맛이 어땠어요?` : "맛이 어땠어요?")}</button>`;
  }
  async function screenPick() {
    await loadCards();
    const r = S.info || {};
    /* 고를 음식이 없거나 지금 주문할 수 없을 때. 서버가 이유(message_key·zero_result_reason)를 주면 그 문구,
       이유 없이 비어 있으면 D35: 보호자가 아직 메뉴를 고르지 않은 것(child_menu_not_set 와 같은 안내) */
    if (r.orderable_now === false || !S.cards.length) {
      const k = keyOf(r.message_key) || keyOf(S.zero) || (!S.cards.length ? "no_menu" : "closed_time");
      if (k === "no_menu") return head(H1.no_menu) + pendingBtn() + state("empty", t("no_menu"), S.pre ? "" : `${parent()}에게 먹을 음식을 골라 달라고 말해 봐요.`) + stopBtn();
      return head(H1[k] || t(k)) + pendingBtn() + state(ART[k] || "rest", t(k), "") + stopBtn();
    }
    const per = S.pre ? 4 : 6, pages = Math.ceil(S.cards.length / per);
    S.page = Math.min(S.page, pages - 1);
    const list = S.cards.slice(S.page * per, S.page * per + per);
    let h = head("뭐 먹고 싶어요?") + pendingBtn();
    /* 아이 카드에는 그림·이름(+저학년은 서버가 준 아이 말투 이유). 가격·인기·별점 숫자는 보이지 않는다(아동 UX: 금액 수치·인기 문구 금지) */
    const why = (m) => (!S.pre && m.reason && !/[0-9★]|인기|좋아했/.test(m.reason) ? `<span class="bm-sub ch-why">${esc(m.reason)}</span>` : "");
    h += '<div class="bm-pick-grid">' + list.map((m) => `<button type="button" class="bm-pick-card bm-pick-card--noband" data-act="pick" data-id="${esc(m.id)}">${photo(m, "bm-pick-card__photo")}<span class="bm-pick-card__name">${esc(m.name)}</span>${why(m)}</button>`).join("") + "</div>";
    if (pages > 1) {
      h += `<div class="bm-actions bm-actions--row">
        <button type="button" class="bm-btn" data-act="page" data-v="-1" ${S.page === 0 ? "disabled" : ""}>${ic("arrow-left")}이전</button>
        <button type="button" class="bm-btn" data-act="page" data-v="1" ${S.page >= pages - 1 ? "disabled" : ""}>다음${ic("arrow-right")}</button></div>`;
    }
    if (list.some((m) => imgOf(m)[1])) h += '<p class="bm-photo-credit ch-center">음식 사진은 예시예요.</p>';
    return h + stopBtn();
  }

  /* ── C-02 확인(POST /api/cart/quick 이 돌려준 Cart). 금액은 보이지 않는다 ── */
  async function screenConfirm() {
    if (!S.cart) S.cart = (await BM.api("GET", "/api/cart")).cart;
    const c = S.cart || {}, it = (c.items || [])[0];
    if (!it) return head(H1.sold_out) + state("choose", t("sold_out"), "", againBtn) + stopBtn();
    const m = S.pick && String(S.pick.id) === String(it.menu_id) ? S.pick : { ...it, restaurant: c.restaurant };
    const lim = c.limit || {}, probs = (c.checks && c.checks.problems) || [];
    if ((c.checks && c.checks.can_order === false) || lim.allowed === false) {
      const k = keyOf(lim.block_code) || keyOf(probs[0] && probs[0].code) || "sold_out";
      return head(H1[k] || t(k)) + state(ART[k] || "choose", t(k), "", againBtn) + stopBtn();
    }
    if (!S.orderKey) S.orderKey = BM.newKey();
    const ask = !!lim.requires_approval;
    const say = ask ? (S.pre ? `${parent()}한테 물어보고 먹을 수 있어요.` : `${parent()}에게 물어본 다음에 먹을 수 있어요.`)
                    : (S.pre ? `${ga(parent())} 내 줘요.` : `${ga(parent())} 미리 정해 둔 대로 내 줘요.`);
    return head(it.name) + photo(m, "ch-big-photo") +
      `<p class="bm-key ch-center ch-say">${esc(say)}</p>` +
      (restName(m) ? `<p class="bm-sub ch-center">${esc(restName(m))}${c.restaurant && c.restaurant.is_demo ? " · 연습 가게" : ""}</p>` : "") +
      `<button type="button" class="bm-btn bm-btn--primary bm-btn--lg bm-btn--block" data-act="order">${ic("smile")}${ask ? "물어볼래요" : "이거 먹을래요"}</button>
       <button type="button" class="bm-btn bm-btn--block" data-act="go-pick">다른 거 고를래요</button>` +
      (imgOf(m)[1] ? '<p class="bm-photo-credit ch-center">음식 사진은 예시예요.</p>' : "") + testNotice() + stopBtn();
  }

  /* ── C-03~C-05 주문 상태(그림 단계) ── */
  function steps(o) {
    const cur = o.timeline_step;
    if (cur == null) return "";
    const pickup = o.fulfillment === "pickup";
    const names = ["받았어요", "만드는 중", pickup ? "다 됐어요" : "오는 중", "도착"], icons = ["status-received", "status-cooking", pickup ? "bag" : "status-delivering", "status-arrived"];
    return `<ol class="bm-steps" aria-label="음식이 오는 단계">${names.map((n, i) => {
      const done = i < cur, now = i === cur;
      return `<li class="bm-step${done ? " is-done" : ""}${now ? " is-current" : ""}${now && i === 3 ? " is-final" : ""}"${now ? ' aria-current="step"' : ""}><span class="bm-step__dot">${ic(icons[i])}</span><span>${n}</span><span class="bm-sr-only">${done ? "끝" : now ? "지금" : "아직"}</span></li>`;
    }).join("")}</ol>`;
  }
  const itemName = (o) => (o.items && o.items[0] && o.items[0].name) || "";
  async function screenOrder(id) {
    const o = (S.order = (await BM.api("GET", "/api/orders/" + encodeURIComponent(id))).order);
    const name = `<p class="bm-key ch-center">${esc(itemName(o))}</p>`;
    if (o.status === "awaiting_approval" || o.status === "awaiting_payment") {
      return head(H1.asking) + state("sent", t("asking"), S.pre ? "" : "대답이 오면 여기에서 알려 줘요.") + name + testNotice() + stopBtn("cancel");
    }
    if (o.status === "approval_rejected") return head(H1.rejected) + state("choose", t("rejected"), "") + name + againBtn + stopBtn();
    if (o.status === "approval_expired") return head(H1.expired) + state("choose", t("expired"), "") + name + againBtn + stopBtn();
    if (o.status === "canceled") return head(H1.canceled) + state("choose", t("canceled"), "") + name + againBtn + stopBtn();
    if (o.status === "store_rejected" || o.status === "payment_failed") return head(H1.failed) + state("choose", t("failed"), "") + name + againBtn + stopBtn();
    if (DONE.includes(o.status)) {
      const rate = o.review_id ? "" : `<button type="button" class="bm-btn bm-btn--primary bm-btn--lg bm-btn--block" data-act="rate" data-id="${esc(o.id)}">${ic("smile")}맛이 어땠어요?</button>`;
      return head("도착했어요") + state("approved", S.pre ? "음식이 왔어요!" : (o.status_label || "음식이 도착했어요."), "") + name + steps(o) + rate + testNotice() + stopBtn();
    }
    const k = (o.history || []).some((x) => x.status === "awaiting_approval") ? "approved" : "ordered";
    const cancelBtn = o.cancel_mode === "direct" ? '<button type="button" class="bm-btn bm-btn--block" data-act="cancel">안 먹을래요</button>' : "";
    return head(H1[k]) + state("approved", t(k), S.pre ? "" : (o.status_label || "")) + name + steps(o) + cancelBtn + testNotice() + stopBtn();
  }

  /* 예전 '먹고 싶어요' 요청 보기(D30 이전에 보낸 것) */
  async function screenReq(id) {
    const r = (S.req = (await BM.api("GET", "/api/child/requests/" + encodeURIComponent(id))).request);
    const name = `<p class="bm-key ch-center">${esc((r.items && r.items[0] && r.items[0].name) || "")}</p>`;
    if (r.status === "requested") return head(H1.sent) + state("sent", t("sent"), "아직 기다리고 있어요.") + name + stopBtn("req-cancel");
    if (r.status === "approved" || r.status === "ordered") return head(H1.approved) + state("approved", t("approved"), S.pre ? "" : (r.order_status_label || "")) + name + steps(r) + testNotice() + stopBtn();
    if (r.status === "expired") return head(H1.expired) + state("choose", t("expired"), "") + againBtn + stopBtn();
    if (r.status === "canceled") return head("그만했어요") + state("choose", "그만했어요", "다른 걸 골라 볼 수 있어요.") + againBtn + stopBtn();
    return head(H1.rejected) + state("choose", t("rejected"), "") + againBtn + stopBtn();
  }

  /* ── C-06 별점: 얼굴 그림 0~5(D32). 글은 받지 않는다 ── */
  const FACE_WORD = ["별로였어요", "조금 별로였어요", "그저 그랬어요", "괜찮았어요", "맛있었어요", "아주 좋았어요"];
  function face(n) {
    /* 입꼬리: 0=많이 처짐 … 5=크게 웃음. 색이 아니라 모양과 글로 구분한다 */
    const curve = [-9, -6, -2, 3, 7, 11][n];
    const y = 33 - curve / 2;
    return `<svg class="ch-face${n >= 4 ? " is-happy" : ""}" viewBox="0 0 48 48" aria-hidden="true" focusable="false"><circle cx="24" cy="24" r="21" fill="none" stroke="currentColor" stroke-width="2.5"/>
      <circle cx="17" cy="19" r="2.6" fill="currentColor"/><circle cx="31" cy="19" r="2.6" fill="currentColor"/>
      <path d="M14 ${y} Q24 ${y + curve} 34 ${y}" fill="none" stroke="currentColor" stroke-width="2.8" stroke-linecap="round"/></svg>`;
  }
  async function screenRate(id) {
    const o = (S.order = (await BM.api("GET", "/api/orders/" + encodeURIComponent(id))).order);
    if (o.review_id) return head("고마워요") + state("approved", "벌써 알려 줬어요. 고마워요!", "") + againBtn + stopBtn();
    const nm = itemName(o);
    let h = head(nm ? `${nm} 맛이 어땠어요?` : "맛이 어땠어요?") + '<p class="bm-sub ch-center ch-say">얼굴 하나를 눌러요.</p>';
    h += '<div class="ch-faces" role="group" aria-label="맛 고르기">' + [5, 4, 3, 2, 1, 0].map((n) =>
      `<button type="button" class="bm-btn ch-face-btn" data-act="rate-do" data-v="${n}">${face(n)}<span>${FACE_WORD[n]}</span></button>`).join("") + "</div>";
    h += `<button type="button" class="bm-btn bm-btn--block" data-act="rate-later" data-id="${esc(o.id)}">나중에 할래요</button>`;
    return h + stopBtn();
  }
  function screenThanks() {
    return head("고마워요") + state("approved", "알려 줘서 고마워요!", S.pre ? "" : `${ga(parent())} 볼 수 있어요.`) + againBtn + stopBtn();
  }

  function screenBye() {
    return head("다음에 또 봐요") + state("empty", "다음에 또 봐요", "") + '<button type="button" class="bm-btn bm-btn--primary bm-btn--lg bm-btn--block" data-act="go-pick">다시 볼래요</button>';
  }
  function screenEnd(key) {
    const k = T[key] ? key : "trouble";
    return head(H1[k] || t(k)) + state(ART[k] || "choose", t(k), "") + againBtn + stopBtn();
  }
  const SCREENS = { pick: screenPick, confirm: screenConfirm, order: screenOrder, req: screenReq, rate: screenRate, thanks: screenThanks, bye: screenBye, end: screenEnd };

  /* ── 시트 ── */
  function openSheet(html) { S.lastFocus = document.activeElement; $host.innerHTML = html; $host.hidden = false; const f = $host.querySelector("button"); if (f) f.focus(); }
  function closeSheet() { $host.hidden = true; $host.innerHTML = ""; if (S.lastFocus && document.contains(S.lastFocus)) S.lastFocus.focus(); }
  const askSheet = (desc, act) => openSheet(`<div class="bm-sheet bm-sheet--dialog" role="alertdialog" aria-modal="true" aria-labelledby="sh-t"><h2 class="bm-sheet__title" id="sh-t">그만할까요?</h2>
      <p class="bm-sheet__desc">${esc(desc)}</p><div class="bm-actions">
      <button type="button" class="bm-btn bm-btn--danger-fill bm-btn--block" data-act="${act}">네, 그만할래요</button>
      <button type="button" class="bm-btn bm-btn--block" data-act="sheet-close">아니요, 기다릴래요</button></div></div>`);

  /* ── 동작 ── */
  async function busy(btn, fn) {
    if (btn.classList.contains("is-loading")) return;
    btn.classList.add("is-loading"); btn.disabled = true;
    try { await fn(); } finally { if (document.contains(btn)) { btn.classList.remove("is-loading"); btn.disabled = false; } }
  }
  const failTo = (e) => {
    if (e.status === 401) return;
    if (preparing(e)) { $main.innerHTML = withWatch(errorHtml(e)); return; }
    if (e.code === "child_menu_not_set") return go("end", "no_menu");
    go("end", (e.status === 409 && (keyOf(e.message_key) || keyOf(e.code))) || (e.status === 409 ? "sold_out" : "trouble"));
  };
  const dropPending = (id) => { S.pending = S.pending.filter((x) => String(x.order_id) !== String(id)); };
  const ACTS = {
    retry: () => render(),
    listen: () => speak(screenText()),
    page: (b) => { S.page = Math.max(0, S.page + Number(b.dataset.v)); render(); },
    pick: (b) => busy(b, async () => {
      S.pick = (S.cards || []).find((x) => String(x.id) === b.dataset.id) || null;
      try { S.cart = (await BM.api("POST", "/api/cart/quick", { menu_id: Number(b.dataset.id) || b.dataset.id, quantity: 1 })).cart; S.orderKey = null; go("confirm"); }
      catch (e) { failTo(e); }
    }),
    "go-pick": () => go("pick"),
    stop: () => go("bye"),
    order: (b) => busy(b, async () => {
      if (!S.orderKey) S.orderKey = BM.newKey();
      try {
        const r = await BM.api("POST", "/api/orders", { confirm: true }, { idempotent: true, idempotencyKey: S.orderKey });
        S.orderKey = null; S.cart = null; go("order", r.order.id);
      } catch (e) {
        if (e.code === "order_in_progress") { const cur = await findActive(); if (cur) return go(cur.route, cur.id); }
        if (e.code !== "network" && e.code !== "idempotency_in_progress") S.orderKey = null;
        failTo(e);
      }
    }),
    cancel: () => { S.cancelKey = BM.newKey(); askSheet(S.order && /^awaiting/.test(S.order.status) ? `${parent()}한테 물어본 것을 거둬요.` : "이 음식은 안 먹을래요.", "cancel-do"); },
    "cancel-do": (b) => busy(b, async () => {
      try { await BM.api("POST", "/api/orders/" + encodeURIComponent(S.order.id) + "/cancel", { reason_code: "changed_mind" }, { idempotent: true, idempotencyKey: S.cancelKey }); closeSheet(); render(true); }
      catch (e) { closeSheet(); if (e.status !== 401) render(true); }
    }),
    "req-cancel": () => askSheet(`${parent()}한테 보낸 것을 거둬요.`, "req-cancel-do"),
    "req-cancel-do": (b) => busy(b, async () => {
      try { await BM.api("POST", "/api/child/requests/" + encodeURIComponent(S.req.id) + "/cancel"); closeSheet(); go("req", S.req.id); }
      catch (e) { closeSheet(); if (e.status !== 401) render(true); }
    }),
    rate: (b) => go("rate", b.dataset.id),
    "rate-later": (b) => { S.later.add(String(b.dataset.id)); go("pick"); },
    "rate-do": (b) => busy(b, async () => {
      const id = S.order.id;
      try { await BM.api("POST", "/api/orders/" + encodeURIComponent(id) + "/review", { rating: Number(b.dataset.v) }); dropPending(id); go("thanks"); }
      catch (e) {
        if (e.status === 401) return;
        if (e.code === "review_exists") { dropPending(id); return go("thanks"); }
        if (preparing(e)) { $main.innerHTML = withWatch(errorHtml(e)); return; }
        go("end", "trouble");
      }
    }),
    "sheet-close": () => closeSheet(),
  };
  document.addEventListener("click", (e) => {
    const b = e.target.closest("[data-act]");
    if (!b || b.disabled) return;
    const fn = ACTS[b.dataset.act]; if (fn) { e.preventDefault(); fn(b); }
  });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !$host.hidden) closeSheet(); });

  /* 진행 중인 주문(새 흐름) → 없으면 예전 요청 */
  async function findActive() {
    try { const r = await BM.api("GET", "/api/orders/active"); const o = (r.orders || [])[0]; if (o) return { route: "order", id: o.id }; }
    catch (e) { if (e.status === 401) throw e; }
    try {
      const r = await BM.api("GET", "/api/child/requests?limit=5");
      const q = (r.requests || []).find((x) => x.status === "requested" || ((x.status === "approved" || x.status === "ordered") && x.timeline_step != null && x.timeline_step < 3));
      if (q) return { route: "req", id: q.id };
    } catch (e) { if (e.status === 401) throw e; }
    return null;
  }
  /* 별점 기다리는 주문(D32) */
  const normPending = (x) => ({ order_id: x.order_id || x.id, name: (x.menu_names && x.menu_names[0]) || (x.items && x.items[0] && x.items[0].name) || x.menu_name || "" });
  async function loadPending() {
    try { const r = await BM.api("GET", "/api/reviews/pending", undefined, { noRedirect: true }); S.pending = (r.orders || r.pending || r.items || []).map(normPending).filter((x) => x.order_id); }
    catch (e) { S.pending = []; }
  }
  const idle = () => $host.hidden && (["pick", "bye", "thanks", "end"].includes(S.route) || (S.route === "order" && S.order && DONE.includes(S.order.status)));
  function applyUi() {
    const u = S.me.ui_settings || {};
    document.documentElement.dataset.fontScale = u.font_scale >= 1.4 ? "xl" : u.font_scale >= 1.2 ? "lg" : "md";
    document.documentElement.dataset.buttonScale = u.button_scale >= 1.4 ? "xl" : u.button_scale >= 1.15 ? "lg" : "md";
  }
  function onEvents(evs) {
    if (evs.some((ev) => ev.type === "ui_settings.changed")) BM.api("GET", "/api/ui-settings").then((r) => { S.me.ui_settings = r.ui_settings; applyUi(); }).catch(() => {});
    const rp = evs.filter((ev) => ev.type === "review.prompt");
    if (rp.length) {
      rp.forEach((ev) => { const p = normPending(ev.payload || {}); if (p.order_id && !S.pending.some((x) => String(x.order_id) === String(p.order_id))) S.pending.unshift(p); });
      const p = S.pending.find((x) => !S.later.has(String(x.order_id)));
      if (p && idle()) return go("rate", p.order_id);
    }
    if (["order", "req", "pick"].includes(S.route) && $host.hidden) render(true);
  }

  async function boot() {
    try { S.me = await BM.api("GET", "/api/me"); }
    catch (e) { if (e.status !== 401) $main.innerHTML = errorHtml(e); return; }
    if (S.me.user.role !== "child") {
      $main.innerHTML = '<h1 class="bm-h1">이 화면을 볼 수 없어요</h1>' + state("error", "어린이 계정으로 들어와야 볼 수 있어요", "", `<a class="bm-btn bm-btn--primary" href="${esc(S.me.user.home_path || "/")}">처음으로</a>`);
      return;
    }
    S.pre = S.me.user.child_age_band !== "lower_elementary";
    document.getElementById("teststrip").textContent = t("test");
    applyUi();
    BM.poll(onEvents);
    try { const r = await BM.api("GET", "/api/me/family-links"); S.link = (r.links || [])[0] || null; } catch (e) { if (e.status === 401) return; }
    await loadPending();
    window.addEventListener("hashchange", () => render());
    if (!location.hash || location.hash === "#pick") {
      const cur = await findActive().catch(() => null);
      if (cur) { location.hash = "#" + cur.route + "/" + cur.id; return; }
      const p = S.pending[0];
      if (p) { location.hash = "#rate/" + p.order_id; return; }
    }
    render();
  }
  boot();
})();
