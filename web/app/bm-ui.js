/* 밥마중 v6 — 일반·보호자 화면 공통 UI 도우미 (T030, frontend-engineer)
 * /shared/api.js(BM.api 등) 위에서 동작한다. 판단(권한·한도·알레르기·주문 상태)은 하지 않고 서버 응답을 그대로 보여 준다.
 * 화면 문구는 docs/06_screen_specs.md, 마크업은 web/shared/gallery.html 를 따른다. */
const BM = window.BM;
export { BM };

/* ───── 안전한 HTML 조립 ───── */
export class Raw { constructor(s) { this.s = s; } toString() { return this.s; } }
export const raw = (s) => new Raw(String(s ?? ""));
function fmt(v) {
  if (v == null) return "";
  if (v === true || v === false) return String(v); // aria-pressed="${조건}" 같은 속성값용
  if (v instanceof Raw) return v.s;
  if (Array.isArray(v)) return v.map(fmt).join("");
  return BM.esc(v);
}
export function html(strings, ...vals) {
  let out = "";
  strings.forEach((s, i) => { out += s; if (i < vals.length) out += fmt(vals[i]); });
  return new Raw(out);
}
export const $ = (sel, root = document) => root.querySelector(sel);
export const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
export const icon = (name, cls = "") => raw(`<svg class="bm-icon ${cls}" aria-hidden="true"><use href="/shared/icons/sprite.svg#${name}"></use></svg>`);

/* ───── 숫자·시각 ───── */
export const won = (n) => BM.won(n);
export const wonOr = (n, unknown = "확인된 정보가 없어요") => (n == null ? unknown : BM.won(n));
export const kst = (iso) => BM.kst(iso);
export function kstTime(iso) {
  if (!iso) return "";
  return new Date(iso).toLocaleTimeString("ko-KR", { timeZone: "Asia/Seoul", hour: "numeric", minute: "2-digit" });
}
export function kstDay(iso) {
  if (!iso) return "";
  return new Date(iso).toLocaleDateString("ko-KR", { timeZone: "Asia/Seoul", month: "long", day: "numeric" });
}
export function minutesLeft(iso) {
  if (!iso) return null;
  return Math.max(0, Math.round((new Date(iso).getTime() - Date.now()) / 60000));
}
export const WEEKDAYS = ["월", "화", "수", "목", "금", "토", "일"]; // 계약: 0=월

/* ───── 오류 분류 ───── */
export function isPreparing(err) {
  return !!err && ((err.status === 404 && err.message === "없는 주소예요") || err.status === 405 || err.status === 501);
}
export function errMsg(err) {
  if (!err) return "";
  if (isPreparing(err)) return "이 기능은 서버에서 아직 만들고 있어요(준비 중).";
  if (err.code === "network") return "연결이 끊겼어요. 인터넷 연결을 확인하고 다시 해 주세요.";
  return err.message || "잠깐 문제가 생겼어요. 다시 해 주세요.";
}

/* ───── 상태 화면(로딩·빈·오류·준비 중) ───── */
export const loading = (text = "불러오는 중이에요") =>
  html`<div class="bm-loading" role="status"><span class="bm-spinner" aria-hidden="true"></span>${text}</div>`;
