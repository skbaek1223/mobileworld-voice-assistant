/* 밥마중 v6 — 일반 탐색·주문 화면 (G-01~G-14) — 일반 사용자(/app/)와 보호자(/guardian/, D28)가 같이 쓴다. (T030)
 * 모든 버튼은 계약(docs/03_api_contract.md) 9·10·11·13·14·15·17절 API 를 부른다. 판단은 서버가 한다. */
import {
  BM, html, raw, icon, won, wonOr, kst, kstTime, kstDay, minutesLeft, WEEKDAYS, isPreparing, errMsg,
  loading, skeleton, empty, errorState, inlineError, notice, badge, testPayBadge, restaurantBadges, REST_REASON, MENU_REASON,
  photo, photoCredit, statusBadge, isEndedBad, steps, itemsText, amountsSummary, sheet, showFieldErrors, clearFieldErrors,
  setBusy, toast, applyUi, idemKey, idemDone, go, download, catIcon, $, $$,
} from "./bm-ui.js";
import { settle } from "./router.js";

const api = (m, p, b, o) => BM.api(m, p, b, o);
const PREP = ["candidate", "contacted", "onboarding"];
const isPrep = (r) => r && PREP.includes(r.status);

export function shopRoutes(S) {
  /* S: { role, homeHash, shopHash, proxy(), me(), setProxy(u|null), chrome() } */
  const fu = () => (S.proxy() ? S.proxy().user_id : null);
  const q = (params = {}) => {
    const u = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => { if (v !== undefined && v !== null && v !== "" && v !== false) u.set(k, v); });
    if (fu() && params.for_user_id !== false) u.set("for_user_id", fu());
    const s = u.toString();
    return s ? "?" + s : "";
  };
  const withFor = (body = {}) => (fu() ? { for_user_id: fu(), ...body } : body);
  const myId = () => (S.me() ? S.me().user.id : null);

  /* ───── 공통 조각 ───── */
  function storeCard(r) {
    const prep = isPrep(r);
    const closed = !prep && !r.orderable;
    const meta = [];
    if (!prep) {
      if (r.prep_minutes_default) meta.push(html`<li>${icon("clock")}조리 약 ${r.prep_minutes_default}분</li>`);
      meta.push(html`<li>${icon("status-delivering")}${r.delivery_fee == null ? "배달비 확인 안 됨" : "배달비 " + won(r.delivery_fee)}</li>`);
      meta.push(html`<li>${r.min_order_amount == null ? "최소 주문 확인 안 됨" : "최소 주문 " + won(r.min_order_amount)}</li>`);
    }
    if (r.rating) meta.push(html`<li>${icon("star")}${r.rating.average}점 (리뷰 ${r.rating.count}개${r.rating.is_demo ? ", 데모 리뷰" : ""})</li>`);
    return html`<a class="bm-store-card ${closed ? "is-closed" : ""}" href="#/store/${r.id}" data-store="${r.id}">
      ${photo(r, { cls: "bm-store-card__photo" })}
      <div class="bm-store-card__body">
        <div class="bm-store-card__head"><h3 class="bm-store-card__name">${r.name}</h3>${restaurantBadges(r)}${r.is_favorite ? badge("", "찜", "heart") : ""}</div>
        <p class="bm-store-card__meta">${[r.service_category || r.category, r.road_address && prep ? r.road_address : ""].filter(Boolean).join(" · ")}</p>
        ${meta.length ? html`<ul class="bm-meta-list">${meta}</ul>` : ""}
        ${prep ? html`<p class="bm-caption">아직 주문할 수 없어요. 메뉴와 가격은 확인하고 있어요.</p>` : ""}
        ${closed ? html`<p class="bm-caption">${REST_REASON[r.not_orderable_reason] || "지금은 주문할 수 없어요."}${r.hours_text ? " " + r.hours_text : ""}</p>` : ""}
      </div></a>`;
  }
  const menuPhoto = (m, rest, small = true) => {
    const demo = rest ? (rest.status === "demo" || rest.is_demo) : !m.source;
    return photo({ ...m, is_demo: demo }, { small, cls: small ? "bm-menu-card__photo" : "bm-hero", cat: rest && rest.service_category });
  };
  function sourceLine(src) {
    if (!src) return "";
    const date = src.verified_date ? `${src.verified_date} 확인` : "확인 날짜 미확인";
    return html`<span class="bm-menu-card__desc">조사 출처 · ${date}${src.price_note ? " · " + src.price_note : ""}</span>`;
  }
  function allergyMark(m) {
    const a = m.allergy_check;
    if (a && a.result === "blocked") return badge("danger", "알레르기 재료 있음", "alert");
    if ((a && a.result === "unknown") || m.allergen_status === "unknown") return badge("warning", "알레르기 정보 없음", "info");
    return "";
  }
  /* 메뉴 평점(D32): 서버의 rating 칸 {average, count, is_demo} 또는 숫자. 없으면 아무것도 보이지 않는다 */
  function ratingLine(rt) {
    if (rt == null) return "";
    const r = typeof rt === "number" ? { average: rt } : rt;
    if (r.average == null || r.count === 0) return "";
    return html`<span class="bm-menu-card__desc">${icon("star", "bm-icon--sm")} ${Number(r.average).toFixed(1)}점${r.count != null ? ` (${r.count}명)` : ""}${r.is_demo ? " · 데모 리뷰 포함" : ""}</span>`;
  }
  function menuCard(m, rest) {
    const prep = rest ? isPrep(rest) : !!m.source;
    const soldout = m.sold_out;
    return html`<a class="bm-menu-card ${soldout ? "is-soldout" : ""}" href="#/menu/${m.id}" ${soldout ? raw('aria-disabled="true"') : ""}>
      <span class="bm-menu-card__text">
        <span class="bm-menu-card__name">${m.name}</span>
        ${!rest && m.restaurant_name ? html`<span class="bm-menu-card__desc">${m.restaurant_name}</span>` : ""}
        ${m.description ? html`<span class="bm-menu-card__desc">${m.description}</span>` : ""}
        <span class="bm-row bm-row--tight"><span class="bm-price">${m.price == null ? "가격 미확인" : won(m.price)}</span>${soldout ? badge("soldout", "품절") : ""}${allergyMark(m)}${!prep && !soldout && m.orderable === false && m.not_orderable_reason && m.not_orderable_reason !== "restaurant_not_orderable" ? badge("", MENU_REASON[m.not_orderable_reason] ? "주문 불가" : m.not_orderable_reason) : ""}</span>
        ${prep ? sourceLine(m.source) : ""}
        ${!prep ? ratingLine(m.rating) : ""}
      </span>
      ${menuPhoto(m, rest)}
      ${icon("chevron-right", "bm-menu-card__chev")}
    </a>`;
  }
  function proxyNote() {
    const p = S.proxy();
    return p ? notice("", `${p.display_name}님 대신 주문하고 있어요`, "알레르기·한도·승인은 이 가족 기준으로 서버가 확인해요.", "family") : "";
  }
  const sec = (title, body, more) => html`<section class="bm-stack" aria-label="${title}"><div class="bm-section-head"><h2 class="bm-h2">${title}</h2>${more || ""}</div>${body}</section>`;
  const back = (href, label = "뒤로") => html`<a class="bm-btn bm-btn--ghost bm-btn--sm bm-back" href="${href}">${icon("chevron-left")}${label}</a>`;
  function cartbar(cart) {
    if (!cart || !cart.items || !cart.items.length) return "";
    const n = cart.items.reduce((s, i) => s + i.quantity, 0);
    return html`<div class="bm-dock bm-dock--cart"><div class="bm-cartbar"><div class="bm-cartbar__info"><span class="bm-cartbar__count">${cart.restaurant ? cart.restaurant.name + " · " : ""}메뉴 ${n}개</span><span class="bm-cartbar__total">${won(cart.amounts && cart.amounts.total_amount)}</span></div>
      <a class="bm-btn bm-btn--primary" href="#/cart">장바구니 보기</a></div></div>`;
  }
  function problemsBox(problems) {
    if (!problems || !problems.length) return "";
    return html`<div class="bm-stack bm-stack--tight">${problems.map((p) => notice(p.code === "below_minimum" || p.code === "address_required" ? "warning" : "danger",
      p.code === "below_minimum" && p.shortfall ? `${won(p.shortfall)} 더 담으면 주문할 수 있어요` : p.message || p.code))}</div>`;
  }
  async function handleCartMismatch(fn) {
    try { return await fn(false); }
    catch (err) {
      if (err.code === "cart_restaurant_mismatch") {
        const ok = await sheet({ title: "장바구니를 비우고 새로 담을까요?", desc: "장바구니에는 한 가게의 메뉴만 담을 수 있어요. 지금 담긴 다른 가게 메뉴는 빠져요.", confirm: "비우고 담기", cancel: "그대로 두기" });
        if (ok) return await fn(true);
        return null;
      }
      throw err;
    }
  }

  /* ───── G-01 홈 ───── */
  const home = () => ({
    title: S.role === "guardian" ? "가게 둘러보기" : "홈",
    async load(c) {
      const [addr, cats, open, prep, active, recent] = await Promise.all([
        settle(api("GET", "/api/addresses" + q())), settle(api("GET", "/api/categories")),
        settle(api("GET", "/api/restaurants" + q({ orderable: "true", limit: 12, for_user_id: false }))),
        settle(api("GET", "/api/restaurants" + q({ status: "candidate", limit: 6, for_user_id: false }))),
        settle(api("GET", "/api/orders/active" + q())), settle(api("GET", "/api/orders" + q({ limit: 3 }))),
      ]);
      Object.assign(c.state, { addr, cats, open, prep, active, recent });
    },
    render(c) {
      const { addr, cats, open, prep, active, recent } = c.state;
      const def = addr.ok ? (addr.data.addresses || []).find((a) => a.is_default) || (addr.data.addresses || [])[0] : null;
      const addrLine = addr.ok
        ? (def ? html`<a class="bm-addr" href="#/addresses">${icon("pin")}<span><span class="bm-caption">받는 곳</span><span class="bm-key">${def.label || ""} ${[def.dong, def.detail].filter(Boolean).join(" ")}</span></span>${icon("chevron-right")}</a>`
          : html`<a class="bm-addr" href="#/addresses/new">${icon("pin")}<span><span class="bm-caption">받는 곳</span><span class="bm-key">받는 곳을 정해 주세요</span></span>${icon("chevron-right")}</a>`)
        : inlineError(addr.err, "retry", "받는 곳");
      const act = active.ok ? active.data.orders || [] : [];
      return html`<div class="bm-stack bm-stack--loose">
        <h1 class="bm-h1">${S.role === "guardian" ? "가게 둘러보기" : "오늘은 무엇을 드실까요?"}</h1>
        ${proxyNote()}
        ${addrLine}
        ${def && def.in_service_area === false ? notice("warning", "이 주소는 아직 배달하지 않아요", "서비스 준비 지역이에요. 가게에서 찾아가기는 할 수 있어요.") : ""}
        ${act.length ? html`<a class="bm-notice bm-notice--success bm-notice--link" href="#/order/${act[0].id}">${icon("status-delivering")}<span class="bm-notice__main"><span class="bm-notice__title">진행 중인 주문이 ${act.length}건 있어요</span><span class="bm-notice__body">${act[0].restaurant.name} · ${act[0].status_label} — 눌러서 보기</span></span></a>` : ""}
        <form class="bm-search-form" data-form="search" role="search"><label class="bm-sr-only" for="home-q">가게나 메뉴 찾기</label>
          <div class="bm-search">${icon("search")}<input class="bm-input" id="home-q" name="q" type="search" placeholder="가게나 메뉴 이름" autocomplete="off"></div></form>
        ${cats.ok ? html`<ul class="bm-cats" aria-label="카테고리"><li><a class="bm-cat" href="#/list"><span class="bm-cat__icon">${icon("cat-all", "bm-icon--lg")}</span>전체</a></li>
          ${(cats.data.categories || []).map((ct) => html`<li><a class="bm-cat" href="#/list?category=${encodeURIComponent(ct.name)}"><span class="bm-cat__icon">${icon(catIcon(ct.name), "bm-icon--lg")}</span>${ct.name}<span class="bm-sr-only"> ${ct.count}곳</span></a></li>`)}</ul>` : inlineError(cats.err, "retry", "카테고리")}
        ${sec("지금 주문할 수 있는 가게", open.ok ? ((open.data.restaurants || []).length ? html`<div class="bm-grid">${open.data.restaurants.map(storeCard)}</div>` : empty("지금 주문할 수 있는 가게가 없어요", "영업 시간이 아니거나 아직 입점한 가게가 없어요.")) : inlineError(open.err, "retry"), html`<a class="bm-link" href="#/list?orderable=true">모두 보기</a>`)}
        ${sec("입점 준비 중인 가게", html`<p class="bm-sub">안암동의 실제 가게예요. 아직 제휴 전이라 주문할 수 없고, 메뉴와 가격은 조사한 값이에요.</p>${prep.ok ? ((prep.data.restaurants || []).length ? html`<div class="bm-grid">${prep.data.restaurants.map(storeCard)}</div>` : html`<p class="bm-sub">보여 줄 가게가 없어요.</p>`) : inlineError(prep.err, "retry")}`, html`<a class="bm-link" href="#/list?status=candidate">모두 보기</a>`)}
        ${sec("다시 주문", recent.ok ? ((recent.data.orders || []).length ? html`<ul class="bm-list">${recent.data.orders.slice(0, 2).map(orderRow)}</ul>` : html`<p class="bm-sub">아직 주문한 적이 없어요.</p>`) : inlineError(recent.err, "retry"))}
      </div>`;
    },
    forms: { search: (f) => { const v = f.q.value.trim(); if (v) go("#/search?q=" + encodeURIComponent(v)); } },
    actions: { reorder: (el, e, c) => doReorder(el.dataset.id, el) },
    onEvent(evs, c) { if (evs.some((e) => e.type.startsWith("order."))) c.reload(); },
  });

  function orderRow(o) {
    const who = o.ordered_by === "guardian" ? (o.user && o.user.id !== myId() ? badge("role-guardian", `${o.user.display_name}님 대신 주문`) : badge("role-guardian", "보호자가 대신 주문")) : (o.user && o.user.id !== myId() ? badge("role-senior", `${o.user.display_name}님 주문`) : "");
    return html`<li><div class="bm-list-row bm-list-row--order">
      <a class="bm-list-row__main" href="#/order/${o.id}"><span class="bm-list-row__title">${o.restaurant ? o.restaurant.name : ""} · ${itemsText(o.items)}</span>
        <span class="bm-list-row__sub">${kstDay(o.created_at)} ${kstTime(o.created_at)} · ${won(o.amounts && o.amounts.total_amount)} ${o.via === "voice" ? "· 말로 주문" : ""}</span>
        <span class="bm-tags">${statusBadge(o)}${o.is_test ? badge("test", "테스트 주문") : ""}${who}</span></a>
      <span class="bm-list-row__trail">${!o.is_active ? html`<button type="button" class="bm-btn bm-btn--sm" data-act="reorder" data-id="${o.id}">${icon("refresh")}다시 주문</button>` : html`<a class="bm-btn bm-btn--sm" href="#/order/${o.id}">상태 보기</a>`}</span>
    </div></li>`;
  }
  async function doReorder(id, btn) {
    setBusy(btn, true, "담는 중");
    try {
      const r = await handleCartMismatch((replace) => api("POST", `/api/orders/${id}/reorder`, { replace }));
      if (!r) return;
      if (r.skipped && r.skipped.length) {
        await sheet({ title: "담지 못한 메뉴가 있어요", body: html`<ul class="bm-list">${r.skipped.map((s) => html`<li><div class="bm-list-row"><span class="bm-list-row__main"><span class="bm-list-row__title">${s.name}</span><span class="bm-list-row__sub">${MENU_REASON[s.reason] || s.reason}</span></span></div></li>`)}</ul>`, cancel: "장바구니 보기" });
      }
      if (r.cart && r.cart.for_user_id && r.cart.for_user_id !== myId() && S.setProxy) S.setProxy({ user_id: r.cart.for_user_id, display_name: r.cart.for_display_name || "가족" });
      toast("장바구니에 다시 담았어요. 가격이 바뀌었을 수 있어요.");
      go("#/cart");
    } catch (err) { toast(errMsg(err)); }
    finally { setBusy(btn, false); }
  }

  /* ───── G-02 찾기 ───── */
  const RECENT_KEY = "bm_recent_search";
  const recentGet = () => { try { return JSON.parse(localStorage.getItem(RECENT_KEY) || "[]"); } catch (e) { return []; } };
  const recentAdd = (w) => { try { localStorage.setItem(RECENT_KEY, JSON.stringify([w, ...recentGet().filter((x) => x !== w)].slice(0, 8))); } catch (e) { /* 보조 */ } };
  const search = (p, query) => ({
    title: "찾기",
    async load(c) {
      c.state.q = (query.get("q") || "").trim();
      c.state.orderable = query.get("orderable") === "true";
      c.state.pmax = query.get("price_max") || "";
      if (c.state.q) {
        recentAdd(c.state.q);
        c.state.res = await settle(api("GET", "/api/search" + q({ q: c.state.q, orderable: c.state.orderable ? "true" : "", price_max: c.state.pmax, limit: 30, for_user_id: false })));
      }
    },
    render(c) {
      const { res } = c.state;
      const link = (over) => { const u = new URLSearchParams({ q: c.state.q }); if (c.state.orderable) u.set("orderable", "true"); if (c.state.pmax) u.set("price_max", c.state.pmax); Object.entries(over).forEach(([k, v]) => (v ? u.set(k, v) : u.delete(k))); return "#/search?" + u; };
      let body = "";
      if (!c.state.q) {
        const rec = recentGet();
        body = rec.length ? html`<section class="bm-stack bm-stack--tight"><h2 class="bm-h3">최근 찾은 말</h2><div class="bm-chips">${rec.map((w) => html`<a class="bm-chip" href="#/search?q=${encodeURIComponent(w)}">${w}</a>`)}</div>
          <p><button type="button" class="bm-btn bm-btn--ghost bm-btn--sm" data-act="clear-recent">최근 찾은 말 지우기</button></p></section>` : html`<p class="bm-sub">가게 이름이나 메뉴 이름(예: 죽, 국밥)을 적어 주세요.</p>`;
      } else if (!res.ok) {
        body = res.err.code === "query_too_short" ? notice("warning", res.err.message || "두 글자 이상 적어 주세요") : errorState(res.err);
      } else {
        const rs = res.data.restaurants || [], ms = res.data.menus || [];
        body = rs.length + ms.length === 0
          ? empty(`‘${c.state.q}’을 찾지 못했어요`, "다른 말로 찾아보세요.", { label: "가게 둘러보기", href: "#/list" })
          : html`<p class="bm-key" role="status">가게 ${rs.length}곳, 메뉴 ${ms.length}개</p>
            ${rs.length ? sec("가게", html`<div class="bm-grid">${rs.map(storeCard)}</div>`) : ""}
            ${ms.length ? sec("메뉴", html`<div class="bm-grid">${ms.map((m) => menuCard(m, null))}</div>`) : ""}
            ${ms.some((m) => (m.image_url || m.code) && !m.source) ? photoCredit() : ""}`;
      }
      return html`<div class="bm-stack">
        <h1 class="bm-h1">찾기</h1>
        <form data-form="search" role="search" class="bm-stack bm-stack--tight"><label class="bm-sr-only" for="s-q">가게나 메뉴 찾기</label>
          <div class="bm-row bm-row--nowrap"><div class="bm-search bm-grow">${icon("search")}<input class="bm-input" id="s-q" name="q" type="search" value="${c.state.q}" placeholder="가게나 메뉴 이름" autocomplete="off"></div>
          <button type="submit" class="bm-btn bm-btn--primary">찾기</button></div></form>
        ${c.state.q ? html`<div class="bm-chips" role="group" aria-label="거르기">
          <a class="bm-chip" href="${link({ orderable: c.state.orderable ? "" : "true" })}" aria-pressed="${c.state.orderable}">주문할 수 있는 것만</a>
          <a class="bm-chip" href="${link({ price_max: c.state.pmax === "10000" ? "" : "10000" })}" aria-pressed="${c.state.pmax === "10000"}">1만 원 이하</a></div>` : ""}
        ${body}</div>`;
    },
    forms: { search: (f) => { const v = f.q.value.trim(); if (v) go("#/search?q=" + encodeURIComponent(v)); } },
    actions: { "clear-recent": (el, e, c) => { try { localStorage.removeItem(RECENT_KEY); } catch (er) { /* */ } c.rerender(); } },
  });

  /* ───── G-03 가게 목록 ───── */
  const FILTERS = [["orderable", "주문할 수 있는 곳"], ["delivery", "배달 가능"], ["pickup", "포장 가능"], ["favorites", "찜한 가게"]];
  const list = (p, query) => ({
    title: "가게 목록",
    async load(c) {
      c.state.f = Object.fromEntries(["category", "status", "sort", "orderable", "delivery", "pickup", "favorites", "max_delivery_fee"].map((k) => [k, query.get(k) || ""]));
      const [r, cats] = await Promise.all([api("GET", "/api/restaurants" + q({ ...c.state.f, limit: 20, for_user_id: false })), settle(api("GET", "/api/categories"))]);
      c.state.items = r.restaurants || []; c.state.has_more = r.has_more; c.state.cats = cats;
    },
    render(c) {
      const f = c.state.f;
      const link = (over) => { const u = new URLSearchParams(); Object.entries({ ...f, ...over }).forEach(([k, v]) => v && u.set(k, v)); return "#/list?" + u; };
      const title = f.status === "candidate" ? "입점 준비 중인 가게" : f.category || "가게 목록";
      return html`<div class="bm-stack">
        <h1 class="bm-h1">${title}</h1>
        ${f.status === "candidate" ? notice("", "실제 가게지만 아직 제휴 전이에요", "주문할 수 없어요. 메뉴와 가격은 조사한 값이라 실제와 다를 수 있어요.") : ""}
        <div class="bm-chips" role="group" aria-label="거르기">${FILTERS.map(([k, l]) => html`<a class="bm-chip" href="${link({ [k]: f[k] ? "" : "true" })}" aria-pressed="${!!f[k]}">${l}</a>`)}
          <a class="bm-chip" href="${link({ max_delivery_fee: f.max_delivery_fee === "0" ? "" : "0" })}" aria-pressed="${f.max_delivery_fee === "0"}">배달비 없음</a></div>
        <div class="bm-row">
          <div class="bm-field bm-grow"><label class="bm-label" for="l-cat">카테고리</label><select class="bm-select" id="l-cat" data-change="nav">${html`<option value="${link({ category: "" })}">전체</option>`}${c.state.cats.ok ? (c.state.cats.data.categories || []).map((ct) => html`<option value="${link({ category: ct.name })}" ${f.category === ct.name ? raw("selected") : ""}>${ct.name} (${ct.count})</option>`) : ""}</select></div>
          <div class="bm-field bm-grow"><label class="bm-label" for="l-sort">정렬</label><select class="bm-select" id="l-sort" data-change="nav">${[["", "기본 순서"], ["delivery_fee", "배달비 낮은 순"], ["min_order", "최소 주문 낮은 순"], ["name", "이름 순"]].map(([v, l]) => html`<option value="${link({ sort: v })}" ${f.sort === v ? raw("selected") : ""}>${l}</option>`)}</select></div>
        </div>
        ${c.state.items.length ? html`<div class="bm-grid">${c.state.items.map(storeCard)}</div>
          ${c.state.has_more ? html`<button type="button" class="bm-btn bm-btn--block" data-act="more">더 보기</button>` : ""}`
          : empty("조건에 맞는 가게가 없어요", "고른 조건을 줄여 보세요.", { label: "필터 지우기", href: "#/list" })}
      </div>`;
    },
    changes: { nav: (el) => { location.hash = el.value; } },
    actions: {
      async more(el, e, c) {
        setBusy(el, true, "불러오는 중");
        try {
          const last = c.state.items[c.state.items.length - 1];
          const r = await api("GET", "/api/restaurants" + q({ ...c.state.f, limit: 20, before: last && last.id, for_user_id: false }));
          c.state.items.push(...(r.restaurants || [])); c.state.has_more = r.has_more; c.rerender();
        } catch (err) { toast(errMsg(err)); setBusy(el, false); }
      },
    },
  });

  /* ───── G-04 가게 상세 ───── */
  const store = (p, query) => ({
    title: "가게",
    async load(c) {
      c.state.tab = query.get("tab") || "menu";
      const [r, cart] = await Promise.all([api("GET", `/api/restaurants/${p.id}` + q()), settle(api("GET", "/api/cart" + q()))]);
      Object.assign(c.state, r, { cart });
      document.title = r.restaurant.name + " · 밥마중";
      if (c.state.tab === "reviews") c.state.reviews = await settle(api("GET", `/api/restaurants/${p.id}/reviews?limit=20`));
    },
    render(c) {
      const r = c.state.restaurant, prep = isPrep(r), demo = r.status === "demo" || r.is_demo;
      const tab = c.state.tab;
      const tabs = [["menu", "메뉴"], ["info", "가게 정보"], ["reviews", "리뷰"]];
      let body;
      if (tab === "info") body = storeInfo(r);
      else if (tab === "reviews") body = reviewsTab(c);
      else {
        const menus = c.state.menus || [];
        const cats = c.state.menu_categories || [];
        const groups = cats.length ? cats.map((ct) => [ct.name, menus.filter((m) => m.category && m.category.id === ct.id)]) : [];
        const loose = menus.filter((m) => !m.category || !cats.some((ct) => ct.id === m.category.id));
        if (loose.length) groups.push([cats.length ? "그 밖의 메뉴" : "메뉴", loose]);
        body = menus.length ? html`${groups.filter((g) => g[1].length).map(([n, ms]) => html`<section class="bm-stack bm-stack--tight"><h2 class="bm-h3">${n}</h2><div class="bm-stack bm-stack--tight">${ms.map((m) => menuCard(m, r))}</div></section>`)}${demo ? photoCredit() : ""}`
          : empty("아직 등록된 메뉴가 없어요");
      }
      const cart = c.state.cart.ok ? c.state.cart.data.cart : null;
      return html`<div class="bm-stack ${cart && cart.items && cart.items.length && !prep ? "has-dock" : ""}">
        ${back("#/list")}
        ${photo(r, { cls: "bm-hero" })}
        <div class="bm-section-head"><h1 class="bm-h1">${r.name}</h1>
          <button type="button" class="bm-icon-btn" data-act="fav" aria-pressed="${!!r.is_favorite}">${icon("heart")}<span class="bm-label-auto">${r.is_favorite ? "찜 빼기" : "찜하기"}</span></button></div>
        <div class="bm-tags">${restaurantBadges(r)}${r.service_category ? badge("", r.service_category) : ""}</div>
        ${r.description ? html`<p class="bm-body">${r.description}</p>` : ""}
        ${!prep ? html`<ul class="bm-meta-list">
          <li>${icon("clock")}${r.prep_minutes_default ? `조리 약 ${r.prep_minutes_default}분` : "조리 시간 확인 안 됨"}</li>
          <li>${icon("status-delivering")}${r.delivery_fee == null ? "배달비 확인 안 됨" : "배달비 " + won(r.delivery_fee)}</li>
          <li>${r.min_order_amount == null ? "최소 주문 확인 안 됨" : "최소 주문 " + won(r.min_order_amount)}</li>
          ${r.hours_text ? html`<li>${icon("calendar")}${r.hours_text}</li>` : ""}</ul>` : ""}
        ${prep ? notice("", "아직 주문할 수 없어요", "입점 준비 중인 실제 가게예요. 메뉴와 가격은 확인하고 있어요. 아래 값은 조사한 날의 값이에요.") : ""}
        ${demo ? notice("demo", "데모 가게예요", "주문은 테스트로만 돼요. 실제 돈은 나가지 않고, 음식도 오지 않아요.") : ""}
        ${!prep && !r.orderable ? notice("warning", "지금은 주문할 수 없어요", REST_REASON[r.not_orderable_reason] || "") : ""}
        ${proxyNote()}
        <div class="bm-tabs" role="tablist" aria-label="가게 정보">${tabs.map(([k, l]) => html`<a class="bm-tab" role="tab" href="#/store/${r.id}?tab=${k}" aria-selected="${tab === k}">${l}</a>`)}</div>
        <div role="tabpanel" class="bm-stack">${body}</div>
        ${!prep ? cartbar(cart) : ""}
      </div>`;
    },
    actions: {
      async fav(el, e, c) {
        const r = c.state.restaurant;
        try {
          const res = await api(r.is_favorite ? "DELETE" : "PUT", `/api/favorites/restaurants/${r.id}`);
          r.is_favorite = res.is_favorite; c.rerender(); toast(r.is_favorite ? "찜했어요" : "찜을 뺐어요");
        } catch (err) { toast(errMsg(err)); }
      },
      "edit-review": (el, e, c) => editReview(el.dataset.id, c),
      "del-review": (el, e, c) => delReview(el.dataset.id, c),
      async "more-reviews"(el, e, c) {
        const rv = c.state.reviews.data; const last = rv.reviews[rv.reviews.length - 1];
        try { const more = await api("GET", `/api/restaurants/${p.id}/reviews?limit=20&before=${last.id}`); rv.reviews.push(...more.reviews); rv.has_more = more.has_more; c.rerender(); }
        catch (err) { toast(errMsg(err)); }
      },
    },
  });
  function storeInfo(r) {
    const yn = (v, y, n) => (v == null ? "확인된 정보가 없어요" : v ? y : n);
    const hours = r.hours || [];
    const src = r.source;
    return html`<dl class="bm-summary">
        <div class="bm-summary__row"><dt>주소</dt><dd>${r.road_address || "확인된 정보가 없어요"}</dd></div>
        <div class="bm-summary__row"><dt>배달</dt><dd>${yn(r.delivery_available, "돼요", "안 돼요")}</dd></div>
        <div class="bm-summary__row"><dt>가게에서 찾아가기</dt><dd>${yn(r.takeout_available, "돼요", "안 돼요")}</dd></div>
        <div class="bm-summary__row"><dt>최소 주문</dt><dd>${wonOr(r.min_order_amount)}</dd></div>
        <div class="bm-summary__row"><dt>배달비</dt><dd>${wonOr(r.delivery_fee)}</dd></div>
        <div class="bm-summary__row"><dt>지금</dt><dd>${r.open_now == null ? "영업 여부 확인 안 됨" : r.open_now ? "영업 중" : "영업 시간 아님"}</dd></div></dl>
      <section class="bm-stack bm-stack--tight"><h2 class="bm-h3">영업시간</h2>
        ${hours.length ? html`<div class="bm-table-wrap"><table class="bm-table"><thead><tr><th scope="col">요일</th><th scope="col">시간</th><th scope="col">쉬는 시간</th></tr></thead><tbody>
          ${hours.map((h) => html`<tr><td>${WEEKDAYS[h.weekday] || h.weekday}</td><td>${h.closed ? "쉬는 날" : `${h.open_time}~${h.close_time}`}</td><td>${h.break_start ? `${h.break_start}~${h.break_end}` : "-"}</td></tr>`)}</tbody></table></div>`
          : html`<p class="bm-sub">${r.hours_text || "확인된 정보가 없어요"}</p>`}</section>
      ${notice("", "알레르기 안내", "메뉴마다 가게가 알린 알레르기 재료를 보여 드려요. 정보가 없는 메뉴는 '알레르기 정보 없음'으로 표시해요. 걱정되면 주문 전에 가게에 물어봐 주세요.")}
      ${src ? html`<section class="bm-stack bm-stack--tight"><h2 class="bm-h3">조사 출처</h2><dl class="bm-summary">
        <div class="bm-summary__row"><dt>출처</dt><dd><a class="bm-link" href="${src.url}" target="_blank" rel="noopener noreferrer">${src.type || "출처 보기"}</a>${src.second_url ? html` · <a class="bm-link" href="${src.second_url}" target="_blank" rel="noopener noreferrer">두 번째 출처</a>` : ""}</dd></div>
        <div class="bm-summary__row"><dt>확인 날짜</dt><dd>${src.verified_date || "미확인"}</dd></div>
        <div class="bm-summary__row"><dt>확인 상태</dt><dd>${src.verify_status || "미확인"}</dd></div>
        ${src.notes ? html`<div class="bm-summary__row"><dt>메모</dt><dd>${src.notes}</dd></div>` : ""}</dl></section>` : ""}`;
  }
  const stars = (n) => html`<span class="bm-stars" aria-label="5점 만점에 ${n}점">${[1, 2, 3, 4, 5].map((i) => html`<span class="${i <= n ? "is-on" : ""}" aria-hidden="true">${icon("star", "bm-icon--sm")}</span>`)}<span class="bm-caption" aria-hidden="true">${n}점</span></span>`;
  function reviewsTab(c) {
    const rv = c.state.reviews;
    if (!rv) return loading();
    if (!rv.ok) return inlineError(rv.err, "retry");
    const { reviews = [], rating } = rv.data;
    if (!reviews.length) return empty("아직 리뷰가 없어요", "배달이나 포장이 끝난 주문에만 리뷰를 쓸 수 있어요.");
    return html`${rating ? html`<p class="bm-key">평균 ${rating.average}점 · 리뷰 ${rating.count}개 ${rating.is_demo ? badge("demo", "데모 리뷰 포함") : ""}</p>` : ""}
      <ul class="bm-list">${reviews.map((v) => html`<li><div class="bm-list-row bm-list-row--top"><span class="bm-list-row__main">
        <span class="bm-row bm-row--tight">${stars(v.rating)}${v.is_demo ? badge("demo", "데모 리뷰") : ""}${v.mine ? badge("brand", "내 리뷰") : ""}</span>
        ${v.body ? html`<span class="bm-body">${v.body}</span>` : ""}
        <span class="bm-list-row__sub">${v.author_name} · ${kstDay(v.created_at)}</span>
        ${v.merchant_reply ? html`<span class="bm-reply"><b>사장님 답글</b> ${v.merchant_reply}</span>` : ""}
        ${v.mine ? html`<span class="bm-row bm-row--tight"><button type="button" class="bm-btn bm-btn--sm" data-act="edit-review" data-id="${v.id}">${icon("edit")}고치기</button><button type="button" class="bm-btn bm-btn--sm bm-btn--danger" data-act="del-review" data-id="${v.id}">${icon("trash")}지우기</button></span>` : ""}
      </span></div></li>`)}</ul>
      ${rv.data.has_more ? html`<button type="button" class="bm-btn bm-btn--block" data-act="more-reviews">리뷰 더 보기</button>` : ""}`;
  }
  /* 별점 0~5(D32, 0점 허용). cur 가 null 이면 아무것도 고르지 않은 상태 */
  const ratingField = (cur) => html`<fieldset class="bm-field bm-fieldset" data-field="rating"><legend class="bm-label">별점</legend><div class="bm-segment" role="radiogroup">
    ${[0, 1, 2, 3, 4, 5].map((n) => html`<label class="bm-seg-radio"><input type="radio" name="rating" value="${n}" ${cur === n ? raw("checked") : ""}><span>${n}점</span></label>`)}</div>
    <p class="bm-hint">0점은 별로였어요, 5점은 아주 좋았어요.</p></fieldset>`;
  async function editReview(id, c) {
    const v = c.state.reviews.data.reviews.find((x) => String(x.id) === String(id));
    const fd = await sheet({ title: "리뷰 고치기", body: html`${ratingField(v.rating)}<div class="bm-field"><label class="bm-label" for="rv-b">내용</label><textarea class="bm-textarea" id="rv-b" name="body" maxlength="1000">${v.body || ""}</textarea></div>`, confirm: "고치기" });
    if (!fd) return;
    try { await api("PATCH", `/api/reviews/${id}`, { rating: Number(fd.get("rating")), body: fd.get("body") || null }); toast("리뷰를 고쳤어요"); c.reload(); }
    catch (err) { toast(errMsg(err)); }
  }
  async function delReview(id, c) {
    if (!(await sheet({ title: "리뷰를 지울까요?", desc: "지운 리뷰는 되살릴 수 없어요.", confirm: "지우기", danger: true, alert: true }))) return;
    try { await api("DELETE", `/api/reviews/${id}`); toast("리뷰를 지웠어요"); c.reload(); } catch (err) { toast(errMsg(err)); }
  }

  /* ───── G-05 메뉴 상세 ───── */
  const menu = (p) => ({
    title: "메뉴",
    async load(c) {
      const [m, cart] = await Promise.all([api("GET", `/api/menus/${p.id}` + q()), settle(api("GET", "/api/cart" + q()))]);
      Object.assign(c.state, m, { cart });
      if (!c.state.qty) c.state.qty = 1;
      if (!c.state.sel) c.state.sel = {};
      document.title = m.menu.name + " · 밥마중";
    },
    render(c) {
      const m = c.state.menu, rest = c.state.restaurant || {};
      const prep = !!m.source || PREP.includes(rest.status) || rest.status_label === "입점 준비 중";
      const demo = rest.is_demo;
      const groups = m.option_groups || [];
      const delta = groups.reduce((s, g) => s + (g.options || []).filter((o) => (c.state.sel[g.id] || []).includes(o.id)).reduce((a, o) => a + (o.price_delta || 0), 0), 0);
      const unit = m.price == null ? null : m.price + delta;
      const canAdd = m.orderable && !prep && m.price != null;
      const a = m.allergy_check;
      return html`<div class="bm-stack ${canAdd ? "has-dock" : ""}">
        ${back(`#/store/${m.restaurant_id}`, rest.name || "가게로")}
        ${menuPhoto(m, { status: prep ? "candidate" : demo ? "demo" : "partner", is_demo: demo }, false)}
        ${demo && (m.image_url || m.code) ? photoCredit() : ""}
        <h1 class="bm-h1">${m.name}</h1>
        <p class="bm-sub"><a class="bm-link" href="#/store/${m.restaurant_id}">${rest.name || m.restaurant_name}</a> ${demo ? badge("demo", "데모 가게", "info") : ""}${prep ? badge("prep", "입점 준비 중") : ""}</p>
        ${m.description ? html`<p class="bm-body">${m.description}</p>` : ""}
        <p class="bm-price bm-price--lg">${m.price == null ? "가격 미확인" : won(m.price)}</p>
        ${(m.tags || []).length ? html`<div class="bm-tags">${m.tags.map((t) => badge("", t))}</div>` : ""}
        ${m.sold_out ? notice("warning", "지금은 품절이에요") : ""}
        ${prep ? html`${notice("", "아직 주문할 수 없어요", "입점 준비 중인 실제 가게예요. 가격은 조사한 날의 값이라 실제와 다를 수 있어요.")}${menuSource(m.source)}` : ""}
        ${!prep && !m.orderable && m.not_orderable_reason && !m.sold_out ? notice(m.not_orderable_reason.startsWith("allergy") || m.not_orderable_reason === "health_blocked" ? "danger" : "warning", "주문할 수 없어요", MENU_REASON[m.not_orderable_reason] || m.not_orderable_reason) : ""}
        ${proxyNote()}
        ${groups.length && !prep ? html`<form class="bm-stack" data-form="noop" aria-label="고르기">${groups.map((g) => optGroup(g, c.state.sel[g.id] || []))}</form>` : ""}
        <section class="bm-stack bm-stack--tight" aria-label="알레르기"><h2 class="bm-h3">알레르기 재료</h2>
          ${m.allergen_status === "declared"
            ? html`<p class="bm-body">${(m.allergens || []).length ? "가게가 알린 재료: " + m.allergens.join(", ") : "가게가 표시할 알레르기 재료가 없다고 알렸어요."}</p>`
            : notice("", "알레르기 정보가 없는 메뉴예요", "가게에서 재료 정보를 받지 못했어요. 걱정되면 주문 전에 가게에 물어봐 주세요.")}
          ${a && a.result === "blocked" ? notice("danger", "등록한 알레르기 재료가 들어 있어요", `겹치는 재료: ${(a.matched || []).join(", ")}. 주문할 수 없어요.`) : ""}
          ${a && a.result === "unknown" && m.allergen_status === "declared" ? notice("warning", "알레르기 정보가 확인되지 않았어요") : ""}
          ${a && a.result === "not_listed" ? html`<p class="bm-sub">가게가 알린 재료 기준으로는 등록한 알레르기 재료와 겹치지 않아요. 가게가 알리지 않은 재료가 있을 수 있어요.</p>` : ""}
        </section>
        ${nutritionBox(m.nutrition, m.health_check)}
        ${canAdd ? html`<div class="bm-row bm-row--between"><span class="bm-key" id="qty-l">수량</span>
          <div class="bm-stepper" role="group" aria-labelledby="qty-l"><button type="button" class="bm-stepper__btn" data-act="qty" data-d="-1" ${c.state.qty <= 1 ? raw("disabled") : ""}>${icon("minus")}<span class="bm-label-auto">빼기</span></button>
          <output class="bm-stepper__value" aria-live="polite">${c.state.qty}</output>
          <button type="button" class="bm-stepper__btn" data-act="qty" data-d="1" ${c.state.qty >= 20 ? raw("disabled") : ""}>${icon("plus")}<span class="bm-label-auto">더하기</span></button></div></div>
          <p class="bm-caption">금액은 장바구니에서 서버가 다시 계산해요.</p>
          <div class="bm-dock bm-dock--cart"><div class="bm-cartbar"><div class="bm-cartbar__info"><span class="bm-cartbar__count">${m.name} ${c.state.qty}개</span><span class="bm-cartbar__total">${won(unit * c.state.qty)}</span></div>
          <button type="button" class="bm-btn bm-btn--primary" data-act="add">${won(unit * c.state.qty)} 담기</button></div></div>` : ""}
      </div>`;
    },
    changes: {
      opt(el, e, c) {
        const gid = el.dataset.group; const g = c.state.menu.option_groups.find((x) => String(x.id) === gid);
        const id = Number(el.value) || el.value;
        let cur = c.state.sel[gid] || [];
        if (g.max_select === 1) cur = [id];
        else if (el.checked) { if (cur.length >= g.max_select) { el.checked = false; toast(`최대 ${g.max_select}개까지 고를 수 있어요`); return; } cur = [...cur, id]; }
        else cur = cur.filter((x) => x !== id);
        c.state.sel[gid] = cur; c.rerender();
      },
    },
    actions: {
      qty(el, e, c) { c.state.qty = Math.min(20, Math.max(1, c.state.qty + Number(el.dataset.d))); c.rerender(); },
      async add(el, e, c) {
        const m = c.state.menu;
        const missing = (m.option_groups || []).filter((g) => (c.state.sel[g.id] || []).length < (g.min_select || 0));
        if (missing.length) {
          const fs = document.querySelector(`[data-group-box="${missing[0].id}"]`);
          if (fs) { fs.scrollIntoView({ block: "center" }); fs.querySelector("input").focus(); }
          toast(`‘${missing[0].name}’을(를) 골라 주세요`); return;
        }
        const option_ids = Object.values(c.state.sel).flat();
        setBusy(el, true, "담는 중");
        try {
          const r = await handleCartMismatch((replace) => api("POST", "/api/cart/items", withFor({ menu_id: m.id, quantity: c.state.qty, option_ids, replace })));
          if (r) {
            if (S.chrome) S.chrome();
            const goCart = await sheet({ title: "장바구니에 담았어요", desc: `${m.name} ${c.state.qty}개`, confirm: "장바구니 보기", cancel: "더 둘러보기" });
            if (goCart) go("#/cart"); else go(`#/store/${m.restaurant_id}`);
          }
        } catch (err) {
          setBusy(el, false);
          await sheet({ title: "담지 못했어요", desc: errMsg(err), cancel: "확인" });
        }
      },
    },
  });
  function optGroup(g, sel) {
    const single = g.max_select === 1;
    const req = (g.min_select || 0) > 0;
    return html`<fieldset class="bm-fieldset bm-stack bm-stack--tight" data-group-box="${g.id}"><legend class="bm-h3">${g.name} ${req ? badge("brand", "꼭 골라 주세요") : badge("", single ? "고르기" : `최대 ${g.max_select}개`)}</legend>
      ${(g.options || []).map((o) => html`<label class="bm-check"><input type="${single ? "radio" : "checkbox"}" name="g${g.id}" value="${o.id}" data-change="opt" data-group="${g.id}" id="o${o.id}" ${sel.includes(o.id) ? raw("checked") : ""} ${o.is_available === false ? raw("disabled") : ""}><span class="bm-check__box"></span>
        <span class="bm-grow">${o.name}${o.is_available === false ? " (품절)" : ""}</span><span class="bm-sub">${o.price_delta ? (o.price_delta > 0 ? "+" : "") + won(o.price_delta) : "추가 금액 없음"}</span></label>`)}</fieldset>`;
  }
  function menuSource(s) {
    if (!s) return "";
    return html`<dl class="bm-summary"><div class="bm-summary__row"><dt>조사 출처</dt><dd>${s.url ? html`<a class="bm-link" href="${s.url}" target="_blank" rel="noopener noreferrer">${s.type || "출처 보기"}</a>` : "미확인"}</dd></div>
      <div class="bm-summary__row"><dt>확인 날짜</dt><dd>${s.verified_date || "미확인"}</dd></div>
      ${s.price_note ? html`<div class="bm-summary__row"><dt>가격 메모</dt><dd>${s.price_note}</dd></div>` : ""}
      <div class="bm-summary__row"><dt>확인 상태</dt><dd>${s.verify_status || "미확인"}</dd></div></dl>`;
  }
  function nutritionBox(n, hc) {
    if (!n && !hc) return "";
    const v = (x, u) => (x == null ? "모름" : `${x}${u}`);
    return html`<section class="bm-stack bm-stack--tight" aria-label="영양"><h2 class="bm-h3">영양 정보 ${n && n.confidence !== "verified" ? badge("warning", "추정치") : n ? badge("success", "확인된 값") : ""}</h2>
      ${n ? html`<dl class="bm-summary"><div class="bm-summary__row"><dt>열량</dt><dd>${v(n.kcal, "kcal")}</dd></div><div class="bm-summary__row"><dt>나트륨</dt><dd>${v(n.sodium_mg, "mg")}</dd></div>
        <div class="bm-summary__row"><dt>당류</dt><dd>${v(n.sugars_g, "g")}</dd></div><div class="bm-summary__row"><dt>단백질</dt><dd>${v(n.protein_g, "g")}</dd></div><div class="bm-summary__row"><dt>칼륨</dt><dd>${v(n.potassium_mg, "mg")}</dd></div></dl>
        ${n.basis ? html`<p class="bm-caption">근거: ${n.basis}</p>` : ""}${(n.sources || []).length ? html`<p class="bm-caption">출처: ${n.sources.map((s, i) => html`${i ? ", " : ""}<a class="bm-link" href="${s.url}" target="_blank" rel="noopener noreferrer">${s.name}</a>`)}</p>` : ""}
        <p class="bm-caption">${n.disclaimer || ""}</p>` : ""}
      ${hc ? html`${(hc.items || []).map((it) => html`<p class="bm-sub">${it.key}: ${it.value == null ? "모름" : it.value} / 기준 ${it.limit} — ${{ ok: "기준 안", over: "기준을 넘어요", unknown: "값을 몰라요", missing_tag: "필요한 표시가 없어요" }[it.result] || it.result}</p>`)}<p class="bm-caption">${hc.disclaimer || "의학적 기준이 아니에요."}</p>` : ""}
    </section>`;
  }

  /* ───── G-06 장바구니 ───── */
  const cartScreen = () => ({
    title: "장바구니",
    async load(c) {
      const [cart, coupons] = await Promise.all([api("GET", "/api/cart" + q()), settle(api("GET", "/api/coupons?status=available"))]);
      c.state.cart = cart.cart; c.state.coupons = coupons;
    },
    render(c) {
      const cart = c.state.cart;
      if (!cart || !cart.items || !cart.items.length) return html`<h1 class="bm-h1">장바구니</h1>${proxyNote()}${empty("장바구니가 비어 있어요", "가게에서 먹고 싶은 메뉴를 담아 보세요.", { label: "가게 둘러보기", href: "#/list" })}`;
      const probs = (cart.checks && cart.checks.problems) || [];
      const soft = ["address_required", "out_of_service_area"];
      const blocking = probs.filter((x) => !soft.includes(x.code));
      const cps = c.state.coupons.ok ? c.state.coupons.data.coupons || [] : [];
      const r = cart.restaurant || {};
      return html`<div class="bm-stack has-dock">
        <h1 class="bm-h1">장바구니</h1>
        ${proxyNote()}
        <p class="bm-key"><a class="bm-link" href="#/store/${r.id}">${r.name}</a> ${r.is_demo ? badge("demo", "데모 가게", "info") : ""}</p>
        <ul class="bm-list">${cart.items.map((it) => html`<li><div class="bm-list-row bm-list-row--top"><span class="bm-list-row__main">
          <span class="bm-list-row__title">${it.name}</span>
          ${(it.options || []).length ? html`<span class="bm-list-row__sub">${it.options.map((o) => `${o.group}: ${o.name}${o.price_delta ? " +" + won(o.price_delta) : ""}`).join(" · ")}</span>` : ""}
          <span class="bm-price">${won(it.line_amount)}</span>
          ${it.orderable === false ? html`<span class="bm-error-text">${icon("alert")}${MENU_REASON[it.not_orderable_reason] || "지금 주문할 수 없어요"}</span>` : ""}
          <span class="bm-row bm-row--between"><span class="bm-stepper" role="group" aria-label="${it.name} 수량">
            <button type="button" class="bm-stepper__btn" data-act="iqty" data-id="${it.id}" data-q="${it.quantity - 1}" ${it.quantity <= 1 ? raw("disabled") : ""}>${icon("minus")}<span class="bm-label-auto">빼기</span></button>
            <output class="bm-stepper__value">${it.quantity}</output>
            <button type="button" class="bm-stepper__btn" data-act="iqty" data-id="${it.id}" data-q="${it.quantity + 1}" ${it.quantity >= 20 ? raw("disabled") : ""}>${icon("plus")}<span class="bm-label-auto">더하기</span></button></span>
            <button type="button" class="bm-btn bm-btn--sm bm-btn--ghost" data-act="idel" data-id="${it.id}">${icon("trash")}지우기</button></span>
        </span></div></li>`)}</ul>
        <fieldset class="bm-fieldset bm-stack bm-stack--tight"><legend class="bm-h3">받는 방법</legend>
          <label class="bm-check"><input type="radio" name="ful" value="delivery" data-change="ful" ${cart.fulfillment === "delivery" ? raw("checked") : ""}><span class="bm-check__box"></span><span>배달로 받기</span></label>
          <label class="bm-check"><input type="radio" name="ful" value="pickup" data-change="ful" ${cart.fulfillment === "pickup" ? raw("checked") : ""}><span class="bm-check__box"></span><span>가게에서 찾아가기</span></label></fieldset>
        ${S.proxy() ? "" : html`<section class="bm-stack bm-stack--tight"><h2 class="bm-h3">쿠폰</h2>
          ${c.state.coupons.ok ? (cps.length ? html`<div class="bm-field"><label class="bm-label" for="cp">쓸 쿠폰</label><select class="bm-select" id="cp" data-change="coupon"><option value="">쓰지 않기</option>${cps.map((cp) => html`<option value="${cp.id}" ${cart.coupon && cart.coupon.id === cp.id ? raw("selected") : ""}>${cp.name}${cp.is_demo ? " (데모)" : ""}</option>`)}</select></div>` : html`<p class="bm-sub">쓸 수 있는 쿠폰이 없어요. <a class="bm-link" href="#/coupons">쿠폰 번호 넣기</a></p>`) : inlineError(c.state.coupons.err)}</section>`}
        ${amountsSummary(cart.amounts)}
        ${limitBox(cart.limit)}
        ${problemsBox(blocking)}
        <p><button type="button" class="bm-btn bm-btn--ghost bm-btn--sm" data-act="clear">${icon("trash")}장바구니 비우기</button></p>
        <div class="bm-dock bm-dock--cart"><div class="bm-cartbar"><div class="bm-cartbar__info"><span class="bm-cartbar__count">모두 합쳐서</span><span class="bm-cartbar__total">${won(cart.amounts && cart.amounts.total_amount)}</span></div>
          ${blocking.length ? html`<button type="button" class="bm-btn bm-btn--primary" disabled>주문할 수 없어요</button>` : html`<a class="bm-btn bm-btn--primary" href="#/checkout">주문하러 가기</a>`}</div></div>
      </div>`;
    },
    actions: {
      async iqty(el, e, c) { try { c.state.cart = (await api("PATCH", `/api/cart/items/${el.dataset.id}` + q(), { quantity: Number(el.dataset.q) })).cart; c.rerender(); if (S.chrome) S.chrome(); } catch (err) { toast(errMsg(err)); } },
      async idel(el, e, c) { try { c.state.cart = (await api("DELETE", `/api/cart/items/${el.dataset.id}` + q())).cart; c.rerender(); if (S.chrome) S.chrome(); toast("메뉴를 뺐어요"); } catch (err) { toast(errMsg(err)); } },
      async clear(el, e, c) {
        if (!(await sheet({ title: "장바구니를 비울까요?", confirm: "비우기", danger: true }))) return;
        try { c.state.cart = (await api("DELETE", "/api/cart" + q())).cart; c.rerender(); if (S.chrome) S.chrome(); } catch (err) { toast(errMsg(err)); }
      },
    },
    changes: {
      async ful(el, e, c) { try { c.state.cart = (await api("PUT", "/api/cart", withFor({ fulfillment: el.value }))).cart; c.rerender(); } catch (err) { toast(errMsg(err)); c.rerender(); } },
      async coupon(el, e, c) { try { c.state.cart = (await api("PUT", "/api/cart", withFor({ user_coupon_id: el.value ? Number(el.value) : null }))).cart; c.rerender(); } catch (err) { toast(errMsg(err)); c.rerender(); } },
    },
  });
  function limitBox(l) {
    if (!l) return "";
    const rem = l.remaining || {};
    const lines = [["per_order", "한 번"], ["daily", "오늘"], ["weekly", "이번 주"], ["monthly", "이번 달"]].filter(([k]) => rem[k] != null).map(([k, n]) => `${n} ${won(rem[k])}`);
    if (!l.allowed) return notice("danger", "지금은 주문할 수 없어요", l.block_code ? BLOCK_MSG[l.block_code] || l.block_code : "");
    return html`${l.requires_approval ? notice("warning", "보호자 승인이 있어야 주문할 수 있어요", (l.approval_reasons || []).map((x) => APPROVAL_REASON[x] || x).join(" · ")) : ""}
      ${lines.length ? html`<p class="bm-sub">남은 한도: ${lines.join(" · ")}</p>` : ""}`;
  }

  /* ───── G-07 주문 확인 ───── */
  const DOOR = ["", "문 앞에 두고 벨 눌러 주세요", "직접 받을게요", "도착하면 전화해 주세요"];
  const checkout = () => ({
    title: "주문 확인",
    async load(c) {
      const [cart, addr, pay] = await Promise.all([api("GET", "/api/cart" + q()), settle(api("GET", "/api/addresses" + q())), settle(api("GET", "/api/payments/config"))]);
      c.state.cart = cart.cart; c.state.addr = addr; c.state.pay = pay;
    },
    render(c) {
      const cart = c.state.cart;
      if (!cart || !cart.items || !cart.items.length) return html`<h1 class="bm-h1">주문 확인</h1>${empty("장바구니가 비어 있어요", "", { label: "가게 둘러보기", href: "#/list" })}`;
      const addrs = c.state.addr.ok ? c.state.addr.data.addresses || [] : [];
      const probs = (cart.checks && cart.checks.problems) || [];
      const unknownAllergy = probs.some((x) => x.code === "allergy_unknown") || cart.items.some((i) => i.allergy_check && i.allergy_check.result === "unknown");
      const payer = S.proxy() ? (cart.limit && cart.limit.payment_mode === "stored_method" ? "보호자(나) · 등록한 테스트 결제수단" : "보호자(나)") : "나";
      const pv = c.state.pay.ok ? c.state.pay.data : null;
      return html`<div class="bm-stack has-dock">
        ${back("#/cart", "장바구니로")}
        <h1 class="bm-h1">주문 확인</h1>
        ${proxyNote()}
        <section class="bm-stack bm-stack--tight"><h2 class="bm-h3">받는 방법</h2><p class="bm-body">${cart.fulfillment === "pickup" ? "가게에서 찾아가기" : "배달로 받기"} <a class="bm-link" href="#/cart">바꾸기</a></p></section>
        ${cart.fulfillment === "delivery" ? html`<section class="bm-stack bm-stack--tight" data-field="address_id"><h2 class="bm-h3">받는 곳</h2>
          ${!c.state.addr.ok ? inlineError(c.state.addr.err, "retry") : addrs.length ? html`<div class="bm-stack bm-stack--tight" role="radiogroup" aria-label="받는 곳">${addrs.map((a) => html`<label class="bm-check"><input type="radio" name="addr" value="${a.id}" data-change="addr" ${cart.address && cart.address.id === a.id ? raw("checked") : ""}><span class="bm-check__box"></span>
            <span class="bm-grow">${a.label ? html`<b>${a.label}</b> ` : ""}${[a.sigungu, a.dong, a.detail].filter(Boolean).join(" ")}${a.in_service_area === false ? html` ${badge("warning", "서비스 준비 지역")}` : ""}</span></label>`)}</div>` : html`<p class="bm-sub">아직 받는 곳이 없어요.</p>`}
          <p><a class="bm-btn bm-btn--sm" href="#/addresses/new?return=checkout">${icon("plus")}받는 곳 추가</a></p></section>` : ""}
        <section class="bm-stack bm-stack--tight"><h2 class="bm-h3">요청 사항</h2>
          <div class="bm-field"><label class="bm-label" for="door">문 앞 요청</label><select class="bm-select" id="door" data-change="note">${DOOR.map((d) => html`<option value="${d}" ${cart.request_note && cart.request_note.startsWith(d) && d ? raw("selected") : ""}>${d || "고르지 않기"}</option>`)}</select></div>
          <div class="bm-field"><label class="bm-label" for="memo">가게에 남길 말</label><textarea class="bm-textarea" id="memo" maxlength="200" placeholder="예: 덜 짜게 해 주세요" data-change="note">${(cart.request_note || "").replace(/^(문 앞에 두고 벨 눌러 주세요|직접 받을게요|도착하면 전화해 주세요)( \/ )?/, "")}</textarea></div></section>
        <section class="bm-stack bm-stack--tight"><h2 class="bm-h3">메뉴</h2><ul class="bm-list">${cart.items.map((i) => html`<li><div class="bm-list-row"><span class="bm-list-row__main"><span class="bm-list-row__title">${i.name} ${i.quantity}개</span>${(i.options || []).length ? html`<span class="bm-list-row__sub">${i.options.map((o) => o.name).join(", ")}</span>` : ""}</span><span class="bm-list-row__trail">${won(i.line_amount)}</span></div></li>`)}</ul></section>
        <section class="bm-stack bm-stack--tight"><h2 class="bm-h3">결제</h2>
          <p class="bm-row bm-row--tight">${testPayBadge()}<span class="bm-body">결제하는 사람: ${payer}</span></p>
          ${pv ? html`<p class="bm-sub">${pv.provider === "toss_test" ? "토스페이먼츠 테스트 환경" : "밥마중 모의 결제(테스트)"} · ${pv.test_notice || "실제 돈은 나가지 않아요."}</p>` : html`<p class="bm-sub">테스트 결제예요. 실제 돈은 나가지 않아요.</p>`}</section>
        ${amountsSummary(cart.amounts)}
        ${limitBox(cart.limit)}
        ${problemsBox(probs.filter((x) => x.code !== "allergy_unknown"))}
        ${unknownAllergy ? html`<div class="bm-stack bm-stack--tight">${notice("warning", "알레르기 정보가 없는 메뉴가 있어요", "가게가 재료 정보를 알리지 않았어요. 알레르기가 걱정되면 주문하지 말거나 가게에 먼저 물어봐 주세요.")}
          <label class="bm-check"><input type="checkbox" id="ack-allergy"><span class="bm-check__box"></span><span>알레르기 정보가 없다는 것을 확인했어요</span></label></div>` : ""}
        <p class="bm-error-text" id="co-err" hidden></p>
        <div class="bm-dock bm-dock--cart"><div class="bm-cartbar"><div class="bm-cartbar__info"><span class="bm-cartbar__count">테스트 결제</span><span class="bm-cartbar__total">${won(cart.amounts && cart.amounts.total_amount)}</span></div>
          <button type="button" class="bm-btn bm-btn--primary" data-act="order" ${cart.checks && cart.checks.can_order === false && probs.some((x) => !["allergy_unknown"].includes(x.code)) ? raw("disabled") : ""}>${cart.limit && cart.limit.requires_approval ? "승인 요청 보내기" : won(cart.amounts && cart.amounts.total_amount) + " 결제하기"}</button></div></div>
      </div>`;
    },
    changes: {
      async addr(el, e, c) { try { c.state.cart = (await api("PUT", "/api/cart", withFor({ address_id: Number(el.value) }))).cart; c.rerender(); } catch (err) { toast(errMsg(err)); c.reload(); } },
      async note(el, e, c) {
        const door = $("#door").value, memo = $("#memo").value.trim();
        const note = [door, memo].filter(Boolean).join(" / ") || null;
        try { c.state.cart = (await api("PUT", "/api/cart", withFor({ request_note: note }))).cart; toast("요청 사항을 저장했어요"); } catch (err) { toast(errMsg(err)); }
      },
    },
    actions: {
      async order(el, e, c) {
        const cart = c.state.cart;
        const ack = $("#ack-allergy");
        if (ack && !ack.checked) { const er = $("#co-err"); er.textContent = "알레르기 정보가 없다는 것을 확인해 주세요."; er.hidden = false; ack.focus(); return; }
        const approval = cart.limit && cart.limit.requires_approval;
        const ok = await sheet({
          title: approval ? "보호자에게 승인을 요청할까요?" : "이대로 주문할까요?",
          body: html`<ul class="bm-list">${cart.items.map((i) => html`<li><div class="bm-list-row"><span class="bm-list-row__main"><span class="bm-list-row__title">${i.name} ${i.quantity}개</span></span><span class="bm-list-row__trail">${won(i.line_amount)}</span></div></li>`)}</ul>
            ${amountsSummary(cart.amounts, [["결제하는 사람", S.proxy() ? "보호자(나)" : "나"], ["받는 방법", cart.fulfillment === "pickup" ? "가게에서 찾아가기" : "배달"]])}
            ${notice("demo", "테스트 결제예요", "실제 돈은 나가지 않고, 음식도 오지 않아요.")}`,
          confirm: approval ? "승인 요청 보내기" : "주문하기",
        });
        if (!ok) return;
        setBusy(el, true, "주문을 넣는 중");
        try {
          const r = await api("POST", "/api/orders", withFor({ confirm: true, acknowledge_unknown_allergy: !!(ack && ack.checked) }), { idempotent: true, idempotencyKey: idemKey("order") });
          idemDone("order");
          if (S.chrome) S.chrome();
          const nx = r.next || {};
          if (nx.action === "open_checkout") go(`#/pay/${r.order.id}`);
          else { toast(nx.action === "wait_approval" ? "보호자에게 승인을 요청했어요" : "주문을 넣었어요"); go(`#/order/${r.order.id}`); }
        } catch (err) {
          setBusy(el, false);
          if (err.code !== "network" && err.code !== "idempotency_in_progress") idemDone("order");
          if (err.fields) showFieldErrors(document.body, err.fields);
          await sheet({ title: "주문하지 못했어요", desc: errMsg(err), cancel: "확인" });
          c.reload();
        }
      },
    },
  });

  /* ───── G-08 결제 ───── */
  const PAY_MSG = { "payment.declined": "결제가 안 됐어요", "payment.expired": "시간이 지나서 다시 해야 해요", "payment.checking": "결제를 확인하고 있어요", "payment.unavailable": "지금은 결제할 수 없어요" };
  const payKey = (oid) => { const k = "bm_paykey_" + oid; let v = null; try { v = sessionStorage.getItem(k); if (!v) { v = BM.newKey(); sessionStorage.setItem(k, v); } } catch (e) { v = BM.newKey(); } return v; };
  const payKeyReset = (oid) => { try { sessionStorage.removeItem("bm_paykey_" + oid); } catch (e) { /* */ } };
  const pay = (p) => {
    let timer = null;
    return {
      title: "결제",
      async load(c) {
        clearTimeout(timer);
        const o = (await api("GET", `/api/orders/${p.id}`)).order;
        c.state.order = o;
        if (o.status !== "awaiting_payment") { c.state.payment = o.payment ? (await settle(api("GET", `/api/payments/${o.payment.id}`))).data?.payment : null; return; }
        if (o.payment && ["pending", "confirming", "unknown"].includes(o.payment.status)) {
          c.state.payment = (await api("GET", `/api/payments/${o.payment.id}`)).payment;
        } else {
          try { c.state.payment = (await api("POST", `/api/orders/${p.id}/payments`, undefined, { idempotent: true, idempotencyKey: payKey(p.id) })).payment; }
          catch (err) { if (err.code === "payment_in_progress" && err.payment) c.state.payment = err.payment; else throw err; }
        }
      },
      render(c) {
        const o = c.state.order, pm = c.state.payment;
        clearTimeout(timer);
        const head = html`<h1 class="bm-h1">결제</h1>${notice("demo", "테스트 결제예요", "실제 돈은 나가지 않고, 음식도 오지 않아요.")}
          <p class="bm-key">${o.restaurant.name} · ${itemsText(o.items)} · ${won(o.amounts.total_amount)}</p>`;
        if (o.status !== "awaiting_payment") {
          return html`<div class="bm-stack">${head}${["paid", "accepted", "cooking", "ready", "delivering", "delivered", "picked_up"].includes(o.status) ? notice("success", "결제를 마쳤어요", "가게에 주문이 전해졌어요.") : notice("warning", o.status_label, o.status_desc)}
            <a class="bm-btn bm-btn--primary bm-btn--block" href="#/order/${o.id}">주문 상태 보기</a></div>`;
        }
        if (!pm) return html`<div class="bm-stack">${head}${loading("결제를 준비하고 있어요")}</div>`;
        if (["failed", "expired", "canceled"].includes(pm.status)) {
          return html`<div class="bm-stack">${head}${notice("danger", "결제하지 못했어요. 돈은 나가지 않았어요.", PAY_MSG[pm.message_key] || "")}
            <div class="bm-actions"><button type="button" class="bm-btn bm-btn--primary bm-btn--block" data-act="retry-pay">다시 결제하기</button><a class="bm-btn bm-btn--block" href="#/order/${o.id}">주문 확인으로</a></div></div>`;
        }
        if (pm.status === "paid") return html`<div class="bm-stack">${head}${notice("success", "결제를 마쳤어요")}<a class="bm-btn bm-btn--primary bm-btn--block" href="#/order/${o.id}">주문 상태 보기</a></div>`;
        if (pm.next_action === "open_checkout" && pm.checkout) {
          return html`<div class="bm-stack">${head}
            <dl class="bm-summary"><div class="bm-summary__row"><dt>결제 방식</dt><dd>${pm.provider === "toss_test" ? "토스페이먼츠 테스트 결제창" : "밥마중 테스트 결제창"}</dd></div>
              <div class="bm-summary__row bm-summary__row--total"><dt>결제할 금액</dt><dd>${won(pm.amount)}</dd></div></dl>
            <p class="bm-sub">결제창에는 카드 번호 입력 칸이 없어요. ${pm.checkout.expires_at ? `${kstTime(pm.checkout.expires_at)}까지 결제해 주세요.` : ""}</p>
            <button type="button" class="bm-btn bm-btn--primary bm-btn--lg bm-btn--block" data-act="open-checkout">${icon("card")}테스트 결제창 열기</button>
            <a class="bm-btn bm-btn--block" href="#/order/${o.id}">나중에 하기</a></div>`;
        }
        timer = setTimeout(() => { if (c.alive()) c.reload(); }, 3000);
        return html`<div class="bm-stack">${head}${loading("결제를 확인하고 있어요")}<p class="bm-sub">창을 닫지 말고 잠시 기다려 주세요.</p></div>`;
      },
      actions: {
        "retry-pay"(el, e, c) { payKeyReset(p.id); c.state.payment = null; c.reload(); },
        async "open-checkout"(el, e, c) {
          const pm = c.state.payment, ck = pm.checkout, prm = ck.params || {};
          try { sessionStorage.setItem("bm_pay_return", location.pathname + "#/pay/" + p.id); } catch (er) { /* */ }
          if (ck.kind === "redirect") {
            const url = prm.url || prm.checkout_url || prm.redirect_url;
            location.href = url || "/mockpg/checkout?" + new URLSearchParams(Object.entries(prm).map(([k, v]) => [k, String(v)]));
          } else if (ck.kind === "sdk") {
            setBusy(el, true, "결제창을 여는 중");
            try {
              await new Promise((res, rej) => { if (window.TossPayments) return res(); const s = document.createElement("script"); s.src = "https://js.tosspayments.com/v1/payment"; s.onload = res; s.onerror = rej; document.head.appendChild(s); });
              const { clientKey, method, ...rest } = prm;
              await window.TossPayments(clientKey).requestPayment(method || "카드", rest);
            } catch (err) { setBusy(el, false); toast("결제창을 열지 못했어요. 다시 해 주세요."); }
          } else c.reload();
        },
      },
      onEvent(evs, c) { if (evs.some((e) => e.type.startsWith("payment.") || e.type.startsWith("order."))) c.reload(); },
    };
  };

  /* ───── G-09 주문 상태 ───── */
  const CANCEL_REASONS = [["changed_mind", "마음이 바뀌었어요"], ["wrong_order", "주문을 잘못했어요"], ["too_long", "너무 오래 걸려요"], ["etc", "그 밖의 이유"]];
  const order = (p) => ({
    title: "주문 상태",
    async load(c) {
      const [o, d] = await Promise.all([api("GET", `/api/orders/${p.id}`), settle(api("GET", `/api/orders/${p.id}/delivery`))]);
      c.state.order = o.order; c.state.delivery = d;
    },
    render(c) {
      const o = c.state.order;
      const bad = isEndedBad(o.status);
      const done = ["delivered", "picked_up"].includes(o.status);
      const mine = o.user && o.user.id === myId();
      const placedByMe = o.placed_by && o.placed_by.id === myId();
      const dl = c.state.delivery;
      const hist = o.history || [];
      let cancelArea = "";
      if (o.cancel_request && o.cancel_request.status === "pending") cancelArea = notice("warning", "취소 요청을 보냈어요", "가게가 확인하고 있어요. 승인되면 취소되고 환불돼요.");
      else if (o.cancel_request && o.cancel_request.status === "rejected") cancelArea = notice("", "가게가 취소 요청을 받지 않았어요", "주문은 계속 진행돼요. 문의를 남길 수 있어요.");
      if (o.is_active && !(o.cancel_request && o.cancel_request.status === "pending")) {
        if (o.cancel_mode === "direct") cancelArea = html`${cancelArea}<button type="button" class="bm-btn bm-btn--danger bm-btn--block" data-act="cancel">주문 취소</button>`;
        else if (o.cancel_mode === "request") cancelArea = html`${cancelArea}<button type="button" class="bm-btn bm-btn--danger bm-btn--block" data-act="cancel">취소 요청하기</button><p class="bm-caption">가게가 이미 주문을 받았어요. 취소하려면 가게의 확인이 필요해요.</p>`;
        else cancelArea = html`${cancelArea}<p class="bm-body">${icon("info")} 가게에서 조리를 시작해서 앱에서는 취소할 수 없어요. 문의를 남겨 주세요.</p>`;
      }
      return html`<div class="bm-stack">
        ${back("#/orders", "주문 내역")}
        <h1 class="bm-h1">주문 상태</h1>
        <div class="bm-tags">${statusBadge(o)}${o.is_test ? badge("test", "테스트 주문", "card") : ""}${o.via === "voice" ? badge("", "말로 주문", "mic") : ""}${o.ordered_by === "guardian" ? badge("role-guardian", placedByMe && !mine ? `${o.user.display_name}님 대신 주문` : "보호자가 대신 주문") : ""}</div>
        <div class="bm-status"><p class="bm-status__now ${done ? "is-arrived" : bad ? "is-cancelled" : ""}">${o.status_label}</p><p class="bm-status__desc">${o.status_desc || ""}</p></div>
        ${o.timeline_step != null || done ? steps(o) : ""}
        ${o.est_ready_at && o.is_active ? html`<p class="bm-key">${icon("clock")} ${kstTime(o.est_ready_at)}쯤 ${o.fulfillment === "pickup" ? "준비돼요" : "도착할 거예요"}${o.est_prep_minutes ? ` (조리 약 ${o.est_prep_minutes}분)` : ""}</p>` : ""}
        ${o.status === "paid" && o.accept_deadline_at ? notice("", "가게가 주문을 확인하고 있어요", `${kstTime(o.accept_deadline_at)}까지 가게가 받지 않으면 자동으로 취소되고 전액 환불돼요.`) : ""}
        ${o.status === "awaiting_approval" ? notice("warning", "보호자 승인을 기다리고 있어요", o.approval && o.approval.expires_at ? `${kstTime(o.approval.expires_at)}까지 답이 없으면 주문이 끝나요.` : "") : ""}
        ${o.status === "awaiting_payment" ? (o.payment && o.payment.next_action === "open_checkout" || !o.payment ? html`${notice("warning", "결제를 기다리고 있어요")}<a class="bm-btn bm-btn--primary bm-btn--block" href="#/pay/${o.id}">${icon("card")}결제하기</a>` : notice("warning", "결제를 기다리고 있어요", "결제하는 보호자가 결제하면 주문이 가게에 전해져요.")) : ""}
        ${o.refund_pending ? notice("", "환불을 진행하고 있어요", "테스트 결제라 실제 돈은 오가지 않아요.") : ""}
        ${o.cancel ? notice("danger", "주문이 취소됐어요", [o.cancel.reason_text, o.cancel.reason_code === "merchant_no_response" ? "가게가 시간 안에 주문을 받지 않았어요. 전액 환불돼요." : "", kst(o.cancel.at)].filter(Boolean).join(" · ")) : ""}
        ${o.delivery || (dl.ok && dl.data.delivery) ? notice("demo", "테스트 배달이에요", (dl.ok && dl.data.notice) || "실제로 배달되지 않아요.") : ""}
        ${hist.length ? html`<section class="bm-stack bm-stack--tight"><h2 class="bm-h3">진행 기록</h2><ol class="bm-timeline">${hist.map((h, i) => html`<li class="bm-timeline__item ${i === hist.length - 1 ? "is-current" : "is-done"}"><span class="bm-timeline__dot"></span><div class="bm-timeline__main"><p class="bm-timeline__title">${h.label || h.status}</p><p class="bm-timeline__meta">${kst(h.at)}${h.demo_auto ? " · 데모 자동 진행" : ""}</p></div></li>`)}</ol></section>` : ""}
        <section class="bm-stack bm-stack--tight"><h2 class="bm-h3">주문 내용</h2>
          <p class="bm-body"><a class="bm-link" href="#/store/${o.restaurant.id}">${o.restaurant.name}</a> ${o.restaurant.is_demo ? badge("demo", "데모 가게", "info") : ""}</p>
          <ul class="bm-list">${o.items.map((i) => html`<li><div class="bm-list-row"><span class="bm-list-row__main"><span class="bm-list-row__title">${i.name} ${i.quantity}개</span>${(i.options || []).length ? html`<span class="bm-list-row__sub">${i.options.map((x) => x.name).join(", ")}</span>` : ""}</span><span class="bm-list-row__trail">${won(i.line_amount)}</span></div></li>`)}</ul>
          ${amountsSummary(o.amounts, [["받는 방법", o.fulfillment === "pickup" ? "가게에서 찾아가기" : "배달"], ...(o.address_text ? [["받는 곳", o.address_text]] : []), ...(o.request_note ? [["요청", o.request_note]] : []), ["먹는 사람", o.user.display_name], ["주문 시각", kst(o.created_at)]])}</section>
        ${cancelArea}
        <div class="bm-actions">
          ${done && mine && !o.acknowledged_at ? html`<button type="button" class="bm-btn bm-btn--primary bm-btn--block" data-act="ack">${icon("check")}받았어요</button>` : ""}
          ${done && !o.review_id && (mine || placedByMe) ? html`<a class="bm-btn bm-btn--block" href="#/review/new?order=${o.id}">${icon("star")}리뷰 쓰기</a>` : ""}
          ${!o.is_active ? html`<button type="button" class="bm-btn bm-btn--block" data-act="reorder">${icon("refresh")}다시 주문</button>` : ""}
          <a class="bm-btn bm-btn--ghost bm-btn--block" href="#/inquiries/new?target=restaurant&restaurant_id=${o.restaurant.id}&order_id=${o.id}">${icon("chat")}가게에 문의</a>
        </div></div>`;
    },
    actions: {
      async cancel(el, e, c) {
        const o = c.state.order;
        const req = o.cancel_mode === "request";
        const fd = await sheet({
          title: req ? "취소를 요청할까요?" : "이 주문을 취소할까요?", alert: true,
          desc: `${itemsText(o.items)} · ${won(o.amounts.total_amount)}${req ? " — 가게가 확인하면 취소되고 환불돼요." : o.payment ? " — 결제했다면 전액 환불돼요(테스트)." : ""}`,
          body: html`<div class="bm-field"><label class="bm-label" for="cr">취소 이유</label><select class="bm-select" id="cr" name="reason_code">${CANCEL_REASONS.map(([v, l]) => html`<option value="${v}">${l}</option>`)}</select></div>
            <div class="bm-field"><label class="bm-label" for="ct">더 남길 말(골라도 돼요)</label><input class="bm-input" id="ct" name="reason_text" maxlength="200" autocomplete="off"></div>`,
          confirm: req ? "취소 요청하기" : "취소하기", cancel: "그대로 두기", danger: true,
        });
        if (!fd) return;
        setBusy(el, true, "보내는 중");
        try {
          const r = await api("POST", `/api/orders/${o.id}/cancel`, { reason_code: fd.get("reason_code"), reason_text: fd.get("reason_text") || undefined }, { idempotent: true, idempotencyKey: idemKey("cancel" + o.id) });
          idemDone("cancel" + o.id);
          toast(r.result === "cancel_requested" ? "취소 요청을 보냈어요" : "주문을 취소했어요");
          c.reload();
        } catch (err) { setBusy(el, false); if (err.code !== "network") idemDone("cancel" + o.id); await sheet({ title: "취소하지 못했어요", desc: errMsg(err), cancel: "확인" }); c.reload(); }
      },
      async ack(el, e, c) { try { c.state.order = (await api("POST", `/api/orders/${c.state.order.id}/ack`)).order; toast("확인했어요"); c.rerender(); } catch (err) { toast(errMsg(err)); } },
      reorder: (el, e, c) => doReorder(c.state.order.id, el),
    },
    onEvent(evs, c) { if (evs.some((e) => (e.payload && e.payload.order_id === p.id) || e.type.startsWith("order.") || e.type.startsWith("payment.") || e.type.startsWith("approval."))) c.reload(); },
  });

  /* ───── G-10 주문 내역 ───── */
  const orders = (p, query) => ({
    title: "주문 내역",
    async load(c) {
      c.state.tab = query.get("tab") || "active";
      c.state.member = query.get("for") || "";
      const qp = c.state.member ? { for_user_id: c.state.member } : {};
      const u = (o) => { const s = new URLSearchParams(o); return [...s].length ? "?" + s : ""; };
      if (c.state.tab === "active") { c.state.items = (await api("GET", "/api/orders/active" + u(qp))).orders || []; c.state.has_more = false; }
      else { const r = await api("GET", "/api/orders" + u({ ...qp, limit: 20 })); c.state.items = r.orders || []; c.state.has_more = r.has_more; }
      if (S.extraOrdersLoad) await S.extraOrdersLoad(c);
    },
    render(c) {
      const t = c.state.tab;
      const base = c.state.member ? `&for=${c.state.member}` : "";
      return html`<div class="bm-stack">
        <h1 class="bm-h1">주문 내역</h1>
        ${S.ordersFilter ? S.ordersFilter(c) : ""}
        <div class="bm-tabs" role="tablist"><a class="bm-tab" role="tab" href="#/orders?tab=active${base}" aria-selected="${t === "active"}">진행 중</a><a class="bm-tab" role="tab" href="#/orders?tab=past${base}" aria-selected="${t === "past"}">지난 주문</a></div>
        ${c.state.items.length ? html`<ul class="bm-list">${c.state.items.map(orderRow)}</ul>${c.state.has_more ? html`<button type="button" class="bm-btn bm-btn--block" data-act="more">더 보기</button>` : ""}<p class="bm-caption">금액은 테스트 결제 기준이에요.</p>`
          : t === "active" ? empty("진행 중인 주문이 없어요", "", { label: "지난 주문 보기", href: `#/orders?tab=past${base}` }) : empty("아직 주문한 적이 없어요", "가까운 가게에서 먹고 싶은 메뉴를 골라 보세요.", { label: "가게 둘러보기", href: "#/list" })}
      </div>`;
    },
    actions: {
      reorder: (el) => doReorder(el.dataset.id, el),
      async more(el, e, c) {
        const last = c.state.items[c.state.items.length - 1];
        const s = new URLSearchParams({ limit: 20, before: last.id }); if (c.state.member) s.set("for_user_id", c.state.member);
        try { const r = await api("GET", "/api/orders?" + s); c.state.items.push(...(r.orders || [])); c.state.has_more = r.has_more; c.rerender(); } catch (err) { toast(errMsg(err)); }
      },
    },
    onEvent(evs, c) { if (evs.some((e) => e.type.startsWith("order."))) c.reload(); },
  });

  /* ───── G-11 찜 ───── */
  const favorites = () => ({
    title: "찜한 가게",
    async load(c) { c.state.items = (await api("GET", "/api/favorites")).restaurants || []; },
    render(c) {
      return html`<div class="bm-stack"><h1 class="bm-h1">찜한 가게</h1>
        ${c.state.items.length ? html`<div class="bm-grid">${c.state.items.map((r) => html`<div class="bm-stack bm-stack--tight">${storeCard(r)}<button type="button" class="bm-btn bm-btn--sm" data-act="unfav" data-id="${r.id}">${icon("heart")}찜 빼기</button></div>`)}</div>`
          : empty("찜한 가게가 없어요", "가게 화면의 하트를 누르면 여기에 모여요.", { label: "가게 둘러보기", href: "#/list" })}</div>`;
    },
    actions: { async unfav(el, e, c) { try { await api("DELETE", `/api/favorites/restaurants/${el.dataset.id}`); toast("찜을 뺐어요"); c.reload(); } catch (err) { toast(errMsg(err)); } } },
  });

  /* ───── G-12 리뷰 쓰기 ───── */
  const reviewNew = (p, query) => ({
    title: "리뷰 쓰기",
    async load(c) { c.state.order = (await api("GET", `/api/orders/${query.get("order")}`)).order; },
    render(c) {
      const o = c.state.order;
      return html`<div class="bm-stack">${back(`#/order/${o.id}`, "주문으로")}<h1 class="bm-h1">리뷰 쓰기</h1>
        <p class="bm-key">${o.restaurant.name} · ${itemsText(o.items)}</p>
        ${o.restaurant.is_demo ? notice("demo", "데모 가게 리뷰예요", "데모 가게에 쓴 리뷰는 '데모 리뷰'로 표시돼요.") : ""}
        <form class="bm-stack" data-form="review" novalidate>${ratingField(null)}
          <div class="bm-field"><label class="bm-label" for="rv-body">내용(골라도 돼요)</label><textarea class="bm-textarea" id="rv-body" name="body" maxlength="1000" placeholder="맛, 양, 포장은 어땠나요?"></textarea></div>
          <button type="submit" class="bm-btn bm-btn--primary bm-btn--block">올리기</button></form></div>`;
    },
    forms: {
      async review(f, e, c) {
        const rv = (new FormData(f)).get("rating");
        if (rv == null) { showFieldErrors(f, { rating: "별점을 골라 주세요(0점도 고를 수 있어요)." }); return; }
        const rating = Number(rv);
        const b = f.querySelector("[type=submit]"); setBusy(b, true, "올리는 중");
        try { await api("POST", `/api/orders/${c.state.order.id}/review`, { rating, body: f.body.value.trim() || undefined }); toast("리뷰를 올렸어요"); go(`#/store/${c.state.order.restaurant.id}?tab=reviews`); }
        catch (err) { setBusy(b, false); if (err.fields) showFieldErrors(f, err.fields); else await sheet({ title: "올리지 못했어요", desc: errMsg(err), cancel: "확인" }); }
      },
    },
  });

  /* ───── 받는 곳(주소) ───── */
  const addresses = () => ({
    title: "받는 곳",
    async load(c) { c.state.items = (await api("GET", "/api/addresses" + q())).addresses || []; },
    render(c) {
      return html`<div class="bm-stack">${back("#/my", "내 정보")}<h1 class="bm-h1">받는 곳 관리</h1>${proxyNote()}
        ${c.state.items.length ? html`<ul class="bm-list">${c.state.items.map((a) => html`<li><div class="bm-list-row bm-list-row--top"><span class="bm-list-row__lead">${icon("pin")}</span><span class="bm-list-row__main">
          <span class="bm-list-row__title">${a.label || "받는 곳"} ${a.is_default ? badge("brand", "기본") : ""}</span>
          <span class="bm-body">${[a.sigungu, a.dong, a.detail].filter(Boolean).join(" ")}</span>${a.entrance_note ? html`<span class="bm-list-row__sub">${a.entrance_note}</span>` : ""}
          <span>${a.in_service_area ? badge("success", "배달할 수 있는 곳", "check-circle") : badge("warning", "서비스 준비 지역", "alert")}${a.is_demo ? badge("demo", "데모 주소") : ""}</span>
          <span class="bm-row bm-row--tight">${!a.is_default ? html`<button type="button" class="bm-btn bm-btn--sm" data-act="def" data-id="${a.id}">기본으로</button>` : ""}<a class="bm-btn bm-btn--sm" href="#/addresses/${a.id}/edit">${icon("edit")}고치기</a><button type="button" class="bm-btn bm-btn--sm bm-btn--danger" data-act="del" data-id="${a.id}">${icon("trash")}지우기</button></span>
        </span></div></li>`)}</ul>` : empty("받는 곳이 없어요", "주소를 넣으면 배달할 수 있는 곳인지 바로 알려 드려요.")}
        <a class="bm-btn bm-btn--primary bm-btn--block" href="#/addresses/new">${icon("plus")}받는 곳 추가</a></div>`;
    },
    actions: {
      async def(el, e, c) { try { await api("POST", `/api/addresses/${el.dataset.id}/default`); toast("기본 받는 곳으로 정했어요"); c.reload(); } catch (err) { toast(errMsg(err)); } },
      async del(el, e, c) {
        if (!(await sheet({ title: "이 받는 곳을 지울까요?", confirm: "지우기", danger: true, alert: true }))) return;
        try { await api("DELETE", `/api/addresses/${el.dataset.id}`); toast("지웠어요"); c.reload(); } catch (err) { toast(errMsg(err)); }
      },
    },
  });
  const addressForm = (p, query) => ({
    title: p.id ? "받는 곳 고치기" : "받는 곳 추가",
    async load(c) {
      const [areas, list] = await Promise.all([api("GET", "/api/service-areas"), p.id ? api("GET", "/api/addresses" + q()) : Promise.resolve(null)]);
      c.state.areas = areas.areas || []; c.state.areaNotice = areas.notice;
      c.state.a = p.id ? (list.addresses || []).find((x) => String(x.id) === String(p.id)) : null;
      if (p.id && !c.state.a) throw Object.assign(new Error("찾을 수 없어요"), { status: 404 });
    },
    render(c) {
      const a = c.state.a || {};
      const curKey = a.dong ? `${a.sigungu}|${a.dong}` : "";
      const inList = c.state.areas.some((x) => `${x.sigungu}|${x.dong}` === curKey);
      return html`<div class="bm-stack">${back(query.get("return") === "checkout" ? "#/checkout" : "#/addresses")}<h1 class="bm-h1">${p.id ? "받는 곳 고치기" : "받는 곳 추가"}</h1>${proxyNote()}
        ${notice("demo", "시연용이에요", "실제 주소를 넣지 마세요. 동을 고르고 상세 주소를 적으면 돼요(지도·위치 정보는 쓰지 않아요).")}
        <form class="bm-stack" data-form="addr" novalidate>
          <div class="bm-field"><label class="bm-label" for="ad-area">동 고르기</label><select class="bm-select" id="ad-area" name="area" data-change="area">
            <option value="">고르기</option>${c.state.areas.map((x) => html`<option value="${x.sigungu}|${x.dong}" ${curKey === `${x.sigungu}|${x.dong}` ? raw("selected") : ""}>${x.sigungu} ${x.dong}</option>`)}
            <option value="other" ${curKey && !inList ? raw("selected") : ""}>목록에 없는 동(직접 쓰기)</option></select>
            <p class="bm-hint" id="ad-area-hint" role="status">${curKey ? (inList ? "배달할 수 있는 곳이에요." : "아직 배달하지 않는 곳이에요(서비스 준비 지역).") : c.state.areaNotice || "서비스 지역: 목록의 동"}</p></div>
          <div class="bm-row" id="ad-other" ${curKey && !inList ? "" : raw("hidden")}>
            <div class="bm-field bm-grow"><label class="bm-label" for="ad-sg">구</label><input class="bm-input" id="ad-sg" name="sigungu" value="${!inList ? a.sigungu || "" : ""}" autocomplete="off"></div>
            <div class="bm-field bm-grow"><label class="bm-label" for="ad-dong">동</label><input class="bm-input" id="ad-dong" name="dong" value="${!inList ? a.dong || "" : ""}" autocomplete="off"></div></div>
          <div class="bm-field"><label class="bm-label" for="ad-detail">상세 주소</label><input class="bm-input" id="ad-detail" name="detail" value="${a.detail || ""}" placeholder="예: 시연로 1, 101동 202호" autocomplete="off" required><p class="bm-hint">동·호수까지 적어 주세요.</p></div>
          <div class="bm-field"><label class="bm-label" for="ad-label">이름(골라도 돼요)</label><input class="bm-input" id="ad-label" name="label" value="${a.label || ""}" placeholder="예: 집, 회사" autocomplete="off"></div>
          <div class="bm-field"><label class="bm-label" for="ad-ent">들어가는 법(골라도 돼요)</label><input class="bm-input" id="ad-ent" name="entrance_note" value="${a.entrance_note || ""}" placeholder="예: 공동현관 호출" autocomplete="off"></div>
          <label class="bm-check"><input type="checkbox" name="is_default" ${a.is_default || !p.id ? raw("checked") : ""}><span class="bm-check__box"></span><span>기본 받는 곳으로 쓰기</span></label>
          <button type="submit" class="bm-btn bm-btn--primary bm-btn--block">저장하기</button></form></div>`;
    },
    changes: {
      area(el, e, c) {
        const other = el.value === "other";
        $("#ad-other").hidden = !other;
        $("#ad-area-hint").textContent = !el.value ? "동을 골라 주세요." : other ? "목록에 없는 동은 아직 배달하지 않아요(서비스 준비 지역). 저장은 돼요." : "배달할 수 있는 곳이에요.";
      },
    },
    forms: {
      async addr(f, e, c) {
        const fd = new FormData(f);
        let sigungu = "", dong = "";
        if (fd.get("area") === "other") { sigungu = (fd.get("sigungu") || "").trim(); dong = (fd.get("dong") || "").trim(); }
        else if (fd.get("area")) [sigungu, dong] = fd.get("area").split("|");
        const errs = {};
        if (!fd.get("area")) errs.area = "동을 골라 주세요.";
        else if (fd.get("area") === "other" && (!sigungu || !dong)) errs.dong = "구와 동을 적어 주세요.";
        if (!(fd.get("detail") || "").trim()) errs.detail = "상세 주소를 적어 주세요.";
        if (Object.keys(errs).length) { showFieldErrors(f, errs); return; }
        clearFieldErrors(f);
        const body = { sigungu, dong, detail: fd.get("detail").trim(), label: fd.get("label").trim() || undefined, entrance_note: fd.get("entrance_note").trim() || undefined, is_default: !!fd.get("is_default") };
        const b = f.querySelector("[type=submit]"); setBusy(b, true, "저장하는 중");
        try {
          const r = p.id ? await api("PATCH", `/api/addresses/${p.id}`, body) : await api("POST", "/api/addresses", withFor(body));
          const a = r.address;
          await sheet({ title: a && a.in_service_area === false ? "저장했어요. 아직 배달하지 않는 곳이에요" : "저장했어요. 배달할 수 있는 곳이에요", desc: r.message || (a && a.in_service_area === false ? "서비스 준비 지역이에요. 가게에서 찾아가기는 할 수 있어요." : ""), cancel: "확인" });
          if (query.get("return") === "checkout" && a) { await settle(api("PUT", "/api/cart", withFor({ address_id: a.id }))); go("#/checkout"); }
          else go("#/addresses");
        } catch (err) { setBusy(b, false); if (err.fields) showFieldErrors(f, err.fields); else toast(errMsg(err)); }
      },
    },
  });

  /* ───── 쿠폰 ───── */
  const coupons = () => ({
    title: "쿠폰",
    async load(c) { c.state.items = (await api("GET", "/api/coupons")).coupons || []; },
    render(c) {
      const kind = (cp) => (cp.kind === "percent" ? `${cp.value}% 할인${cp.max_discount ? `(최대 ${won(cp.max_discount)})` : ""}` : cp.kind === "delivery_fee" ? "배달비 할인" : `${won(cp.value)} 할인`);
      return html`<div class="bm-stack">${back("#/my", "내 정보")}<h1 class="bm-h1">쿠폰</h1>
        <form class="bm-row bm-row--nowrap" data-form="redeem" novalidate><div class="bm-field bm-grow"><label class="bm-label" for="cp-code">쿠폰 번호</label><input class="bm-input" id="cp-code" name="code" autocomplete="off"></div><button type="submit" class="bm-btn bm-btn--primary bm-self-end">넣기</button></form>
        ${c.state.items.length ? html`<ul class="bm-list">${c.state.items.map((cp) => html`<li><div class="bm-list-row"><span class="bm-list-row__lead">${icon("coupon")}</span><span class="bm-list-row__main"><span class="bm-list-row__title">${cp.name} ${cp.is_demo ? badge("demo", "데모 쿠폰") : ""}</span>
          <span class="bm-list-row__sub">${kind(cp)} · ${won(cp.min_order_amount)} 이상 주문${cp.ends_at ? " · " + kstDay(cp.ends_at) + "까지" : ""}</span></span><span class="bm-list-row__trail">${badge(cp.status === "available" ? "success" : "", { available: "쓸 수 있어요", used: "썼어요", expired: "기간 끝" }[cp.status] || cp.status)}</span></div></li>`)}</ul>`
          : empty("쿠폰이 없어요", "쿠폰 번호가 있으면 위에 넣어 주세요.")}
        <p class="bm-caption">광고성 쿠폰 알림은 보내지 않아요.</p></div>`;
    },
    forms: {
      async redeem(f, e, c) {
        const code = f.code.value.trim(); if (!code) { showFieldErrors(f, { code: "쿠폰 번호를 적어 주세요." }); return; }
        try { await api("POST", "/api/coupons/redeem", { code }); toast("쿠폰을 받았어요"); c.reload(); } catch (err) { showFieldErrors(f, { code: errMsg(err) }); }
      },
    },
  });

  /* ───── G-14 문의 ───── */
  const INQ_CAT = [["order", "주문"], ["payment", "결제"], ["refund", "환불"], ["account", "계정"], ["etc", "그 밖의 것"]];
  const INQ_ST = { open: ["warning", "답변 기다림"], answered: ["success", "답변 완료"], closed: ["", "끝난 문의"] };
  const inquiries = () => ({
    title: "문의하기",
    async load(c) { const r = await api("GET", "/api/inquiries?limit=30"); c.state.items = r.inquiries || []; c.state.has_more = r.has_more; },
    render(c) {
      return html`<div class="bm-stack">${back("#/my", "내 정보")}<h1 class="bm-h1">문의하기</h1>
        <a class="bm-btn bm-btn--primary bm-btn--block" href="#/inquiries/new">${icon("plus")}새 문의 쓰기</a>
        ${c.state.items.length ? html`<ul class="bm-list">${c.state.items.map((i) => html`<li><a class="bm-list-row" href="#/inquiry/${i.id}"><span class="bm-list-row__main"><span class="bm-list-row__title">${i.title}</span><span class="bm-list-row__sub">${i.target === "restaurant" ? "가게 문의" : "밥마중 문의"} · ${kstDay(i.updated_at || i.created_at)}</span></span><span class="bm-list-row__trail">${badge(...(INQ_ST[i.status] || ["", i.status]))}</span>${icon("chevron-right", "bm-list-row__chev")}</a></li>`)}</ul>`
          : empty("보낸 문의가 없어요")}</div>`;
    },
  });
  const inquiryNew = (p, query) => ({
    title: "새 문의",
    render() {
      const toStore = query.get("target") === "restaurant";
      return html`<div class="bm-stack">${back("#/inquiries", "문의 목록")}<h1 class="bm-h1">새 문의</h1>
        <form class="bm-stack" data-form="inq" novalidate>
          <fieldset class="bm-fieldset bm-stack bm-stack--tight" data-field="target"><legend class="bm-label">누구에게</legend>
            <label class="bm-check"><input type="radio" name="target" value="platform" ${!toStore ? raw("checked") : ""}><span class="bm-check__box"></span><span>밥마중(운영자)</span></label>
            ${query.get("restaurant_id") ? html`<label class="bm-check"><input type="radio" name="target" value="restaurant" ${toStore ? raw("checked") : ""}><span class="bm-check__box"></span><span>이 주문의 가게</span></label>` : ""}</fieldset>
          <div class="bm-field"><label class="bm-label" for="iq-cat">종류</label><select class="bm-select" id="iq-cat" name="category">${INQ_CAT.map(([v, l]) => html`<option value="${v}" ${query.get("order_id") && v === "order" ? raw("selected") : ""}>${l}</option>`)}</select></div>
          <div class="bm-field"><label class="bm-label" for="iq-t">제목</label><input class="bm-input" id="iq-t" name="title" maxlength="100" autocomplete="off"></div>
          <div class="bm-field"><label class="bm-label" for="iq-b">내용</label><textarea class="bm-textarea" id="iq-b" name="body" maxlength="2000"></textarea></div>
          ${query.get("order_id") ? html`<p class="bm-sub">주문 ${query.get("order_id")} 에 대한 문의로 보내요.</p>` : ""}
          <button type="submit" class="bm-btn bm-btn--primary bm-btn--block">보내기</button></form></div>`;
    },
    forms: {
      async inq(f) {
        const fd = new FormData(f); const errs = {};
        if (!fd.get("title").trim()) errs.title = "제목을 적어 주세요."; if (!fd.get("body").trim()) errs.body = "내용을 적어 주세요.";
        if (Object.keys(errs).length) { showFieldErrors(f, errs); return; }
        const body = { target: fd.get("target"), category: fd.get("category"), title: fd.get("title").trim(), body: fd.get("body").trim() };
        if (query.get("order_id")) body.order_id = query.get("order_id");
        if (body.target === "restaurant" && query.get("restaurant_id")) body.restaurant_id = Number(query.get("restaurant_id"));
        const b = f.querySelector("[type=submit]"); setBusy(b, true, "보내는 중");
        try { const r = await api("POST", "/api/inquiries", body); toast("문의를 보냈어요"); go(`#/inquiry/${r.inquiry.id}`); }
        catch (err) { setBusy(b, false); if (err.fields) showFieldErrors(f, err.fields); else toast(errMsg(err)); }
      },
    },
  });
  const inquiry = (p) => ({
    title: "문의",
    async load(c) { c.state.i = (await api("GET", `/api/inquiries/${p.id}`)).inquiry; },
    render(c) {
      const i = c.state.i;
      return html`<div class="bm-stack">${back("#/inquiries", "문의 목록")}<h1 class="bm-h1">${i.title}</h1><div class="bm-tags">${badge(...(INQ_ST[i.status] || ["", i.status]))}${badge("", i.target === "restaurant" ? "가게 문의" : "밥마중 문의")}</div>
        <ol class="bm-stack bm-chat">${(i.messages || []).map((m) => html`<li class="bm-chat__msg ${m.mine ? "is-mine" : ""}"><p class="bm-caption">${m.mine ? "나" : { merchant: "가게", admin: "밥마중" }[m.author_role] || m.author_role} · ${kst(m.created_at)}</p><p class="bm-body">${m.body}</p></li>`)}</ol>
        ${i.status !== "closed" ? html`<form class="bm-stack" data-form="msg" novalidate><div class="bm-field"><label class="bm-label" for="im">더 남기기</label><textarea class="bm-textarea" id="im" name="body" maxlength="2000"></textarea></div><button type="submit" class="bm-btn bm-btn--primary">보내기</button></form>` : html`<p class="bm-sub">끝난 문의예요. 새 문의를 써 주세요.</p>`}</div>`;
    },
    forms: {
      async msg(f, e, c) {
        const body = f.body.value.trim(); if (!body) { showFieldErrors(f, { body: "내용을 적어 주세요." }); return; }
        try { c.state.i = (await api("POST", `/api/inquiries/${p.id}/messages`, { body })).inquiry; c.rerender(); } catch (err) { showFieldErrors(f, { body: errMsg(err) }); }
      },
    },
  });

  /* ───── X-05 알림함 ───── */
  const notifications = () => ({
    title: "알림",
    async load(c) { const r = await api("GET", "/api/notifications?limit=30"); c.state.items = r.notifications || []; c.state.unread = r.unread_count; },
    render(c) {
      return html`<div class="bm-stack"><div class="bm-section-head"><h1 class="bm-h1">알림</h1>${c.state.unread ? html`<button type="button" class="bm-btn bm-btn--sm" data-act="readall">모두 읽음으로</button>` : ""}</div>
        ${c.state.items.length ? html`<ul class="bm-list">${c.state.items.map((n) => html`<li><a class="bm-list-row ${n.read ? "" : "is-unread"}" href="${notifHref(n)}" data-act="open" data-id="${n.id}"><span class="bm-list-row__lead">${icon(n.type.startsWith("order") ? "orders" : n.type.startsWith("approval") ? "hourglass" : n.type.startsWith("help") ? "help-hand" : "bell")}</span>
          <span class="bm-list-row__main"><span class="bm-list-row__title">${n.title || n.type}</span>${n.body ? html`<span class="bm-list-row__sub">${n.body}</span>` : ""}<span class="bm-list-row__sub">${n.read ? "" : "새 알림 · "}${kst(n.created_at)}</span></span>${icon("chevron-right", "bm-list-row__chev")}</a></li>`)}</ul>
          ${c.state.items.length >= 30 ? html`<button type="button" class="bm-btn bm-btn--block" data-act="more">더 보기</button>` : ""}` : empty("아직 알림이 없어요")}
        <p class="bm-caption">알림은 이 앱 안에서만 보여요(문자·푸시는 보내지 않아요). 광고 알림은 없어요.</p></div>`;
    },
    actions: {
      async open(el, e, c) {
        const id = el.dataset.id, href = el.getAttribute("href");
        try { await api("POST", `/api/notifications/${id}/read`); } catch (err) { /* 읽음 표시는 실패해도 이동 */ }
        if (S.chrome) S.chrome();
        if (href && href !== "#") go(href); else c.reload();
      },
      async readall(el, e, c) { try { await api("POST", "/api/notifications/read-all"); if (S.chrome) S.chrome(); c.reload(); } catch (err) { toast(errMsg(err)); } },
      async more(el, e, c) { const last = c.state.items[c.state.items.length - 1]; try { const r = await api("GET", `/api/notifications?limit=30&before=${last.id}`); c.state.items.push(...(r.notifications || [])); c.rerender(); } catch (err) { toast(errMsg(err)); } },
    },
    onEvent(evs, c) { c.reload(); },
  });
  function notifHref(n) {
    const pl = n.payload || {};
    if (S.notifHref) { const h = S.notifHref(n); if (h) return h; }
    if (pl.order_id) return `#/order/${pl.order_id}`;
    return "#";
  }

  /* ───── G-13 내 정보 ───── */
  const my = () => ({
    title: "내 정보",
    async load(c) {
      const [me, links, payc] = await Promise.all([api("GET", "/api/me"), S.role === "general" ? settle(api("GET", "/api/me/family-links")) : Promise.resolve(null), settle(api("GET", "/api/payments/config"))]);
      c.state.me = me; c.state.links = links; c.state.payc = payc;
    },
    render(c) {
      const m = c.state.me, u = m.user;
      const row = (href, ic, title, sub) => html`<li><a class="bm-list-row" href="${href}"><span class="bm-list-row__lead">${icon(ic)}</span><span class="bm-list-row__main"><span class="bm-list-row__title">${title}</span>${sub ? html`<span class="bm-list-row__sub">${sub}</span>` : ""}</span>${icon("chevron-right", "bm-list-row__chev")}</a></li>`;
      const links = c.state.links && c.state.links.ok ? c.state.links.data.links || [] : [];
      const pc = c.state.payc.ok ? c.state.payc.data : null;
      return html`<div class="bm-stack bm-stack--loose">
        <h1 class="bm-h1">내 정보</h1>
        <div class="bm-card bm-row"><span class="bm-avatar bm-avatar--lg" aria-hidden="true">${(u.display_name || "?").slice(0, 1)}</span><div class="bm-stack bm-stack--tight bm-grow">
          <p class="bm-h2">${u.display_name}</p><p class="bm-sub">${u.login_id ? "아이디 " + u.login_id + " · " : ""}${{ general: "일반 사용자", guardian: "보호자" }[u.role] || u.role}${u.is_demo ? " · 데모 계정" : ""}</p>
          <p class="bm-caption">로그인 유지: ${kst(m.session && m.session.expires_at)}까지</p></div>
          <button type="button" class="bm-btn bm-btn--sm" data-act="rename">${icon("edit")}이름 바꾸기</button></div>
        ${links.length ? html`<section class="bm-stack bm-stack--tight"><h2 class="bm-h3">가족 연결</h2>${links.map((l) => notice("", `${l.guardians.map((g) => g.display_name).join(", ")}님과 연결돼 있어요`, l.monitoring_notice ? "보호자가 주문 내역을 볼 수 있어요." : l.status))}</section>` : ""}
        <ul class="bm-list">
          ${row("#/addresses", "pin", "받는 곳 관리")}
          ${row("#/coupons", "coupon", "쿠폰")}
          <li><div class="bm-list-row"><span class="bm-list-row__lead">${icon("card")}</span><span class="bm-list-row__main"><span class="bm-list-row__title">결제 수단 ${testPayBadge()}</span><span class="bm-list-row__sub">${pc ? (pc.provider === "toss_test" ? "토스페이먼츠 테스트 환경" : "밥마중 모의 결제") + " — 카드 번호는 저장하지 않아요" : "테스트 결제만 돼요"}</span></span></div></li>
          ${row("#/notifications", "bell", "알림함")}
          ${row("#/settings", "text-size", "화면 설정", "글자·버튼 크기")}
          ${row("#/inquiries", "chat", "문의하기")}
          ${row("#/sessions", "lock", "로그인한 기기")}
          ${u.login_id ? row("#/password", "shield", "비밀번호 바꾸기") : ""}
          ${row("#/privacy", "eye", "개인정보", "동의·열람 기록·내보내기·탈퇴")}
          ${row("#/legal", "text-size", "약관·개인정보 처리방침")}
          ${row("#/credits", "image", "사진 출처")}
        </ul>
        <div class="bm-actions"><button type="button" class="bm-btn bm-btn--block" data-act="logout">${icon("logout")}로그아웃</button><a class="bm-btn bm-btn--ghost bm-btn--block" href="/?stay=1">다른 역할로 시작하기</a></div>
      </div>`;
    },
    actions: {
      async rename(el, e, c) {
        const fd = await sheet({ title: "이름 바꾸기", body: html`<div class="bm-field"><label class="bm-label" for="rn">부를 이름</label><input class="bm-input" id="rn" name="display_name" value="${c.state.me.user.display_name}" maxlength="20" autocomplete="off"></div>`, confirm: "바꾸기", validate: (f) => (!f.get("display_name").trim() ? "이름을 적어 주세요." : "") });
        if (!fd) return;
        try { await api("PATCH", "/api/me", { display_name: fd.get("display_name").trim() }); toast("이름을 바꿨어요"); c.reload(); if (S.chrome) S.chrome(); } catch (err) { toast(errMsg(err)); }
      },
      async logout() {
        if (!(await sheet({ title: "로그아웃할까요?", confirm: "로그아웃" }))) return;
        try { await api("POST", "/api/auth/logout"); } catch (err) { /* 그래도 처음으로 */ }
        location.href = "/?stay=1";
      },
    },
  });

  /* ───── 화면 설정(본인) ───── */
  const settings = () => ({
    title: "화면 설정",
    async load(c) { const [o, s] = await Promise.all([api("GET", "/api/ui-settings/options"), api("GET", "/api/ui-settings")]); c.state.opt = o.options; c.state.ui = s.ui_settings; },
    render(c) { return html`<div class="bm-stack">${back("#/my", "내 정보")}<h1 class="bm-h1">화면 설정</h1>${uiSettingsForm(c.state.opt, c.state.ui)}<p class="bm-caption">바꾸면 바로 저장돼요. 다른 기기에서도 같은 설정이 쓰여요.</p></div>`; },
    actions: {
      async seg(el, e, c) {
        const k = el.dataset.k; let v = el.dataset.v; v = v === "true" ? true : v === "false" ? false : Number(v);
        try { c.state.ui = (await api("PUT", "/api/ui-settings", { [k]: v })).ui_settings; applyUi(c.state.ui); c.rerender(); toast("저장했어요"); } catch (err) { toast("저장하지 못했어요. 다시 눌러 주세요."); }
      },
    },
  });

  /* ───── 로그인 기기·비밀번호 ───── */
  const sessions = () => ({
    title: "로그인한 기기",
    async load(c) { c.state.items = (await api("GET", "/api/auth/sessions")).sessions || []; },
    render(c) {
      return html`<div class="bm-stack">${back("#/my", "내 정보")}<h1 class="bm-h1">로그인한 기기</h1>
        <ul class="bm-list">${c.state.items.map((s) => html`<li><div class="bm-list-row"><span class="bm-list-row__lead">${icon("lock")}</span><span class="bm-list-row__main"><span class="bm-list-row__title">${s.device_label || "기기"} ${s.current ? badge("brand", "지금 이 기기") : ""}</span><span class="bm-list-row__sub">마지막 사용 ${kst(s.last_seen_at)} · ${kst(s.expires_at)}까지</span></span>
          <span class="bm-list-row__trail">${!s.current ? html`<button type="button" class="bm-btn bm-btn--sm" data-act="out" data-id="${s.id}">로그아웃</button>` : ""}</span></div></li>`)}</ul>
        <button type="button" class="bm-btn bm-btn--danger bm-btn--block" data-act="all">모든 기기에서 로그아웃</button></div>`;
    },
    actions: {
      async out(el, e, c) { try { await api("DELETE", `/api/auth/sessions/${el.dataset.id}`); toast("그 기기를 로그아웃했어요"); c.reload(); } catch (err) { toast(errMsg(err)); } },
      async all() {
        if (!(await sheet({ title: "모든 기기에서 로그아웃할까요?", desc: "이 기기도 로그아웃돼요.", confirm: "모두 로그아웃", danger: true }))) return;
        try { await api("POST", "/api/auth/logout-all"); } catch (err) { /* */ } location.href = "/?stay=1";
      },
    },
  });
  const password = () => ({
    title: "비밀번호 바꾸기",
    render() {
      return html`<div class="bm-stack">${back("#/my", "내 정보")}<h1 class="bm-h1">비밀번호 바꾸기</h1>
        <form class="bm-stack" data-form="pw" novalidate>
          <div class="bm-field"><label class="bm-label" for="pw-c">지금 비밀번호</label><input class="bm-input" id="pw-c" name="current_password" type="password" autocomplete="current-password"></div>
          <div class="bm-field"><label class="bm-label" for="pw-n">새 비밀번호</label><input class="bm-input" id="pw-n" name="new_password" type="password" autocomplete="new-password"><p class="bm-hint">8자 이상, 아이디와 다르게 적어 주세요.</p></div>
          <div class="bm-field"><label class="bm-label" for="pw-n2">새 비밀번호 한 번 더</label><input class="bm-input" id="pw-n2" name="new_password2" type="password" autocomplete="new-password"></div>
          <button type="submit" class="bm-btn bm-btn--primary bm-btn--block">바꾸기</button></form></div>`;
    },
    forms: {
      async pw(f) {
        const fd = new FormData(f);
        if (fd.get("new_password") !== fd.get("new_password2")) { showFieldErrors(f, { new_password2: "새 비밀번호가 서로 달라요." }); return; }
        const b = f.querySelector("[type=submit]"); setBusy(b, true, "바꾸는 중");
        try {
          const r = await api("POST", "/api/auth/password", { current_password: fd.get("current_password"), new_password: fd.get("new_password") });
          await sheet({ title: "비밀번호를 바꿨어요", desc: r.revoked_other_sessions ? `다른 기기 ${r.revoked_other_sessions}대는 로그아웃됐어요.` : "", cancel: "확인" }); go("#/my");
        } catch (err) {
          setBusy(b, false);
          if (err.code === "wrong_password") showFieldErrors(f, { current_password: err.message || "지금 비밀번호가 맞지 않아요." });
          else if (err.code === "invalid_password") showFieldErrors(f, { new_password: err.message });
          else toast(errMsg(err));
        }
      },
    },
  });

  /* ───── 개인정보(17절) ───── */
  const CONSENT = { terms: "이용약관", privacy: "개인정보 처리", health_info: "건강·알레르기 정보", voice_llm: "음성 대화를 AI 로 보내기", stored_method: "등록한 테스트 결제수단으로 결제", child_guardian: "아동 보호자 동의" };
  const privacy = () => ({
    title: "개인정보",
    async load(c) {
      const [cons, log, reqs] = await Promise.all([settle(api("GET", "/api/consents")), settle(api("GET", "/api/privacy/access-log?limit=20")), settle(api("GET", "/api/privacy/requests"))]);
      Object.assign(c.state, { cons, log, reqs });
    },
    render(c) {
      const { cons, log, reqs } = c.state;
      return html`<div class="bm-stack bm-stack--loose">${back("#/my", "내 정보")}<h1 class="bm-h1">개인정보</h1>
        ${sec("동의한 것", cons.ok ? html`<ul class="bm-list">${(cons.data.consents || []).map((k) => html`<li><div class="bm-list-row"><span class="bm-list-row__main"><span class="bm-list-row__title">${CONSENT[k.kind] || k.kind}</span><span class="bm-list-row__sub">${k.withdrawn_at ? "철회함 " + kst(k.withdrawn_at) : "동의함 " + kst(k.created_at)}${k.given_by === "guardian" ? " · 보호자가 동의" : ""} · 문서 ${k.version}</span></span>
            <span class="bm-list-row__trail">${!k.withdrawn_at && (cons.data.optional || []).includes(k.kind) ? html`<button type="button" class="bm-btn bm-btn--sm" data-act="withdraw" data-kind="${k.kind}">철회</button>` : ""}</span></div></li>`)}</ul>
          ${(cons.data.optional || []).filter((k) => !(cons.data.consents || []).some((x) => x.kind === k && !x.withdrawn_at)).map((k) => html`<button type="button" class="bm-btn bm-btn--sm" data-act="grant" data-kind="${k}">${CONSENT[k] || k} 동의하기</button>`)}` : inlineError(cons.err, "retry"))}
        ${sec("누가 내 정보를 봤는지", log.ok ? ((log.data.entries || []).length ? html`<ul class="bm-list">${log.data.entries.map((x) => html`<li><div class="bm-list-row"><span class="bm-list-row__main"><span class="bm-list-row__title">${x.actor_name} (${x.actor_role}) · ${x.action}</span><span class="bm-list-row__sub">${x.scope} · ${x.resource || ""} · ${kst(x.created_at)}</span></span></div></li>`)}</ul>` : html`<p class="bm-sub">아직 기록이 없어요.</p>`) : inlineError(log.err, "retry"))}
        ${sec("내 정보 내려받기", html`<p class="bm-sub">내 주문·주소·동의·열람 기록을 파일(JSON)로 받아요.</p><p><button type="button" class="bm-btn" data-act="export">${icon("arrow-right")}내려받기</button></p>`)}
        ${sec("열람·정정·삭제 요청", html`${reqs.ok ? ((reqs.data.requests || []).length ? html`<ul class="bm-list">${reqs.data.requests.map((r) => html`<li><div class="bm-list-row"><span class="bm-list-row__main"><span class="bm-list-row__title">${PRQ[r.kind] || r.kind} · ${r.status}</span><span class="bm-list-row__sub">접수 ${kst(r.received_at)} · 처리 기한 ${kst(r.due_at)}</span></span></div></li>`)}</ul>` : html`<p class="bm-sub">보낸 요청이 없어요.</p>`) : inlineError(reqs.err, "retry")}
          <p><button type="button" class="bm-btn" data-act="request">요청 보내기</button></p>`)}
        ${sec("탈퇴", html`<p class="bm-sub">계정을 지우면 모든 기기에서 로그아웃돼요. 법으로 남겨야 하는 주문 기록은 이름을 뺀 최소 항목만 남아요.</p><p><button type="button" class="bm-btn bm-btn--danger" data-act="delete">탈퇴하기</button></p>`)}
      </div>`;
    },
    actions: {
      async withdraw(el, e, c) {
        const k = el.dataset.kind;
        if (!(await sheet({ title: `${CONSENT[k] || k} 동의를 철회할까요?`, desc: "철회하면 그 정보 사용을 멈추고 지워요.", confirm: "철회하기", danger: true }))) return;
        try { const r = await api("POST", `/api/consents/${k}/withdraw`, {}); await sheet({ title: "철회했어요", desc: (r.effects || []).join(" · "), cancel: "확인" }); c.reload(); } catch (err) { toast(errMsg(err)); }
      },
      async grant(el, e, c) {
        const k = el.dataset.kind;
        if (!(await sheet({ title: `${CONSENT[k] || k}에 동의할까요?`, desc: "언제든 여기에서 철회할 수 있어요. 공개 시연에서는 실제 정보를 넣지 마세요.", confirm: "동의하기" }))) return;
        try { await api("POST", "/api/consents", { kind: k, granted: true }); toast("동의했어요"); c.reload(); } catch (err) { toast(errMsg(err)); }
      },
      async export(el) {
        setBusy(el, true, "준비하는 중");
        try { download("bapmajung_my_data.json", await api("GET", "/api/privacy/export")); toast("파일을 내려받았어요"); } catch (err) { toast(errMsg(err)); } finally { setBusy(el, false); }
      },
      async request(el, e, c) {
        const fd = await sheet({ title: "개인정보 요청", body: html`<div class="bm-field"><label class="bm-label" for="pr-k">요청 종류</label><select class="bm-select" id="pr-k" name="kind">${Object.entries(PRQ).map(([v, l]) => html`<option value="${v}">${l}</option>`)}</select></div>
          <div class="bm-field"><label class="bm-label" for="pr-d">자세한 내용(골라도 돼요)</label><textarea class="bm-textarea" id="pr-d" name="detail" maxlength="1000"></textarea></div>`, confirm: "보내기" });
        if (!fd) return;
        try { await api("POST", "/api/privacy/requests", { kind: fd.get("kind"), detail: fd.get("detail") || undefined }); toast("요청을 접수했어요"); c.reload(); } catch (err) { toast(errMsg(err)); }
      },
      async delete() {
        const fd = await sheet({ title: "정말 탈퇴할까요?", alert: true, desc: "되돌릴 수 없어요. 진행 중인 주문이 있으면 탈퇴할 수 없어요.", body: html`<div class="bm-field"><label class="bm-label" for="del-pw">비밀번호(있으면)</label><input class="bm-input" id="del-pw" name="password" type="password" autocomplete="current-password"></div>`, confirm: "탈퇴하기", danger: true });
        if (!fd) return;
        try { await api("DELETE", "/api/me", { password: fd.get("password") || undefined, confirm: true }); location.href = "/?stay=1"; } catch (err) { await sheet({ title: "탈퇴하지 못했어요", desc: errMsg(err), cancel: "확인" }); }
      },
    },
  });
  const PRQ = { access: "내 정보 열람", correction: "정정", deletion: "일부 삭제", suspension: "처리 멈춤", account_deletion: "계정 삭제" };

  const legal = () => ({
    title: "약관·처리방침",
    async load(c) { c.state.docs = (await api("GET", "/api/legal/documents")).documents || []; },
    render(c) {
      return html`<div class="bm-stack">${back("#/my", "내 정보")}<h1 class="bm-h1">약관·개인정보 처리방침</h1>
        <ul class="bm-list">${c.state.docs.map((d) => html`<li><a class="bm-list-row" href="${d.url}" target="_blank" rel="noopener"><span class="bm-list-row__main"><span class="bm-list-row__title">${{ privacy: "개인정보 처리방침", terms: "이용약관", refund: "환불 정책" }[d.kind] || d.kind} ${d.is_draft ? badge("warning", "초안") : ""}</span><span class="bm-list-row__sub">버전 ${d.version}${d.note ? " · " + d.note : ""}</span></span>${icon("chevron-right", "bm-list-row__chev")}</a></li>`)}</ul></div>`;
    },
  });
  const credits = () => ({
    title: "사진 출처",
    async load(c) { const r = await fetch("/shared/img/sample_menus/credits.json"); if (!r.ok) throw Object.assign(new Error("사진 출처를 불러오지 못했어요"), { status: r.status }); c.state.items = await r.json(); },
    render(c) {
      return html`<div class="bm-stack"><h1 class="bm-h1">사진 출처</h1><p class="bm-sub">데모 가게의 음식 사진은 그 가게의 실제 음식이 아닌 예시 사진이에요. 아래는 사진마다의 작가와 사용 조건이에요.</p>
        <ul class="bm-list">${c.state.items.map((x) => html`<li><div class="bm-list-row"><span class="bm-photo bm-list-row__thumb"><img src="/shared/img/sample_menus/${x.id}.jpg" alt="" loading="lazy"><span class="bm-photo__label">예시</span></span>
          <span class="bm-list-row__main"><span class="bm-list-row__title">${x.file.replace(/^File:/, "")}</span><span class="bm-list-row__sub">작가 ${x.author} · <a class="bm-link" href="${x.license_url}" target="_blank" rel="noopener noreferrer">${x.license}</a> · <a class="bm-link" href="${x.page}" target="_blank" rel="noopener noreferrer">원본</a></span></span></div></li>`)}</ul></div>`;
    },
  });

  return [
    ["store/:id", store], ["menu/:id", menu], ["search", search], ["list", list], ["cart", cartScreen], ["checkout", checkout],
    ["pay/:id", pay], ["order/:id", order], ["orders", orders], ["favorites", favorites], ["review/new", reviewNew],
    ["addresses", addresses], ["addresses/new", addressForm], ["addresses/:id/edit", addressForm], ["coupons", coupons],
    ["inquiries", inquiries], ["inquiries/new", inquiryNew], ["inquiry/:id", inquiry], ["notifications", notifications],
    ["my", my], ["settings", settings], ["sessions", sessions], ["password", password], ["privacy", privacy], ["legal", legal], ["credits", credits],
    ["__home", home],
  ];
}

