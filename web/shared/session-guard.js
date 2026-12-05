/* 세션 만료 전 경고 (접근성 A11, T034).
 * GET /api/me 의 session.{expires_at, idle_expires_at} 중 먼저 오는 시각 5분 전에 안내를 띄운다.
 *  - 안 써서 끝나는 경우(idle): [계속 쓰기] → GET /api/me 로 세션을 늘린다(서버가 1분마다 늘림).
 *  - 무조건 끝나는 시각(expires_at): 늘릴 수 없으니 정직하게 "다시 로그인" 안내. 데모 세션이면 같은 데모 계정으로 다시 들어가기.
 * 사용: <script src="/shared/session-guard.js" defer></script>  (BM = /shared/api.js 뒤에)
 * 판단은 서버 시각이 기준이 아니라 기기 시계 기준이므로 몇 초 어긋날 수 있다. */
(function () {
  "use strict";
  if (window.BMSession) return;
  const WARN_MS = 5 * 60 * 1000;
  let timer = null, host = null, lastMe = null, tickT = null, lastFocus = null;
  const mode = () => document.documentElement.dataset.mode || "general";
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  function deadline(me) {
    const s = me && me.session; if (!s) return null;
    const abs = s.expires_at ? Date.parse(s.expires_at) : Infinity;
    const idle = s.idle_expires_at ? Date.parse(s.idle_expires_at) : Infinity;
    const at = Math.min(abs, idle);
    if (!isFinite(at)) return null;
    return { at, absolute: abs <= idle, kind: s.kind };
  }
  function close() {
    if (host) { host.remove(); host = null; }
    clearInterval(tickT);
    if (lastFocus && document.contains(lastFocus)) lastFocus.focus();
  }
  function minutesLeft(at) { return Math.max(0, Math.ceil((at - Date.now()) / 60000)); }
  function open(d) {
    if (host) return;
    lastFocus = document.activeElement;
    const child = mode() === "child";
    const title = child ? "곧 다시 들어와야 해요" : "곧 자동으로 로그아웃돼요";
    const left = () => `${minutesLeft(d.at)}분쯤 뒤에`;
    const demoRelogin = d.absolute && d.kind === "demo" && lastMe && lastMe.user && lastMe.user.id != null;
    const desc = d.absolute
      ? (demoRelogin ? `<span data-left>${left()}</span> 데모 사용 시간이 끝나요. [계속 쓰기]를 누르면 같은 데모 계정으로 다시 들어가요.`
                     : `<span data-left>${left()}</span> 로그인 시간이 끝나요. 이 시간은 늘릴 수 없어서, 끝나면 다시 로그인해 주세요. 하던 일은 그 전에 마쳐 주세요.`)
      : `<span data-left>${left()}</span> 쓰지 않은 시간이 길어서 로그아웃돼요. 계속 쓰시려면 [계속 쓰기]를 눌러 주세요.`;
    const canContinue = !d.absolute || demoRelogin;
    host = document.createElement("div");
    host.className = "bm-sheet-host bm-session-warn";
    host.innerHTML = `<div class="bm-sheet bm-sheet--dialog" role="alertdialog" aria-modal="true" aria-labelledby="bm-sw-t" aria-describedby="bm-sw-d">
      <h2 class="bm-sheet__title" id="bm-sw-t">${esc(title)}</h2><p class="bm-sheet__desc" id="bm-sw-d">${desc}</p>
      <p class="bm-sheet__desc" data-err role="alert" hidden></p>
      <div class="bm-actions">${canContinue ? '<button type="button" class="bm-btn bm-btn--primary bm-btn--block" data-sw="keep">계속 쓰기</button>' : ""}
      <button type="button" class="bm-btn bm-btn--block" data-sw="close">${canContinue ? "닫기" : "알겠어요"}</button></div></div>`;
    document.body.appendChild(host);
    tickT = setInterval(() => { const el = host && host.querySelector("[data-left]"); if (el) el.textContent = left(); }, 15000);
    host.addEventListener("click", async (e) => {
      const b = e.target.closest("[data-sw]"); if (!b) return;
      if (b.dataset.sw === "close") { close(); return; }
      b.disabled = true; b.classList.add("is-loading");
      try {
        let me;
        if (d.absolute && demoRelogin) me = await BM.api("POST", "/api/auth/demo-login", { user_id: lastMe.user.id }, { noRedirect: true });
        else me = await BM.api("GET", "/api/me", undefined, { noRedirect: true });
        close(); watch(me);
        if (BM.toast) BM.toast("계속 쓸 수 있어요");
      } catch (err) {
        b.disabled = false; b.classList.remove("is-loading");
        const p = host && host.querySelector("[data-err]");
        if (p) { p.hidden = false; p.textContent = err.status === 401 ? "이미 로그아웃됐어요. 다시 로그인해 주세요." : (err.message || "다시 눌러 주세요."); }
      }
    });
    const f = host.querySelector("button"); if (f) f.focus();
  }
  /* 정해진 때가 되면: 무조건 끝나는 시각이면 바로 안내. 안 써서 끝나는 시각이면, 화면이 보이는 중에는
     폴링이 세션을 늘리고 있으니 /api/me 를 다시 읽어 새 시각으로 다시 잡고, 화면이 가려져 있으면 안내를 띄운다
     (가려진 동안 불필요하게 세션을 늘리지 않으려고 이때는 서버를 부르지 않는다). */
  function due() {
    const d = deadline(lastMe); if (!d) return;
    if (d.at <= Date.now()) return;
    if (d.at - Date.now() > WARN_MS) { schedule(); return; }
    if (d.absolute || document.hidden) { open(d); return; }
    refresh(true);
  }
  function schedule() {
    clearTimeout(timer);
    const d = deadline(lastMe); if (!d) return;
    const wait = d.at - WARN_MS - Date.now();
    if (wait <= 0) { if (d.at > Date.now()) open(d); return; }
    timer = setTimeout(due, Math.min(wait, 2147483000));
  }
  async function refresh(fromDue) {
    try { lastMe = await BM.api("GET", "/api/me", undefined, { noRedirect: true }); }
    catch (e) { return; }
    if (fromDue) { const d = deadline(lastMe); if (d && d.at - Date.now() <= WARN_MS) { open(d); return; } }
    schedule();
  }
  function watch(me) { if (me) { lastMe = me; schedule(); } else refresh(); }
  window.BMSession = { watch, check: (me) => { lastMe = me; const d = deadline(me); if (d && d.at - Date.now() <= WARN_MS && d.at > Date.now()) open(d); else schedule(); return d; }, close };
  const start = () => { if (window.BM) refresh(); };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start); else start();
})();