export function skeleton(n = 3) {
  const one = html`<div class="bm-menu-card" aria-hidden="true"><span class="bm-menu-card__text"><span class="bm-skeleton bm-skeleton--line" style="width:60%"></span><span class="bm-skeleton bm-skeleton--line" style="width:90%"></span><span class="bm-skeleton bm-skeleton--line" style="width:30%"></span></span><span class="bm-skeleton bm-skeleton--thumb"></span></div>`;
  return html`<div class="bm-stack" role="status" aria-label="불러오는 중이에요">${Array.from({ length: n }, () => one)}</div>`;
}
/* action: {label, href} 또는 {label, act} (act 는 data-act 로 붙는다) */
function actionBtn(a, primary = true) {
  if (!a) return "";
  const cls = `bm-btn ${primary ? "bm-btn--primary" : ""}`;
  return a.href
    ? html`<a class="${cls}" href="${a.href}">${a.icon ? icon(a.icon) : ""}${a.label}</a>`
    : html`<button type="button" class="${cls}" data-act="${a.act}">${a.icon ? icon(a.icon) : ""}${a.label}</button>`;
}
export function empty(title, desc = "", action = null) {
  return html`<div class="bm-state"><img class="bm-state__art" src="/shared/illust/empty.svg" alt="" width="240" height="180">
    <p class="bm-state__title">${title}</p>${desc ? html`<p class="bm-state__desc">${desc}</p>` : ""}${actionBtn(action)}</div>`;
}
/* 오류 상태. retryAct 를 주면 [다시 해 보기] 가 data-act=retryAct 로 붙는다 */
export function errorState(err, retryAct = "retry") {
  if (isPreparing(err)) {
    return html`<div class="bm-state" role="status" data-state="preparing"><img class="bm-state__art" src="/shared/illust/rest.svg" alt="" width="240" height="180">
      <p class="bm-state__title">준비 중이에요</p><p class="bm-state__desc">이 기능은 서버에서 아직 만들고 있어요. 만들어지면 이 자리에 바로 보여요.</p>
      <button type="button" class="bm-btn" data-act="${retryAct}">${icon("refresh")}다시 해 보기</button></div>`;
  }
  if (err && err.status === 403) {
    return html`<div class="bm-state" role="alert" data-state="forbidden"><img class="bm-state__art" src="/shared/illust/error.svg" alt="" width="240" height="180">
      <p class="bm-state__title">이 화면을 볼 수 없어요</p><p class="bm-state__desc">${err.message || ""}</p><a class="bm-btn" href="/?stay=1">처음으로</a></div>`;
  }
  if (err && err.status === 404) {
    return html`<div class="bm-state" role="alert" data-state="notfound"><img class="bm-state__art" src="/shared/illust/empty.svg" alt="" width="240" height="180">
      <p class="bm-state__title">찾을 수 없어요</p><p class="bm-state__desc">없어졌거나 볼 수 없는 정보예요.</p><a class="bm-btn" href="#/">홈으로</a></div>`;
  }
  const net = !err || err.code === "network";
  return html`<div class="bm-state" role="alert" data-state="error"><img class="bm-state__art" src="/shared/illust/error.svg" alt="" width="240" height="180">
    <p class="bm-state__title">${net ? "연결이 끊겼어요" : "잠깐 문제가 생겼어요"}</p>
    <p class="bm-state__desc">${net ? "인터넷 연결을 확인하고 다시 해 주세요." : errMsg(err)}${err && err.request_id ? ` (오류 번호 ${err.request_id})` : ""}</p>
    <button type="button" class="bm-btn" data-act="${retryAct}">${icon("refresh")}다시 해 보기</button></div>`;
}
/* 작은 오류 줄(구역 안) */
export function inlineError(err, retryAct, what = "") {
  const prep = isPreparing(err);
  return html`<div class="bm-notice ${prep ? "" : "bm-notice--danger"}" role="${prep ? "status" : "alert"}" data-state="${prep ? "preparing" : "error"}">${icon(prep ? "hourglass" : "alert")}<div class="bm-notice__main">
    <p class="bm-notice__title">${what ? what + ": " : ""}${prep ? "준비 중이에요" : "불러오지 못했어요"}</p><p class="bm-notice__body">${errMsg(err)}</p>
    ${retryAct ? html`<p><button type="button" class="bm-btn bm-btn--sm" data-act="${retryAct}">${icon("refresh")}다시 해 보기</button></p>` : ""}</div></div>`;
}
export function notice(kind, title, body = "", ic) {
  const icons = { demo: "info", success: "check-circle", warning: "alert", danger: "x-circle", "": "info" };
  return html`<div class="bm-notice ${kind ? "bm-notice--" + kind : ""}" ${kind === "danger" ? raw('role="alert"') : ""}>${icon(ic || icons[kind] || "info")}<div class="bm-notice__main">
    <p class="bm-notice__title">${title}</p>${body ? html`<p class="bm-notice__body">${body}</p>` : ""}</div></div>`;
}

