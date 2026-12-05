/* 밥마중 v6 — 일반 사용자 화면(/app/) 진입점 (T030). 화면 목록: docs/06_screen_specs.md 1절 G-01~G-14 */
import { bootShell } from "./shell.js";
import { shopRoutes } from "./shop.js";

const NAV = [
  { key: "home", label: "홈", icon: "home", href: "#/" },
  { key: "search", label: "찾기", icon: "search", href: "#/list" },
  { key: "orders", label: "주문", icon: "orders", href: "#/orders" },
  { key: "fav", label: "찜", icon: "heart", href: "#/favorites" },
  { key: "my", label: "내 정보", icon: "user", href: "#/my" },
];
function navKey(path) {
  const p = path.split("/").filter(Boolean)[0] || "";
  if (!p) return "home";
  if (["search", "list", "store", "menu", "cart", "checkout"].includes(p)) return "search";
  if (["orders", "order", "pay", "review"].includes(p)) return "orders";
  if (p === "favorites") return "fav";
  if (p === "notifications") return "";
  return "my";
}
bootShell({
  role: "general", nav: NAV, navKey,
  buildRoutes: (S) => shopRoutes(S).map(([pat, f]) => [pat === "__home" ? "" : pat, f]),
});
if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});
