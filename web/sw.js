/* 밥마중 v6 서비스 워커 (T030, frontend-engineer)
 * - 화면 껍데기(HTML·CSS·JS·아이콘)만 저장해 두고, 연결이 끊기면 "오프라인 안내 화면"을 보인다.
 * - /api/ 응답(주문·결제·한도·개인정보)은 절대 저장하지 않는다. 늘 서버에 묻는다(판단은 서버가 한다).
 * - 화면 파일은 "네트워크 먼저, 안 되면 저장본" — 개발 중 바뀐 화면이 바로 보이게. */
const VERSION = "bm-v6-shell-2";
const SHELL = [
  "/", "/index.html", "/manifest.webmanifest",
  "/shared/tokens.css", "/shared/components.css", "/shared/api.js", "/shared/session-guard.js", "/shared/icons/sprite.svg", "/shared/brand/logo-mark.svg",
  "/shared/illust/error.svg", "/shared/illust/empty.svg", "/shared/illust/rest.svg",
  "/app/", "/app/index.html", "/app/app.css", "/app/bm-ui.js", "/app/router.js", "/app/shell.js", "/app/shop.js", "/app/main.js",
  "/guardian/", "/guardian/index.html", "/guardian/main.js", "/app/pwa/icon-192.png",
];
const OFFLINE_HTML = `<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>연결이 끊겼어요 · 밥마중</title><link rel="stylesheet" href="/shared/tokens.css"><link rel="stylesheet" href="/shared/components.css"></head>
<body><p class="bm-teststrip">테스트 서비스예요. 실제 결제와 배달은 이루어지지 않아요.</p>
<main class="bm-page bm-page--phone"><div class="bm-state" role="alert"><img class="bm-state__art" src="/shared/illust/error.svg" alt="" width="240" height="180">
<h1 class="bm-state__title">연결이 끊겼어요</h1><p class="bm-state__desc">인터넷 연결을 확인하고 다시 해 주세요. 연결이 없을 때는 주문·결제·승인을 할 수 없어요. 이미 넣은 주문은 그대로예요.</p>
<button type="button" class="bm-btn bm-btn--primary" onclick="location.reload()">다시 해 보기</button></div></main></body></html>`;

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(VERSION).then((c) => Promise.all(SHELL.map((u) => c.add(new Request(u, { cache: "reload" })).catch(() => null)))).then(() => self.skipWaiting()));
});
self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys().then((ks) => Promise.all(ks.filter((k) => k.startsWith("bm-v6-") && k !== VERSION).map((k) => caches.delete(k)))).then(() => self.clients.claim()));
});
self.addEventListener("fetch", (e) => {
  const req = e.request;
  const url = new URL(req.url);
  if (req.method !== "GET" || url.origin !== location.origin) return;
  if (url.pathname.startsWith("/api/") || url.pathname.startsWith("/ws/") || url.pathname.startsWith("/mockpg/") || url.pathname === "/healthz") return; // 저장하지 않는다
  e.respondWith((async () => {
    try {
      const res = await fetch(req);
      if (res.ok && res.type === "basic") { const c = await caches.open(VERSION); c.put(req, res.clone()); }
      return res;
    } catch (err) {
      const hit = await caches.match(req, { ignoreSearch: req.mode === "navigate" });
      if (hit) return hit;
      if (req.mode === "navigate") return new Response(OFFLINE_HTML, { headers: { "Content-Type": "text/html; charset=utf-8" } });
      return new Response("", { status: 504, statusText: "offline" });
    }
  })());
});