/* ───── 정직 표시·배지 ───── */
export const badge = (kind, text, ic) => html`<span class="bm-badge ${kind ? "bm-badge--" + kind : ""}">${ic ? icon(ic) : ""}${text}</span>`;
export const testPayBadge = () => badge("test", "테스트 결제", "card");
export function restaurantBadges(r) {
  const out = [];
  if (r.status === "demo" || r.is_demo) out.push(badge("demo", "데모 가게", "info"));
  if (["candidate", "contacted", "onboarding"].includes(r.status)) out.push(badge("prep", "입점 준비 중"));
  else if (!r.orderable && r.not_orderable_reason === "closed") out.push(badge("", "영업 시간 아님"));
  else if (!r.orderable && r.not_orderable_reason === "paused") out.push(badge("", "잠시 쉬는 중"));
  else if (!r.orderable && r.not_orderable_reason === "hours_unknown") out.push(badge("", "영업시간 확인 안 됨"));
  return out;
}
export const REST_REASON = {
  not_partner: "입점 준비 중인 가게라 아직 주문할 수 없어요.",
  not_approved: "운영자 확인을 기다리는 가게라 아직 주문할 수 없어요.",
  closed: "지금은 영업 시간이 아니에요.",
  hours_unknown: "영업시간이 확인되지 않아 주문할 수 없어요.",
  paused: "가게가 잠시 주문을 쉬고 있어요.",
};
export const MENU_REASON = {
  restaurant_not_orderable: "가게가 지금 주문을 받지 않아요.",
  unavailable: "지금은 팔지 않는 메뉴예요.",
  sold_out: "지금은 품절이에요.",
  price_unknown: "가격이 확인되지 않아 주문할 수 없어요.",
  allergy_blocked: "등록한 알레르기 재료가 들어 있어 주문할 수 없어요.",
  allergy_unknown: "알레르기 정보가 확인되지 않은 메뉴예요.",
  health_blocked: "등록한 건강 기준을 넘어 주문할 수 없어요.",
  not_allowed: "보호자가 허용한 메뉴가 아니에요.",
};
export const CAT_ICON = { "죽": "cat-porridge", "한식·백반": "cat-korean", "국밥·탕": "cat-soup", "생선구이": "cat-fish", "도시락": "cat-lunchbox", "국수·면": "cat-noodle", "분식": "cat-snack", "기타": "cat-all" };
export const catIcon = (c) => CAT_ICON[c] || "cat-all";

/* 사진: 데모 가게의 예시 사진에만 '예시' 표시. 실제(입점 준비 중) 가게는 그림 자리 + 카테고리 아이콘(디자인 8절) */
export function photo(obj, { small = false, cls = "", cat } = {}) {
  const isDemo = obj && (obj.is_demo || obj.restaurant_is_demo);
  let url = obj && obj.image_url, example = obj && obj.image_is_example;
  // 데모 메뉴의 옛 id(m01~m12)는 예시 사진과 짝이 있다(계약 2절 Menu.code). 데모 가게에서만 쓴다(디자인 8절).
  if (!url && isDemo && obj && /^m(0[1-9]|1[0-2])$/.test(obj.code || "")) { url = `/shared/img/sample_menus/${obj.code}.jpg`; example = true; }
  if (url && (isDemo || !example)) {
    return html`<span class="bm-photo ${cls}"><img src="${url}" alt="" loading="lazy">${example ? html`<span class="bm-photo__label">${small ? "예시" : "예시 이미지"}</span>` : ""}</span>`;
  }
  return html`<span class="bm-photo bm-photo--placeholder ${cls}">${icon(catIcon(cat || (obj && obj.service_category)))}</span>`;
}
export const photoCredit = () => html`<p class="bm-photo-credit">음식 사진은 예시예요. <a class="bm-link" href="#/credits">사진 출처</a></p>`;

