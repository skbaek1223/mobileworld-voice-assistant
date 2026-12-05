"""공개 주소: 아이(하늘) 간편 주문 → 바로 결제 → 가게·테스트 배달 → 도착 → 1분 뒤 별점 요청 → 별 5개."""
import sys, json, uuid, time, httpx
U = sys.argv[1].rstrip("/")
def cli(slot): return httpx.Client(base_url=U, headers={"Origin": U, "X-BM-Slot": slot}, timeout=30)
def call(c, m, p, body=None, idem=False):
    r = c.request(m, p, json=body, headers={"Idempotency-Key": str(uuid.uuid4())} if idem else {})
    try: d = r.json()
    except Exception: d = {}
    print(r.status_code, m, p, "" if r.status_code < 400 else json.dumps(d, ensure_ascii=False)[:200]); return d
acc = call(cli("app"), "GET", "/api/auth/demo-accounts")["accounts"]
uid = lambda name: [a for a in acc if a["display_name"] == name][0]["user_id"]
kid, mer = cli("child"), cli("merchant")
call(kid, "POST", "/api/auth/demo-login", {"user_id": uid("하늘")})
call(mer, "POST", "/api/auth/demo-login", {"user_id": [a for a in acc if a["role"] == "merchant"][0]["user_id"]})
cards = call(kid, "GET", "/api/recommendations").get("cards", [])
print("아이 추천:", [(c["name"], c.get("reason")) for c in cards])
call(kid, "POST", "/api/cart/quick", {"menu_id": cards[0]["id"]})
d = call(kid, "POST", "/api/orders", {"confirm": True}, idem=True); oid = d["order"]["id"]
print("주문", oid, d["order"]["status"], "next:", d.get("next"))
for p in ["accept", "start-cooking", "ready"]: call(mer, "POST", f"/api/merchant/orders/{oid}/{p}", {"prep_minutes": 10} if p == "accept" else {})
for to in ["requested", "assigned", "picked_up", "delivered"]: call(mer, "POST", f"/api/delivery/test/orders/{oid}/advance", {"to": to})
for i in range(10):
    time.sleep(15); pend = call(kid, "GET", "/api/reviews/pending").get("reviews") or call(kid, "GET", "/api/reviews/pending")
    items = pend if isinstance(pend, list) else pend.get("orders", pend.get("pending", []))
    if items: print("별점 요청 도착:", json.dumps(items, ensure_ascii=False)[:200]); break
call(kid, "POST", f"/api/orders/{oid}/review", {"rating": 5})
