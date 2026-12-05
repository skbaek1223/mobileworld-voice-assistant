#!/usr/bin/env python3
"""기존 밥마중(v5) 자료를 v6 DB 로 가져온다. 여러 번 돌려도 결과가 같다(있으면 고치고 없으면 넣는다).

  .venv/bin/python scripts/import_legacy.py                     # (가) 기준·시드 자료만
  .venv/bin/python scripts/import_legacy.py --v5-db 경로.db     # (나) v5 프로토타입 백엔드의 SQLite
  .venv/bin/python scripts/import_legacy.py --family-json 경로.json --guardian 아이디   # (다) 음성 서버의 family.json

(가) legacy/running_app_1116/data 의 메뉴 12개·영양·건강 기준 → 데모 음식점, data/ 의 조사 음식점 → candidate, 데모 가족.
(나) guardians → 사용자(보호자) / families → 가족 + 어르신 구성원 / settings → 주소·호칭·개인화 항목 / orders → 주문 기록
     / platform_calls → 배달 어댑터 호출 기록.
(다) {"settings": {...}, "orders": [...]} 한 가족 분을 --guardian 으로 지정한 보호자의 가족으로 넣는다.

옮기지 않는 것과 이유
  - 가족 번호(6자리): 예전에는 어르신의 로그인 수단이었다. v6 에서는 쓰지 않는다 → 보호자가 초대 번호를 새로 발급해야 한다.
  - 어르신 연결 상태: 가져온 구성원은 'invited' 다. 본인이 기기에서 연결을 받아들여야 보호자가 볼 수 있다(PR-12).
  - 세션: 다시 로그인해야 한다.  - 결제 표시값("가상 카드 A/B")·배달앱 선택: v6 에 대응하는 것이 없다.
  - 비밀번호: 해시를 그대로 옮긴다(PBKDF2). 로그인에 성공하면 그때 새 방식(scrypt)으로 바뀐다.
  - 가져온 주문: 결제 기록이 없는 옛 기록이다(legacy_ref 가 있다). 상태는 취소면 canceled, 아니면 delivered 로 둔다.
2026-12-04 기준으로 (나)(다)에 넣을 실제 사용자 자료는 없다(docs/00_existing_system_analysis.md 5.2). 검증은 테스트용 가짜 DB 로 한다.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app import seed  # noqa: E402
from app.core import clock, config, db, security  # noqa: E402
from app.core.db import tx  # noqa: E402
from app.services import auth, family  # noqa: E402

COUNT_TABLES = ("users", "families", "family_members", "restaurants", "menus", "menu_nutrition", "health_conditions",
                "addresses", "profile_items", "orders", "order_items", "order_status_history", "delivery_adapter_calls")


def ms_iso(ms) -> str:
    return clock.iso(datetime.fromtimestamp(int(ms) / 1000, tz=timezone.utc))


def counts(conn) -> dict:
    return {t: conn.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in COUNT_TABLES}


def _loads(v):
    if isinstance(v, (list, dict)):
        return v
    try:
        return json.loads(v) if v else []
    except (TypeError, ValueError):
        return []


def import_family_bundle(conn, st, *, guardian_user_id: int, parent_name: str, settings: dict | None, orders: list, source: str) -> dict:
    """한 가족 분(어르신 1명)의 설정·주문을 넣는다. settings·orders 는 옛 앱의 모양(camelCase)."""
    out = {"member_created": 0, "address": 0, "profile_items": 0, "orders": 0}
    g = auth.get_user(conn, guardian_user_id)
    fid = family.ensure_family(conn, guardian_user_id, g["display_name"])
    name = (parent_name or (settings or {}).get("parentName") or "어머니").strip()
    m = conn.execute(
        """SELECT m.* FROM family_members m JOIN users u ON u.id = m.user_id
           WHERE m.family_id = ? AND m.member_role = 'senior' AND u.display_name = ? AND m.status <> 'unlinked'""", (fid, name)).fetchone()
    now = clock.now_iso()
    if m:
        senior, mid = m["user_id"], m["id"]
    else:
        senior = auth.create_user(conn, st, role="senior", display_name=name, managed=True, is_demo=bool(g["is_demo"]))
        mid = conn.execute(
            """INSERT INTO family_members(family_id, user_id, member_role, relation_label, status, created_by_user_id, created_at, updated_at)
               VALUES (?,?, 'senior', ?, 'invited', ?, ?, ?)""", (fid, senior, name, guardian_user_id, now, now)).lastrowid
        out["member_created"] = 1
    if settings:
        if settings.get("guardianTitle"):
            conn.execute("UPDATE family_members SET guardian_title = ? WHERE id = ? AND guardian_title IS NULL", (settings["guardianTitle"], mid))
        addr = str(settings.get("address") or "").strip()
        if addr and not conn.execute("SELECT 1 FROM addresses WHERE user_id = ? AND detail = ?", (senior, addr)).fetchone():
            # 옛 주소는 글자 한 줄이라 동을 모른다 → 구·동은 비워 두고 상세 주소에 그대로 넣는다(서비스 지역: 모름 = 준비 지역).
            #  보호자가 새 화면에서 동을 골라 다시 저장해야 배달 주문이 된다.
            conn.execute(
                """INSERT INTO addresses(user_id, label, detail, service_area_id, is_default, is_demo, created_by_user_id, created_at, updated_at)
                   VALUES (?, '집', ?, ?, 1, ?, ?, ?, ?)""",
                (senior, addr, seed.service_area_in_text(conn, addr), int(g["is_demo"]), guardian_user_id, now, now))
            out["address"] = 1
        # 선호·제한은 "보호자가 예전에 넣은 값"이라 출처를 import_legacy, 확인 상태를 unconfirmed 로 둔다
        for kind, key in (("allergy", "allergies"), ("health_condition", "healthConditions"), ("required_tag", "requiredTags"),
                          ("category_pref", "preferredCategories"), ("tag_pref", "preferredTags")):
            for v in _loads(settings.get(key)):
                out["profile_items"] += seed.put_profile_item(conn, senior, kind, str(v), True, source="import_legacy",
                                                              confirm_status="unconfirmed", by_user_id=guardian_user_id)
    demo = conn.execute("SELECT id FROM restaurants WHERE external_ref = ?", (seed.DEMO_RESTAURANT_REF,)).fetchone()
    for o in orders or []:
        ref = f"{source}:{o['id']}"
        if not demo or conn.execute("SELECT 1 FROM orders WHERE legacy_ref = ?", (ref,)).fetchone():
            continue
        menu = conn.execute("SELECT id, food_category FROM menus WHERE restaurant_id = ? AND code = ?", (demo["id"], o.get("menuId"))).fetchone()
        by_guardian = o.get("orderedBy") == "guardian"
        created = ms_iso(o["createdAt"])
        cancelled_at = o.get("cancelledAt") or (o["createdAt"] if o.get("cancelled") else None)
        status = "canceled" if cancelled_at else "delivered"
        price = int(o["price"])
        oid = conn.execute(
            """INSERT INTO orders(public_id, user_id, placed_by_user_id, ordered_by, family_id, payer_user_id, restaurant_id, fulfillment, status,
                                  status_changed_at, items_amount, delivery_fee, discount_amount, total_amount, address_snapshot, snapshot_hash,
                                  canceled_at, cancel_reason_code, acknowledged_at, legacy_ref, created_at, updated_at)
               VALUES (?,?,?,?,?,?,?, 'delivery', ?,?,?,0,0,?,?,?,?,?,?,?,?,?)""",
            (security.new_public_id("ord"), senior, guardian_user_id if by_guardian else senior, "guardian" if by_guardian else "self",
             fid, guardian_user_id, demo["id"], status, ms_iso(cancelled_at) if cancelled_at else created, price, price, o.get("address"),
             "legacy", ms_iso(cancelled_at) if cancelled_at else None, "import_legacy" if cancelled_at else None,
             ms_iso(o["acknowledgedAt"]) if o.get("acknowledgedAt") else None, ref, created, now)).lastrowid
        conn.execute(
            """INSERT INTO order_items(order_id, menu_id, menu_name, food_category, unit_price, quantity, options_amount, line_amount)
               VALUES (?,?,?,?,?,1,0,?)""",
            (oid, menu["id"] if menu else None, o.get("menuName") or "", o.get("category") or (menu["food_category"] if menu else None), price, price))
        conn.execute(
            "INSERT INTO order_status_history(order_id, from_status, to_status, actor_type, reason_code, note, created_at) VALUES (?, NULL, ?, 'system', 'import_legacy', ?, ?)",
            (oid, status, "옛 기록을 가져옴(상태는 시간 계산이던 것을 최종 상태로 적음)", created))
        out["orders"] += 1
    return out


def import_v5_db(conn, st, path: Path) -> dict:
    src = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    src.row_factory = sqlite3.Row
    out = {"guardians": 0, "families": 0, "orders": 0, "profile_items": 0, "adapter_calls": 0}
    try:
        for gr in src.execute("SELECT * FROM guardians ORDER BY created_at, id"):
            login_id = auth.norm_login_id(gr["id"])
            u = conn.execute("SELECT id FROM users WHERE login_id = ?", (login_id,)).fetchone()
            if u:
                gid = u["id"]                      # 이미 있는 계정(예: 데모 계정)은 덮어쓰지 않는다
            else:
                ph = "pbkdf2_sha256$%d$%s$%s" % (gr["hash_iter"], gr["password_salt"], gr["password_hash"])
                gid = auth.create_user(conn, st, role="guardian", display_name=gr["name"], login_id=login_id, password_hash=ph, is_demo=bool(gr["is_demo"]))
                conn.execute("UPDATE users SET created_at = ? WHERE id = ?", (ms_iso(gr["created_at"]), gid))
                out["guardians"] += 1
            family.ensure_family(conn, gid, gr["name"])
            for fr in src.execute("SELECT * FROM families WHERE guardian_id = ?", (gr["id"],)):
                sr = src.execute("SELECT * FROM settings WHERE family_code = ?", (fr["code"],)).fetchone()
                settings = None
                if sr:
                    settings = {"parentName": sr["parent_name"], "guardianTitle": sr["guardian_title"], "address": sr["address"],
                                "allergies": sr["allergies"], "healthConditions": sr["health_conditions"], "requiredTags": sr["required_tags"],
                                "preferredCategories": sr["preferred_categories"], "preferredTags": sr["preferred_tags"]}
                orders = [{"id": o["id"], "menuId": o["menu_id"], "menuName": o["menu_name"], "category": o["category"], "price": o["price"],
                           "address": o["address"], "orderedBy": o["ordered_by"], "createdAt": o["created_at"],
                           "cancelledAt": o["cancelled_at"], "acknowledgedAt": o["acknowledged_at"]}
                          for o in src.execute("SELECT * FROM orders WHERE family_code = ? ORDER BY created_at", (fr["code"],))]
                r = import_family_bundle(conn, st, guardian_user_id=gid, parent_name=fr["parent_name"], settings=settings, orders=orders, source="v5")
                out["families"] += r["member_created"]
                out["orders"] += r["orders"]
                out["profile_items"] += r["profile_items"]
        if not conn.execute("SELECT 1 FROM delivery_adapter_calls WHERE adapter LIKE 'legacy:%'").fetchone():
            for c in src.execute("SELECT * FROM platform_calls ORDER BY seq"):
                conn.execute("INSERT INTO delivery_adapter_calls(adapter, op, request_json, response_json, ok, created_at) VALUES (?,?,?,?,1,?)",
                             ("legacy:" + c["platform"], c["op"], c["request_json"], c["response_json"], ms_iso(c["at"])))
                out["adapter_calls"] += 1
    finally:
        src.close()
    return out


def import_family_json(conn, st, path: Path, guardian_login: str) -> dict:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    u = conn.execute("SELECT id FROM users WHERE login_id = ? AND role = 'guardian'", (auth.norm_login_id(guardian_login),)).fetchone()
    if not u:
        raise SystemExit(f"보호자 계정을 찾을 수 없습니다: {guardian_login}")
    s = data.get("settings")
    if not s and not data.get("orders"):           # 비어 있는 파일(지금 배포 서버의 상태)이면 아무것도 만들지 않는다
        return {"member_created": 0, "address": 0, "profile_items": 0, "orders": 0}
    return import_family_bundle(conn, st, guardian_user_id=u["id"], parent_name=(s or {}).get("parentName") or "어머니",
                                settings=s, orders=data.get("orders") or [], source="voice")


def run(st, *, v5_db: Path | None = None, family_json: Path | None = None, guardian: str | None = None, demo: bool = True) -> dict:
    conn = db.connect(st.db_path)
    try:
        db.migrate(conn)
        before = counts(conn)
        with tx(conn):
            seed.ensure_service_areas(conn)
            seed.import_health_conditions(conn, st)
        report = {}
        if demo:
            report["seed"] = seed.seed_demo(conn, st)["candidates"]
        with tx(conn):
            if v5_db:
                report["v5_db"] = import_v5_db(conn, st, v5_db)
            if family_json:
                report["family_json"] = import_family_json(conn, st, family_json, guardian or "demo")
        after = counts(conn)
        report["added_rows"] = {t: after[t] - before[t] for t in COUNT_TABLES if after[t] != before[t]}
        report["total_rows"] = after
        return report
    finally:
        conn.close()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--db", help="v6 DB 파일(기본: BM_DB_PATH 또는 var/bapmajung.db)")
    ap.add_argument("--v5-db", type=Path, help="v5 프로토타입 백엔드의 SQLite 파일(읽기 전용으로 연다)")
    ap.add_argument("--family-json", type=Path, help="음성 서버의 family.json")
    ap.add_argument("--guardian", help="--family-json 을 붙일 보호자 아이디(기본 demo)")
    ap.add_argument("--no-demo", action="store_true", help="데모 음식점·데모 계정·조사 음식점은 넣지 않는다")
    a = ap.parse_args()
    st = config.load_settings()
    if a.db:
        st = st.with_(db_path=Path(a.db))
    report = run(st, v5_db=a.v5_db, family_json=a.family_json, guardian=a.guardian, demo=not a.no_demo)
    print(json.dumps(report, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