/* ───── 주문 상태 ───── */
const ST_KIND = {
  awaiting_approval: ["warning", "hourglass"], awaiting_payment: ["warning", "hourglass"],
  paid: ["brand", "bell"], accepted: ["brand", "status-received"], cooking: ["brand", "status-cooking"], ready: ["brand", "check"],
  delivering: ["brand", "status-delivering"], delivered: ["success", "check-circle"], picked_up: ["success", "check-circle"],
  approval_rejected: ["danger", "x-circle"], approval_expired: ["danger", "x-circle"], payment_failed: ["danger", "x-circle"],
  canceled: ["danger", "x-circle"], store_rejected: ["danger", "x-circle"],
};
export function statusBadge(o) {
  const [k, ic] = ST_KIND[o.status] || ["", "info"];
  return badge(k, o.status_label || o.status, ic);
}
export const isEndedBad = (s) => ["approval_rejected", "approval_expired", "payment_failed", "canceled", "store_rejected"].includes(s);
export function steps(o) {
  const pickup = o.fulfillment === "pickup";
  const names = pickup ? ["접수", "조리 중", "준비 끝", "찾아감"] : ["접수", "조리 중", "배달 중", "도착"];
  const icons = ["status-received", "status-cooking", pickup ? "bag" : "status-delivering", "status-arrived"];
  const cur = o.timeline_step;
  const final = ["delivered", "picked_up"].includes(o.status);
  const lis = names.map((n, i) => {
    let cls = "bm-step", sr = "";
    if (cur != null && i < cur) { cls += " is-done"; sr = "끝"; }
    else if (cur != null && i === cur) { cls += " is-current" + (final && i === 3 ? " is-final" : ""); sr = "지금"; }
    return html`<li class="${cls}" ${cur === i ? raw('aria-current="step"') : ""}><span class="bm-step__dot">${icon(icons[i])}</span><span>${n}</span>${sr ? html`<span class="bm-sr-only">${sr}</span>` : ""}</li>`;
  });
  return html`<ol class="bm-steps" aria-label="주문 진행 상태">${lis}</ol>`;
}
export const itemsText = (items) => {
  if (!items || !items.length) return "";
  const first = items[0];
  const firstTxt = `${first.name}${first.quantity > 1 ? " " + first.quantity + "개" : ""}`;
  return items.length > 1 ? `${firstTxt} 외 ${items.length - 1}개` : firstTxt;
};
export function amountsSummary(a, extraRows = []) {
  if (!a) return "";
  return html`<dl class="bm-summary">
    <div class="bm-summary__row"><dt>메뉴 금액</dt><dd>${won(a.items_amount)}</dd></div>
    <div class="bm-summary__row"><dt>배달비</dt><dd>${a.delivery_fee == null ? "확인된 정보가 없어요" : won(a.delivery_fee)}</dd></div>
    ${a.discount_amount ? html`<div class="bm-summary__row"><dt>할인</dt><dd>-${won(a.discount_amount)}</dd></div>` : ""}
    ${extraRows.map(([k, v]) => html`<div class="bm-summary__row"><dt>${k}</dt><dd>${v}</dd></div>`)}
    <div class="bm-summary__row bm-summary__row--total"><dt>모두 합쳐서</dt><dd>${won(a.total_amount)}</dd></div></dl>`;
}

