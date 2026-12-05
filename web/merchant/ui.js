/* 음식점·운영자 화면 공통 도우미(T032, frontend-engineer). /merchant/ 와 /admin/ 이 같이 쓴다.
 * BM(/shared/api.js) 위에 화면 조각(상태·시트·배지·로그인)만 더한다. 판단(권한·상태 변경 가능 여부)은 서버 응답만 따른다. */
(function () {
  "use strict";
  const esc = (s) => BM.esc(s);
  const icon = (name, cls) => `<svg class="bm-icon${cls ? " " + cls : ""}" aria-hidden="true"><use href="/shared/icons/sprite.svg#${name}"></use></svg>`;
  const badge = (text, kind, ic) => `<span class="bm-badge${kind ? " bm-badge--" + kind : ""}">${ic ? icon(ic) : ""}${esc(text)}</span>`;
  const TEST_BADGE = badge("테스트", "test");

  /* 목록을 못 읽었을 때: 서버에 아직 없는 API(404·405·501)는 "준비 중", 권한은 "볼 수 없어요", 그 밖은 연결 오류 */
  const isNotReady = (e) => e && (e.status === 501 || e.status === 405 || (e.status === 404 && /없는 주소/.test(e.message || "")));
  function stateError(e, what) {
    if (isNotReady(e)) {
      return `<div class="bm-state" role="alert" data-state="not-ready"><img class="bm-state__art" src="/shared/illust/error.svg" alt="" width="240" height="180">
        <p class="bm-state__title">아직 준비 중인 기능이에요</p>
        <p class="bm-state__desc">서버에서 이 기능${what ? "(" + esc(what) + ")" : ""}을 만들고 있어요. 지금은 쓸 수 없어요.</p>
        <button type="button" class="bm-btn" data-retry>${icon("refresh")}다시 해 보기</button></div>`;
    }
    if (e && e.status === 403) {
      return `<div class="bm-state" role="alert" data-state="forbidden"><img class="bm-state__art" src="/shared/illust/error.svg" alt="" width="240" height="180">
        <p class="bm-state__title">이 화면을 볼 수 없어요</p><p class="bm-state__desc">${esc(e.message || "")}</p>
        <a class="bm-btn" href="/">처음으로</a></div>`;
    }
    return `<div class="bm-state" role="alert" data-state="error"><img class="bm-state__art" src="/shared/illust/error.svg" alt="" width="240" height="180">
      <p class="bm-state__title">연결이 끊겼어요</p><p class="bm-state__desc">${esc((e && e.message) || "잠깐 문제가 생겼어요")}${e && e.request_id ? " (기록 번호 " + esc(e.request_id) + ")" : ""}</p>
      <button type="button" class="bm-btn" data-retry>${icon("refresh")}다시 해 보기</button></div>`;
  }
  const stateEmpty = (title, desc, btn) => `<div class="bm-state" data-state="empty"><img class="bm-state__art" src="/shared/illust/empty.svg" alt="" width="240" height="180">
    <p class="bm-state__title">${esc(title)}</p>${desc ? `<p class="bm-state__desc">${esc(desc)}</p>` : ""}${btn || ""}</div>`;
  const stateLoading = (rows = 3) => `<div class="bm-stack" aria-busy="true"><div class="bm-loading" role="status"><span class="bm-spinner" aria-hidden="true"></span>불러오는 중이에요</div>${
    Array.from({ length: rows }, () => '<div class="bm-skeleton" style="height:56px"></div>').join("")}</div>`;

  /* 영역 하나를 읽어 그린다: 로딩 → (성공) render(data) / (실패) 오류 상태 + [다시 해 보기] */
  async function load(el, fetcher, render, what) {
    el.innerHTML = stateLoading();
    try {
      const data = await fetcher();
      render(data);
    } catch (e) {
      if (e.status === 401) return;
      el.innerHTML = stateError(e, what);
      const r = el.querySelector("[data-retry]");
      if (r) r.addEventListener("click", () => load(el, fetcher, render, what));
    }
  }

  /* 확인·입력 시트. submit.run 이 오류를 던지면 시트 안에 보이고 닫히지 않는다. */
  function sheet({ title, desc, body = "", submit, cancelLabel = "닫기", role = "dialog", onOpen }) {
    return new Promise((resolve) => {
      const prev = document.activeElement;
      const host = document.createElement("div");
      host.className = "bm-sheet-host";
      const tid = "sh-" + Math.random().toString(36).slice(2, 8);
      host.innerHTML = `<div class="bm-sheet bm-sheet--dialog ui-sheet" role="${role}" aria-modal="true" aria-labelledby="${tid}" tabindex="-1">
        <h2 class="bm-sheet__title" id="${tid}">${esc(title)}</h2>${desc ? `<p class="bm-sheet__desc">${esc(desc)}</p>` : ""}
        <div class="ui-sheet__body">${body}</div>
        <p class="bm-error-text" data-sheet-err hidden></p>
        <div class="bm-actions bm-actions--row">${submit ? `<button type="button" class="bm-btn ${submit.kind || "bm-btn--primary"}" data-sheet-ok>${esc(submit.label)}</button>` : ""}
          <button type="button" class="bm-btn" data-sheet-cancel>${esc(cancelLabel)}</button></div></div>`;
      document.body.appendChild(host);
      const box = host.firstElementChild;
      const errEl = box.querySelector("[data-sheet-err]");
      let done = false;
      const close = (v) => {
        if (done) return; done = true;
        host.remove(); document.removeEventListener("keydown", onKey);
        if (prev && prev.focus) prev.focus();
        resolve(v === undefined ? null : v);
      };
      const onKey = (ev) => {
        if (ev.key === "Escape") close(null);
        if (ev.key === "Tab") {
          const f = [...box.querySelectorAll("button,input,select,textarea,a[href]")].filter((x) => !x.disabled && x.offsetParent !== null);
          if (!f.length) return;
          if (ev.shiftKey && document.activeElement === f[0]) { ev.preventDefault(); f[f.length - 1].focus(); }
          else if (!ev.shiftKey && document.activeElement === f[f.length - 1]) { ev.preventDefault(); f[0].focus(); }
        }
      };
      document.addEventListener("keydown", onKey);
      host.addEventListener("click", (ev) => { if (ev.target === host) close(null); });
      box.querySelector("[data-sheet-cancel]").addEventListener("click", () => close(null));
      const ok = box.querySelector("[data-sheet-ok]");
      if (ok) ok.addEventListener("click", async () => {
        errEl.hidden = true; ok.disabled = true;
        try { const v = await submit.run(box); close(v === undefined ? true : v); }
        catch (e) { if (e && e.status === 401) { close(null); return; } errEl.innerHTML = icon("alert") + esc(errorText(e)); errEl.hidden = false; showFieldErrors(box, e); }
        finally { ok.disabled = false; }
      });
      if (onOpen) onOpen(box, close);
      const first = box.querySelector("input,select,textarea") || box;
      first.focus();
    });
  }
  function errorText(e) {
    if (!e) return "잠깐 문제가 생겼어요";
    if (isNotReady(e)) return "아직 준비 중인 기능이에요(서버 개발 중). " + (e.message || "");
    if (e.status === 409 && e.code === "invalid_transition") return "그 사이 주문 상태가 바뀌었어요. 목록을 다시 불러올게요.";
    return e.message || "잠깐 문제가 생겼어요";
  }
  function showFieldErrors(root, e) {
    root.querySelectorAll("[data-field-err]").forEach((x) => x.remove());
    if (!e || !e.fields) return;
    Object.entries(e.fields).forEach(([k, msg]) => {
      const inp = root.querySelector(`[name="${k}"]`);
      if (!inp) return;
      const p = document.createElement("p");
      p.className = "bm-error-text"; p.dataset.fieldErr = "1"; p.innerHTML = icon("alert") + esc(msg);
      inp.setAttribute("aria-invalid", "true");
      (inp.closest(".bm-field") || inp.parentNode).appendChild(p);
    });
  }
  const confirm = (title, desc, label, kind) => sheet({ title, desc, role: "alertdialog", submit: { label, kind: kind || "bm-btn--danger-fill", run: async () => true }, cancelLabel: "그만두기" });

  /* 버튼 눌러 API 부르기: 누르는 동안 막고, 실패는 토스트 */
  async function act(btn, fn, okMsg) {
    if (btn) btn.disabled = true;
    try { const r = await fn(); if (okMsg) BM.toast(okMsg); return r; }
    catch (e) { if (e.status !== 401) BM.toast(errorText(e)); throw e; }
    finally { if (btn) btn.disabled = false; }
  }

  const field = (name, label, { type = "text", value = "", hint = "", attrs = "", required = false } = {}) => {
    const id = "f-" + name + "-" + Math.random().toString(36).slice(2, 6);
    const input = type === "textarea"
      ? `<textarea class="bm-textarea" id="${id}" name="${name}" ${attrs}>${esc(value)}</textarea>`
      : `<input class="bm-input" id="${id}" name="${name}" type="${type}" value="${esc(value)}" ${attrs}>`;
    return `<div class="bm-field"><label class="bm-label" for="${id}">${esc(label)}${required ? " (꼭)" : ""}</label>${input}${hint ? `<p class="bm-hint">${esc(hint)}</p>` : ""}</div>`;
  };
  const selectField = (name, label, options, value) => {
    const id = "f-" + name + "-" + Math.random().toString(36).slice(2, 6);
    return `<div class="bm-field"><label class="bm-label" for="${id}">${esc(label)}</label><select class="bm-select" id="${id}" name="${name}">${
      options.map(([v, t]) => `<option value="${esc(v)}"${String(v) === String(value ?? "") ? " selected" : ""}>${esc(t)}</option>`).join("")}</select></div>`;
  };
  const switchField = (name, label, checked, stateOn, stateOff) =>
    `<label class="bm-switch"><span class="bm-switch__text"><span>${esc(label)}</span><span class="bm-switch__state">${esc(checked ? stateOn : stateOff)}</span></span><input type="checkbox" role="switch" name="${name}"${checked ? " checked" : ""} data-on="${esc(stateOn)}" data-off="${esc(stateOff)}"><span class="bm-switch__track"></span></label>`;
  document.addEventListener("change", (ev) => {
    const t = ev.target;
    if (t.matches && t.matches('.bm-switch > input[data-on]')) t.parentNode.querySelector(".bm-switch__state").textContent = t.checked ? t.dataset.on : t.dataset.off;
  });
  const val = (root, name) => { const el = root.querySelector(`[name="${name}"]`); return el ? (el.type === "checkbox" ? el.checked : el.value.trim()) : undefined; };
  const numOrNull = (s) => (s === "" || s == null ? null : Number(s));

  /* 한국 날짜 */
  const kstDate = (d = new Date()) => new Date(d.getTime() + 9 * 3600e3).toISOString().slice(0, 10);
  const addDays = (ymd, n) => { const d = new Date(ymd + "T00:00:00Z"); d.setUTCDate(d.getUTCDate() + n); return d.toISOString().slice(0, 10); };
  const kstFull = (iso) => (iso ? new Date(iso).toLocaleString("ko-KR", { timeZone: "Asia/Seoul", year: "numeric", month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit" }) : "");
  const mask = (s) => { if (!s) return ""; s = String(s); return s.length <= 4 ? "•".repeat(s.length) : "•".repeat(s.length - 4) + s.slice(-4); };

  /* 탭: <div class="bm-tabs" role="tablist">button.bm-tab[data-tab] … 고르면 onPick(값) */
  function tabs(el, items, current, onPick) {
    el.innerHTML = items.map(([v, t, extra]) => `<button type="button" class="bm-tab" role="tab" data-tab="${esc(v)}" aria-selected="${v === current}">${esc(t)}${extra || ""}</button>`).join("");
    el.querySelectorAll("[data-tab]").forEach((b) => b.addEventListener("click", () => {
      el.querySelectorAll("[data-tab]").forEach((x) => x.setAttribute("aria-selected", String(x === b)));
      onPick(b.dataset.tab);
    }));
  }
  function segment(el, items, current, onPick) {
    el.innerHTML = items.map(([v, t]) => `<button type="button" data-v="${esc(v)}" aria-pressed="${String(v) === String(current)}">${esc(t)}</button>`).join("");
    el.querySelectorAll("button").forEach((b) => b.addEventListener("click", () => {
      el.querySelectorAll("button").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
      onPick(b.dataset.v);
    }));
  }

  /* 로그인: GET /api/me → 맞는 역할이면 onReady(me). 401 이면 로그인 화면, 다른 역할이면 "볼 수 없어요". */
  async function boot({ role, mount, onReady, loginExtra, title }) {
    BM.onAuthRequired = () => loginView({ role, mount, onReady, loginExtra, title, expired: true });
    mount.innerHTML = stateLoading(1);
    try {
      const me = await BM.api("GET", "/api/me", undefined, { noRedirect: true });
      if (me.user.role !== role) return wrongRole(mount, me, role);
      onReady(me);
    } catch (e) {
      if (e.status === 401) return loginView({ role, mount, onReady, loginExtra, title });
      mount.innerHTML = stateError(e, "GET /api/me");
      const r = mount.querySelector("[data-retry]"); if (r) r.addEventListener("click", () => boot({ role, mount, onReady, loginExtra, title }));
    }
  }
  function wrongRole(mount, me, role) {
    mount.innerHTML = `<div class="bm-state" role="alert" data-state="forbidden"><img class="bm-state__art" src="/shared/illust/error.svg" alt="" width="240" height="180">
      <p class="bm-state__title">이 화면을 볼 수 없어요</p><p class="bm-state__desc">${esc(me.user.display_name)}님 계정은 ${role === "admin" ? "운영자" : "가게"} 계정이 아니에요.</p>
      <div class="bm-actions bm-actions--row"><a class="bm-btn" href="${esc(me.user.home_path || "/")}">내 화면으로</a><button type="button" class="bm-btn" data-logout>다른 계정으로 들어가기</button></div></div>`;
    mount.querySelector("[data-logout]").addEventListener("click", () => logout());
  }
  async function logout() {
    try { await BM.api("POST", "/api/auth/logout", undefined, { noRedirect: true }); } catch (e) { /* 이미 끝난 세션 */ }
    location.reload();
  }
  function loginView({ role, mount, onReady, loginExtra, title, expired }) {
    const who = role === "admin" ? "운영자" : "가게 사장님";
    mount.innerHTML = `<section class="bm-stack bm-stack--loose ui-login" aria-labelledby="login-h">
      <h1 class="bm-h1" id="login-h">${esc(title || who + " 들어가기")}</h1>
      ${expired ? '<p class="bm-notice bm-notice--warning">' + icon("alert") + '<span class="bm-notice__main"><span class="bm-notice__title">다시 들어와 주세요</span><span class="bm-notice__body">로그인이 끝났어요.</span></span></p>' : ""}
      <form class="bm-card bm-stack" data-login novalidate>
        ${field("login_id", "아이디", { attrs: 'autocomplete="username" autocapitalize="none" spellcheck="false"' })}
        ${field("password", "비밀번호", { type: "password", attrs: 'autocomplete="current-password"' })}
        <p class="bm-error-text" data-login-err hidden></p>
        <button type="submit" class="bm-btn bm-btn--primary bm-btn--block">들어가기</button>
      </form>
      <div class="bm-stack bm-stack--tight" data-demo hidden><h2 class="bm-h3">데모로 둘러보기</h2><p class="bm-sub">시연용 데모 계정이에요. 실제 가게·사람이 아니에요.</p><div class="bm-actions bm-actions--row" data-demo-list></div></div>
      ${loginExtra || ""}</section>`;
    const form = mount.querySelector("[data-login]");
    const err = mount.querySelector("[data-login-err]");
    form.addEventListener("submit", async (ev) => {
      ev.preventDefault(); err.hidden = true;
      const btn = form.querySelector("button[type=submit]"); btn.disabled = true;
      try {
        const me = await BM.api("POST", "/api/auth/login", { login_id: val(form, "login_id"), password: form.querySelector("[name=password]").value }, { noRedirect: true });
        if (me.user.role !== role) return wrongRole(mount, me, role);
        onReady(me);
      } catch (e) {
        err.innerHTML = icon("alert") + esc(e.code === "login_failed" ? "아이디나 비밀번호가 맞지 않아요. 다시 적어 주세요." : e.code === "rate_limited" ? `여러 번 틀려서 잠시 막혔어요. ${e.retry_after_sec ? Math.ceil(e.retry_after_sec / 60) + "분 뒤에" : "조금 뒤에"} 다시 해 주세요.` : errorText(e));
        err.hidden = false;
      } finally { btn.disabled = false; }
    });
    BM.api("GET", "/api/auth/demo-accounts", undefined, { noRedirect: true }).then((r) => {
      const list = (r.accounts || []).filter((a) => a.role === role);
      if (!list.length) return;
      const box = mount.querySelector("[data-demo]"); box.hidden = false;
      box.querySelector("[data-demo-list]").innerHTML = list.map((a) => `<button type="button" class="bm-btn" data-demo-user="${esc(a.user_id)}">${esc(a.display_name)}</button>`).join("");
      box.querySelectorAll("[data-demo-user]").forEach((b) => b.addEventListener("click", async () => {
        try {
          const me = await act(b, () => BM.api("POST", "/api/auth/demo-login", { user_id: Number(b.dataset.demoUser) }, { noRedirect: true }));
          if (me.user.role !== role) return wrongRole(mount, me, role);
          onReady(me);
        } catch (e) { /* 토스트로 알림 */ }
      }));
    }).catch(() => { /* 데모 로그인이 꺼져 있으면 404 — 숨긴 채로 둔다 */ });
  }

  /* 이벤트 폴링(계약 8절): 먼저 after 없이 불러 last_id 를 받고, 그다음 화면을 읽는다. 실패하면 onStatus(false). */
  function events({ onEvents, onStatus }) {
    let last = null, timer = null, interval = 3000, stopped = false, fails = 0;
    async function tick() {
      if (stopped) return;
      if (document.hidden) { timer = setTimeout(tick, interval); return; }
      try {
        let more = true;
        while (more) {
          const r = await BM.api("GET", "/api/events" + (last == null ? "" : "?after=" + last), undefined, { noRedirect: true });
          const first = last == null;
          if (r.poll_interval_ms) interval = Math.min(5000, Math.max(3000, r.poll_interval_ms));
          if (r.last_id != null) last = r.last_id; else if (first) last = 0;
          if (!first && r.events && r.events.length) onEvents(r.events);
          more = !first && !!r.has_more;
        }
        if (fails) onStatus(true);
        fails = 0;
      } catch (e) {
        fails += 1;
        if (fails >= 2 || e.status === 0) onStatus(false, e);
        if (e.status === 401 && BM.onAuthRequired) { stopped = true; BM.onAuthRequired(e); return; }
      }
      timer = setTimeout(tick, interval);
    }
    const ready = tick();
    return { ready, stop() { stopped = true; clearTimeout(timer); } };
  }

  window.UI = { esc, icon, badge, TEST_BADGE, stateError, stateEmpty, stateLoading, load, sheet, confirm, act, errorText, isNotReady,
    field, selectField, switchField, val, numOrNull, kstDate, addDays, kstFull, mask, tabs, segment, boot, logout, events };
})();