/* 화면 설정 폼(본인·보호자가 구성원 대신 — 계약 7절) */
export function uiSettingsForm(opt, ui, preview = "") {
  const seg = (k, label, values) => html`<div class="bm-field"><span class="bm-label" id="ui-${k}">${label}</span><div class="bm-segment" role="group" aria-labelledby="ui-${k}">
    ${values.map((o) => html`<button type="button" data-act="seg" data-k="${k}" data-v="${String(o.value)}" aria-pressed="${String(ui[k]) === String(o.value)}">${o.label}</button>`)}</div></div>`;
  const tf = (v) => [{ value: true, label: "켜기" }, { value: false, label: "끄기" }].filter((x) => (v || [true, false]).includes(x.value));
  return html`<div class="bm-stack">
    ${seg("font_scale", "글자 크기", opt.font_scale || [])}
    ${seg("button_scale", "버튼 크기", opt.button_scale || [])}
    ${seg("voice_enabled", "음성 안내", tf(opt.voice_enabled))}
    ${seg("voice_rate", "음성 안내 속도", opt.voice_rate || [])}
    ${seg("voice_autoplay", "화면에 들어오면 읽어 주기", tf(opt.voice_autoplay))}
    ${preview}</div>`;
}
export const APPROVAL_REASON = { child_always: "주문마다 허락 받기로 정해 두었어요", threshold: "정한 금액 이상이에요", over_limit: "한도를 넘었어요", payment_request: "보호자가 직접 결제해야 해요", same_item_qty: "같은 메뉴를 여러 개 주문하려고 해요" };
export const BLOCK_MSG = {
  no_payer: "결제할 보호자가 아직 연결되지 않았어요.", payment_paused: "보호자가 결제를 잠시 멈췄어요.", payment_revoked: "보호자가 결제 권한을 해제했어요.",
  outside_allowed_hours: "주문할 수 있는 시간이 아니에요.", restaurant_not_allowed: "보호자가 허용하지 않은 가게예요.", menu_not_allowed: "보호자가 허용하지 않은 메뉴예요.",
  limit_per_order_exceeded: "한 번 주문 한도를 넘었어요.", limit_daily_exceeded: "오늘 한도를 넘었어요.", limit_weekly_exceeded: "이번 주 한도를 넘었어요.", limit_monthly_exceeded: "이번 달 한도를 넘었어요.",
  re_request_too_soon: "조금 뒤에 다시 요청할 수 있어요.",
};