/* ───── 확인 시트 ───── */
let sheetOpen = null;
/* opts: {title, desc, body(Raw), confirm, cancel, danger, alert}. 반환: Promise<FormData|true|false> */
export function sheet(opts) {
  if (sheetOpen) sheetOpen(false);
  return new Promise((resolve) => {
    const prevFocus = document.activeElement;
    const host = document.createElement("div");
    host.className = "bm-sheet-host";
    const tid = "sh-t-" + Math.random().toString(36).slice(2, 7);
    host.innerHTML = String(html`<form class="bm-sheet bm-sheet--dialog" role="${opts.alert ? "alertdialog" : "dialog"}" aria-modal="true" aria-labelledby="${tid}" novalidate>
      <h2 class="bm-sheet__title" id="${tid}">${opts.title}</h2>
      ${opts.desc ? html`<p class="bm-sheet__desc">${opts.desc}</p>` : ""}
      ${opts.body || ""}
      <p class="bm-error-text" data-sheet-err hidden></p>
      <div class="bm-actions">
        ${opts.confirm ? html`<button type="submit" class="bm-btn ${opts.danger ? "bm-btn--danger-fill" : "bm-btn--primary"} bm-btn--block" data-sheet-ok>${opts.confirm}</button>` : ""}
        <button type="button" class="bm-btn bm-btn--block" data-sheet-cancel>${opts.cancel || "뒤로"}</button>
      </div></form>`);
    document.body.appendChild(host);
    const form = host.querySelector("form");
    const done = (v) => { sheetOpen = null; host.remove(); document.removeEventListener("keydown", onKey); if (prevFocus && prevFocus.focus) prevFocus.focus(); resolve(v); };
    sheetOpen = done;
    const onKey = (e) => {
      if (e.key === "Escape") done(false);
      if (e.key === "Tab") { // 포커스를 시트 안에 둔다
        const f = $$("button, a[href], input, select, textarea", form).filter((x) => !x.disabled && x.offsetParent !== null);
        if (!f.length) return;
        if (e.shiftKey && document.activeElement === f[0]) { e.preventDefault(); f[f.length - 1].focus(); }
        else if (!e.shiftKey && document.activeElement === f[f.length - 1]) { e.preventDefault(); f[0].focus(); }
      }
    };
    document.addEventListener("keydown", onKey);
    host.addEventListener("click", (e) => { if (e.target === host) done(false); });
    host.querySelector("[data-sheet-cancel]").addEventListener("click", () => done(false));
    form.addEventListener("submit", (e) => {
      e.preventDefault();
      if (opts.validate) {
        const m = opts.validate(new FormData(form), form);
        if (m) { const el = form.querySelector("[data-sheet-err]"); el.textContent = m; el.hidden = false; return; }
      }
      done(opts.body ? new FormData(form) : true);
    });
    (form.querySelector("[data-sheet-ok]") || form.querySelector("[data-sheet-cancel]")).focus();
  });
}

/* ───── 입력 오류 표시 ───── */
export function clearFieldErrors(form) {
  $$("[aria-invalid]", form).forEach((el) => el.removeAttribute("aria-invalid"));
  $$(".bm-error-text[data-for]", form).forEach((el) => el.remove());
}
export function showFieldErrors(form, fields) {
  clearFieldErrors(form);
  let first = null;
  Object.entries(fields || {}).forEach(([name, msg]) => {
    const el = form.querySelector(`[name="${name}"]`) || form.querySelector(`[data-field="${name}"]`);
    if (!el) return;
    const p = document.createElement("p");
    p.className = "bm-error-text"; p.dataset.for = name; p.id = "err-" + name + "-" + Math.random().toString(36).slice(2, 6);
    p.innerHTML = String(html`${icon("alert")}${msg}`);
    const field = el.closest(".bm-field") || el.parentElement;
    field.appendChild(p);
    if (el.matches("input,select,textarea")) { el.setAttribute("aria-invalid", "true"); el.setAttribute("aria-describedby", p.id); }
    if (!first) first = el;
  });
  if (first && first.focus) first.focus();
  return !!first;
}
export function setBusy(btn, busy, text) {
  if (!btn) return;
  if (busy) {
    btn.dataset.label = btn.innerHTML; btn.disabled = true; btn.classList.add("is-loading"); btn.setAttribute("aria-busy", "true");
    btn.innerHTML = String(html`<span class="bm-spinner" aria-hidden="true"></span>${text || "처리하고 있어요"}`);
  } else {
    btn.disabled = false; btn.classList.remove("is-loading"); btn.removeAttribute("aria-busy");
    if (btn.dataset.label != null) btn.innerHTML = btn.dataset.label;
  }
}
export function toast(msg) {
  if (!document.getElementById("bm-toast")) {
    const host = document.createElement("div"); host.className = "bm-toast-host";
    host.innerHTML = '<div id="bm-toast" class="bm-toast" role="status" hidden></div>';
    document.body.appendChild(host);
  }
  BM.toast(msg);
}

