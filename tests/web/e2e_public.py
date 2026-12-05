"""공개 주소로 전체 흐름 확인: 어르신 추천 주문 → 보호자 승인·테스트 결제 → 가게 접수·조리 → 테스트 배달 → 도착."""
import sys, json, uuid, httpx
U = sys.argv[1].rstrip("/")
def cli(slot):
    return httpx.Client(base_url=U, headers={"Origin": U, "X-BM-Slot": slot}, timeout=30, follow_redirects=False)
def j(r):
    try: return r.json()
    except Exception: return {"_text": r.text[:200]}
def call(c, m, p, body=None, idem=False):
    h = {"Idempotency-Key": str(uuid.uuid4())} if idem else {}
    r = c.request(m, p, json=body, headers=h); d = j(r)
    print(f"{r.status_code} {m} {p}", "" if r.status_code < 400 else json.dumps(d, ensure_ascii=False)[:300]); return r.status_code, d
pub = cli("app")
_, acc = call(pub, "GET", "/api/auth/demo-accounts")
by = {}
for a in acc["accounts"]: by.setdefault(a["role"], a)
print({k: v["display_name"] for k, v in by.items()})
sen, gua, mer = cli("senior"), cli("guardian"), cli("merchant")
call(sen, "POST", "/api/auth/demo-login", {"user_id": by["senior"]["user_id"]})
call(gua, "POST", "/api/auth/demo-login", {"user_id": by["guardian"]["user_id"]})
call(mer, "POST", "/api/auth/demo-login", {"user_id": by["merchant"]["user_id"]})
_, rec = call(sen, "GET", "/api/recommendations")
cards = rec.get("cards", []); print("추천:", [(c.get("name"), c.get("restaurant", {}).get("name")) for c in cards])
call(sen, "POST", "/api/cart/quick", {"menu_id": cards[0]["id"]})
_, od = call(sen, "POST", "/api/orders", {"confirm": True}, idem=True)
o = od.get("order", od); oid = o.get("id"); print("주문", oid, o.get("status"), "next:", json.dumps(od.get("next"), ensure_ascii=False))
_, ap = call(gua, "GET", "/api/approvals?status=pending")
for a in ap.get("approvals", []):
    _, r = call(gua, "POST", f"/api/approvals/{a['id']}/approve", idem=True); print("승인 next:", json.dumps(r.get("next"), ensure_ascii=False))
_, od = call(sen, "GET", f"/api/orders/{oid}"); print("상태:", od["order"]["status"], od["order"].get("payment_status"))
json.dump({"order_id": oid}, open("/tmp/claude-2061/e2e_state.json", "w"))
