/* 밥마중 v6 — 해시 라우터와 화면 틀 (일반·보호자 공용, T030)
 * 화면 정의(def): { title, load(ctx), render(ctx) → Raw, actions{이름: fn(el, ev, ctx)}, forms{이름: fn(form, ev, ctx)},
 *                   changes{이름: fn(el, ev, ctx)}, onEvent(evs, ctx), after(ctx), nav }
 * 버튼은 data-act="이름", 폼은 data-form="이름", 바뀜은 data-change="이름". */
import { html, raw, errorState, skeleton, parseHash, $ } from "./bm-ui.js";

/* 실패해도 다른 구역은 그리기 위한 도우미 */
export async function settle(p) {
  try { return { ok: true, data: await p }; } catch (err) { return { ok: false, err }; }
}

export function createRouter({ view, routes, onRoute }) {
  let token = 0;
  let current = null;

  function match(parts) {
    for (const [pattern, factory] of routes) {
      const pp = pattern.split("/").filter(Boolean);
      if (pp.length !== parts.length) continue;
      const params = {};
      let ok = true;
      pp.forEach((p, i) => {
        if (p.startsWith(":")) params[p.slice(1)] = decodeURIComponent(parts[i]);
        else if (p !== parts[i]) ok = false;
      });
      if (ok) return { factory, params, pattern };
    }
    return null;
  }

  async function show({ keepScroll = false } = {}) {
    const my = ++token;
    const { parts, query, path } = parseHash();
    const m = match(parts) || match(["404"]);
    const def = m.factory(m.params, query);
    const ctx = { params: m.params, query, path, def, view, state: {}, error: null };
    ctx.reload = () => run(ctx, true);
    ctx.rerender = () => paint(ctx, true);
    ctx.alive = () => my === token;
    current = ctx;
    if (onRoute) onRoute(ctx);
    document.title = (def.title ? def.title + " · " : "") + "밥마중";
    await run(ctx, keepScroll, true);
  }

  async function run(ctx, keepScroll, first = false) {
    const t = setTimeout(() => { if (first && ctx.alive()) view.innerHTML = String(def_loading(ctx)); }, 250);
    ctx.error = null;
    try { if (ctx.def.load) await ctx.def.load(ctx); }
    catch (err) { ctx.error = err; }
    clearTimeout(t);
    if (!ctx.alive()) return;
    paint(ctx, keepScroll, first);
  }
  function def_loading(ctx) { return ctx.def.loading ? ctx.def.loading(ctx) : html`<div class="bm-page-pad">${skeleton(3)}</div>`; }

  function paint(ctx, keepScroll, first = false) {
    const y = window.scrollY;
    const focusId = document.activeElement && document.activeElement.id;
    const focusAct = document.activeElement && document.activeElement.dataset && document.activeElement.dataset.act;
    let out;
    if (ctx.error && !ctx.def.renderError) out = html`<h1 class="bm-sr-only">${ctx.def.title || "밥마중"}</h1>${errorState(ctx.error)}`;
    else out = ctx.def.render(ctx);
    view.innerHTML = String(out);
    if (ctx.def.after) ctx.def.after(ctx);
    if (keepScroll) {
      window.scrollTo(0, y);
      const f = (focusId && document.getElementById(focusId)) || (focusAct && view.querySelector(`[data-act="${focusAct}"]`));
      if (f) f.focus({ preventScroll: true });
    } else if (first) {
      window.scrollTo(0, 0);
      const h1 = $("h1", view);
      if (h1) { h1.setAttribute("tabindex", "-1"); h1.focus({ preventScroll: true }); }
    }
  }

  view.addEventListener("click", async (ev) => {
    const el = ev.target.closest("[data-act]");
    if (!el || !current || !view.contains(el)) return;
    const name = el.dataset.act;
    const fn = (current.def.actions || {})[name];
    if (fn) { ev.preventDefault(); await fn(el, ev, current); }
    else if (name === "retry") { ev.preventDefault(); current.reload(); }
  });
  view.addEventListener("submit", async (ev) => {
    const form = ev.target.closest("form[data-form]");
    if (!form || !current) return;
    ev.preventDefault();
    const fn = (current.def.forms || {})[form.dataset.form];
    if (fn) await fn(form, ev, current);
  });
  view.addEventListener("change", async (ev) => {
    const el = ev.target.closest("[data-change]");
    if (!el || !current) return;
    const fn = (current.def.changes || {})[el.dataset.change];
    if (fn) await fn(el, ev, current);
  });
  window.addEventListener("hashchange", () => show());

  return {
    start: show,
    current: () => current,
    event(evs) { if (current && current.def.onEvent) current.def.onEvent(evs, current); },
    refresh() { if (current) current.reload(); },
  };
}
export { raw };