/* ───── 화면 설정(글자·버튼 배율) ───── */
export function applyUi(ui) {
  if (!ui) return;
  const fs = { 1: "md", 1.25: "lg", 1.5: "xl" }[Number(ui.font_scale)] || "md";
  const bs = Number(ui.button_scale) >= 1.4 ? "xl" : Number(ui.button_scale) >= 1.15 ? "lg" : "md";
  document.documentElement.dataset.fontScale = fs;
  document.documentElement.dataset.buttonScale = bs;
  try { localStorage.setItem("bm_ui_" + (document.documentElement.dataset.slot || ""), JSON.stringify({ fs, bs })); } catch (e) { /* 보조 저장 */ }
}
export function applyUiCached() {
  try {
    const v = JSON.parse(localStorage.getItem("bm_ui_" + (document.documentElement.dataset.slot || "")) || "null");
    if (v) { document.documentElement.dataset.fontScale = v.fs; document.documentElement.dataset.buttonScale = v.bs; }
  } catch (e) { /* 없음 */ }
}

/* ───── 이벤트 폴링(계약 8절). 페이지를 연 뒤에 생긴 이벤트만 넘긴다 — BM.poll 의 skipBacklog(기본)가 처음에 last_id 만 받는다(T034) ───── */
export function startEvents(onEvents) {
  return BM.poll((evs) => { if (evs.length) onEvents(evs); });
}

/* 버튼마다 새 멱등키, 실패 후 같은 일을 다시 보낼 때는 같은 키(계약 1.4) */
const keys = new Map();
export function idemKey(name) { if (!keys.has(name)) keys.set(name, BM.newKey()); return keys.get(name); }
export function idemDone(name) { keys.delete(name); }

/* ───── 내비게이션 ───── */
export function navItems(items, current) {
  return items.map((it) => html`<a class="bm-bottom-nav__item" href="${it.href}" ${current === it.key ? raw('aria-current="page"') : ""} data-nav-key="${it.key}">${icon(it.icon)}<span>${it.label}</span>${it.count ? html`<span class="bm-nav-count">${it.count}<span class="bm-sr-only">개</span></span>` : ""}</a>`);
}
export function parseHash() {
  const h = location.hash.replace(/^#/, "") || "/";
  const [path, qs] = h.split("?");
  return { path: path || "/", parts: (path || "/").split("/").filter(Boolean), query: new URLSearchParams(qs || "") };
}
export function go(hash) { if (location.hash === hash) window.dispatchEvent(new HashChangeEvent("hashchange")); else location.hash = hash; }

/* 로그인 화면으로(세션 끝) */
export function toLogin(role, err) {
  const next = location.pathname + location.hash;
  const why = err && err.code === "session_expired" ? "&expired=1" : "";
  location.href = `/?role=${role}&login=1${why}&next=${encodeURIComponent(next)}`;
}
export function download(name, obj) {
  const blob = new Blob([JSON.stringify(obj, null, 2)], { type: "application/json" });
  const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = name;
  document.body.appendChild(a); a.click(); setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 500);
}
