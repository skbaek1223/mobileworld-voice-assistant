"""기준 데이터와 데모 데이터 넣기. 여러 번 돌려도 같은 결과가 된다(있으면 고치고 없으면 넣는다).

- 항상: 서비스 지역(안암), 건강 조건 표(옛 health_rules.json), 운영자 계정(환경 변수가 있을 때만)
- BM_DEMO_SEED=1 일 때만: 데모 음식점(옛 menus.json 12개 — 직접 만든 메뉴), 데모 가족·계정, 실제 조사 음식점(candidate, 주문 불가)
scripts/import_legacy.py 가 같은 함수를 쓴다.
"""
from __future__ import annotations

import csv
import hashlib
import json
import re
import logging
from pathlib import Path

from .core import clock
from .core.config import Settings
from .core.db import tx
from .services import auth, family

log = logging.getLogger("bapmajung.seed")
DEMO_RESTAURANT_REF = "demo:main"
DEMO_PASSWORD = "demo1234"          # 공개된 데모용 비밀번호(실제 계정에 쓰지 않는다)
DEMO_ADDRESS = ("성북구", "안암동", "(데모 주소) 101동 101호")
# 서비스 지역 = 허용 행정동 목록(D24). 운영자가 표(service_areas)에서 바꿀 수 있다.
DEFAULT_SERVICE_DONGS = [("성북구", "안암동"), ("성북구", "종암동"), ("동대문구", "제기동")]
EXTRA_DEMO_SEEDERS: list = []       # 다른 도메인이 데모 데이터를 더할 때: seed.register_demo_seeder(fn) — fn(conn, st, ctx)


def register_demo_seeder(fn) -> None:
    if fn not in EXTRA_DEMO_SEEDERS:
        EXTRA_DEMO_SEEDERS.append(fn)


def _read_json(path: Path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


# ---------------------------------------------------------------- 기준 데이터
def ensure_service_areas(conn) -> int:
    """허용 행정동 목록이 비어 있으면 기본값을 넣는다. 첫 번째(안암동)의 id 를 돌려준다."""
    if not conn.execute("SELECT 1 FROM service_areas").fetchone():
        for sigungu, dong in DEFAULT_SERVICE_DONGS:
            conn.execute("INSERT OR IGNORE INTO service_areas(sigungu, dong, note) VALUES (?,?,?)", (sigungu, dong, "초기 서비스 지역(D24)"))
    return conn.execute("SELECT id FROM service_areas ORDER BY id LIMIT 1").fetchone()["id"]


def service_area_for(conn, sigungu: str | None, dong: str | None) -> int | None:
    """고른 구·동이 허용 목록에 있으면 그 id, 아니면 None(서비스 준비 지역)."""
    r = conn.execute("SELECT id FROM service_areas WHERE active = 1 AND sigungu = ? AND dong = ?",
                     ((sigungu or "").strip(), (dong or "").strip())).fetchone()
    return r["id"] if r else None


def service_area_in_text(conn, address: str | None) -> int | None:
    """조사한 음식점 주소처럼 글자 한 줄일 때: 구와 동 이름이 둘 다 적혀 있으면 그 id. 도로명 주소라 동이 없으면 None(모름)."""
    text = address or ""
    for r in conn.execute("SELECT id, sigungu, dong FROM service_areas WHERE active = 1 ORDER BY id"):
        if r["sigungu"] in text and r["dong"] in text:
            return r["id"]
    return None


def import_health_conditions(conn, st: Settings) -> int:
    p = st.legacy_data_dir / "health_rules.json"
    if not p.exists():
        log.warning("health_rules.json 이 없어 건강 조건 표를 넣지 못했습니다: %s", p)
        return 0
    n = 0
    for i, c in enumerate(_read_json(p).get("conditions", [])):
        conn.execute(
            """INSERT INTO health_conditions(id, label, note, limits_json, require_tags_json, basis, sources_json, sort_order)
               VALUES (?,?,?,?,?,?,?,?)
               ON CONFLICT(id) DO UPDATE SET label = excluded.label, note = excluded.note, limits_json = excluded.limits_json,
                 require_tags_json = excluded.require_tags_json, basis = excluded.basis, sources_json = excluded.sources_json,
                 sort_order = excluded.sort_order""",
            (c["id"], c["label"], c["note"], json.dumps(c.get("limits") or {}, ensure_ascii=False),
             json.dumps(c.get("requireTags") or [], ensure_ascii=False), c.get("basis"),
             json.dumps(c.get("sources") or [], ensure_ascii=False), i))
        n += 1
    return n


def ensure_admin(conn, st: Settings) -> int | None:
    """운영자 계정은 환경 변수(BM_ADMIN_LOGIN_ID, BM_ADMIN_PASSWORD)가 있을 때만 만든다. 이미 있으면 건드리지 않는다."""
    if not (st.admin_login_id and st.admin_password):
        return None
    r = conn.execute("SELECT id FROM users WHERE login_id = ?", (st.admin_login_id,)).fetchone()
    if r:
        return r["id"]
    if auth.check_password_rules(st.admin_password, st.admin_login_id, st) or not auth.LOGIN_ID_RE.fullmatch(st.admin_login_id):
        log.error("운영자 계정을 만들지 못했습니다: 아이디 또는 비밀번호가 규칙에 맞지 않습니다.")
        return None
    return auth.create_user(conn, st, role="admin", display_name="운영자", login_id=st.admin_login_id, password=st.admin_password)


# ---------------------------------------------------------------- 데모 음식점(옛 메뉴 12개)
DEMO_MENU_IMAGE_DIR = "/shared/img/sample_menus"


def import_demo_restaurant(conn, st: Settings) -> int | None:
    mp, np_ = st.legacy_data_dir / "menus.json", st.legacy_data_dir / "nutrition.json"
    if not mp.exists():
        log.warning("menus.json 이 없어 데모 음식점을 만들지 못했습니다: %s", mp)
        return None
    now = clock.now_iso()
    area = ensure_service_areas(conn)
    r = conn.execute("SELECT id FROM restaurants WHERE external_ref = ?", (DEMO_RESTAURANT_REF,)).fetchone()
    if r:
        rid = r["id"]
    else:
        rid = conn.execute(
            """INSERT INTO restaurants(external_ref, name, status, admin_approved, approved_at, category, service_category, description,
                                       road_address, service_area_id, hours_text, delivery_available, takeout_available, min_order_amount,
                                       delivery_fee, prep_minutes_default, created_at, updated_at)
               VALUES (?,?,'demo',1,?,?,?,?,?,?,?,1,1,?,?,?,?,?)""",
            (DEMO_RESTAURANT_REF, "밥마중 데모 식당", now, "한식", "한식·백반",
             "밥마중이 시연용으로 만든 데모 가게예요. 실제 가게가 아니고, 주문해도 음식이 배달되지 않아요.",
             "서울 성북구 안암동 (데모 주소)", area, "매일 24시간(데모)", 7000, 2000, 15, now, now)).lastrowid
    for wd in range(7):
        conn.execute("INSERT OR IGNORE INTO restaurant_hours(restaurant_id, weekday, open_time, close_time) VALUES (?,?,'00:00','24:00')", (rid, wd))
    nutrition = _read_json(np_).get("menus", {}) if np_.exists() else {}
    cats = {}
    for i, m in enumerate(_read_json(mp)):
        c = m["category"]
        if c not in cats:
            conn.execute("INSERT OR IGNORE INTO menu_categories(restaurant_id, name, sort_order) VALUES (?,?,?)", (rid, c, len(cats)))
            cats[c] = conn.execute("SELECT id FROM menu_categories WHERE restaurant_id = ? AND name = ?", (rid, c)).fetchone()["id"]
        vals = (cats[c], m["name"], m.get("description"), m["price"], c, json.dumps(m.get("nutritionTags") or [], ensure_ascii=False),
                json.dumps(m.get("allergens") or [], ensure_ascii=False), 0 if m.get("available") is False else 1, i, now)
        ex = conn.execute("SELECT id FROM menus WHERE restaurant_id = ? AND code = ?", (rid, m["id"])).fetchone()
        if ex:
            mid = ex["id"]
            conn.execute(
                """UPDATE menus SET category_id = ?, name = ?, description = ?, price = ?, food_category = ?, tags_json = ?, allergens_json = ?,
                          allergen_status = 'declared', is_available = ?, sort_order = ?, updated_at = ? WHERE id = ?""", vals + (mid,))
        else:
            mid = conn.execute(
                """INSERT INTO menus(category_id, name, description, price, food_category, tags_json, allergens_json, allergen_status,
                                     is_available, sort_order, updated_at, restaurant_id, code, created_at)
                   VALUES (?,?,?,?,?,?,?,'declared',?,?,?,?,?,?)""", vals + (rid, m["id"], now)).lastrowid
        if re.fullmatch(r"m\d{2}", str(m["id"])):
            # 데모 메뉴 사진(web/shared/img/sample_menus, 출처·라이선스는 credits.json). 실제 그 메뉴 사진이 아닌 '예시 사진'이다.
            # 가게가 사진을 바꿨으면(image_path 가 있으면) 덮어쓰지 않는다.
            conn.execute("UPDATE menus SET image_path = ?, image_is_example = 1 WHERE id = ? AND image_path IS NULL",
                         (f"{DEMO_MENU_IMAGE_DIR}/{m['id']}.jpg", mid))
        n = nutrition.get(m["id"])
        if n:
            conf = n.get("confidence") if n.get("confidence") in ("verified", "medium", "low", "none") else "none"
            conn.execute(
                """INSERT INTO menu_nutrition(menu_id, kcal, sodium_mg, sugars_g, protein_g, potassium_mg, confidence, basis, sources_json, updated_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(menu_id) DO UPDATE SET kcal = excluded.kcal, sodium_mg = excluded.sodium_mg, sugars_g = excluded.sugars_g,
                     protein_g = excluded.protein_g, potassium_mg = excluded.potassium_mg, confidence = excluded.confidence,
                     basis = excluded.basis, sources_json = excluded.sources_json, updated_at = excluded.updated_at""",
                (mid, n.get("kcal"), n.get("sodium_mg"), n.get("sugars_g"), n.get("protein_g"), n.get("potassium_mg"), conf,
                 n.get("basis"), json.dumps(n.get("sources") or [], ensure_ascii=False), now))
        # 옵션 시연용: '정식' 메뉴에 "밥 양" 고르기(데모 데이터)
        if m["name"].endswith("정식") and not conn.execute("SELECT 1 FROM menu_option_groups WHERE menu_id = ?", (mid,)).fetchone():
            gid = conn.execute("INSERT INTO menu_option_groups(menu_id, name, min_select, max_select) VALUES (?, '밥 양', 1, 1)", (mid,)).lastrowid
            for j, (name, delta) in enumerate((("보통", 0), ("적게", 0), ("많이", 1000))):
                conn.execute("INSERT INTO menu_options(group_id, name, price_delta, sort_order) VALUES (?,?,?,?)", (gid, name, delta, j))
    return rid


# ---------------------------------------------------------------- 실제 조사 음식점(candidate)
def _yn(v: str | None):
    v = (v or "").strip().upper()
    return 1 if v.startswith("Y") else 0 if v.startswith("N") else None


def _int(v: str | None):
    v = (v or "").replace(",", "").strip()
    return int(v) if v.isdigit() else None


def _candidate_files(st: Settings) -> tuple[list[Path], list[Path]]:
    """검증을 거친 최종 파일(data/anam_restaurant_candidates.csv)이 있으면 그것을, 없으면 조사 원본(data/raw/)을 쓴다."""
    d = st.research_data_dir
    final_r = d / "anam_restaurant_candidates.csv"
    if final_r.exists():
        fm = d / "anam_menu_candidates.csv"
        return [final_r], ([fm] if fm.exists() else [])
    return sorted((d / "raw").glob("anam_restaurants_*.csv")), sorted((d / "raw").glob("anam_menus_*.csv"))


def import_candidates(conn, st: Settings) -> dict:
    """조사한 실제 음식점을 넣는다(열 설명: data/README.md). 제휴 전이므로 candidate 로만 들어가고 주문할 수 없다(헌장 2-3).
    이미 있는 가게는 조사 칸만 고치고 status·운영자 승인은 건드리지 않는다. 빈칸은 NULL(확인 못 함)로 둔다.
    알레르기·영양 자료는 없으므로 '정보 없음(unknown)'이다."""
    rfiles, mfiles = _candidate_files(st)
    now = clock.now_iso()
    out = {"restaurants": 0, "menus": 0, "files": [p.name for p in rfiles + mfiles]}
    g = lambda row, k: (row.get(k) or "").strip() or None
    ids = {}
    for p in rfiles:
        with open(p, encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                rid_key = (row.get("rid") or "").strip()
                if not rid_key or not g(row, "name"):
                    continue
                ref = "raw:" + rid_key
                status = g(row, "partner_status") or "candidate"
                if status not in ("candidate", "contacted", "onboarding"):     # 파일로는 partner·demo 를 만들 수 없다(운영자 승인 필요)
                    status = "candidate"
                notes = "; ".join(x for x in (g(row, "notes"), ("배달(조사): " + g(row, "delivery_available")) if g(row, "delivery_available") else None) if x)
                vals = (g(row, "name"), g(row, "category"), g(row, "service_category"), g(row, "address"),
                        service_area_in_text(conn, row.get("address")), g(row, "hours"),
                        _yn(row.get("delivery_available")), _yn(row.get("takeout_available")), _int(row.get("min_order")), _int(row.get("delivery_fee")),
                        g(row, "source_url"), g(row, "source_type"), g(row, "second_source_url"), g(row, "verified_date"),
                        g(row, "verify_status") or "미확인", g(row, "area_flag"), notes or None, now)
                ex = conn.execute("SELECT id FROM restaurants WHERE external_ref = ?", (ref,)).fetchone()
                if ex:
                    conn.execute(
                        """UPDATE restaurants SET name = ?, category = ?, service_category = ?, road_address = ?, service_area_id = ?, hours_text = ?,
                                  delivery_available = ?, takeout_available = ?, min_order_amount = ?, delivery_fee = ?, source_url = ?, source_type = ?,
                                  second_source_url = ?, verified_date = ?, verify_status = ?, area_flag = ?, source_notes = ?, updated_at = ?
                           WHERE id = ?""", vals + (ex["id"],))
                    ids[rid_key] = ex["id"]
                else:
                    ids[rid_key] = conn.execute(
                        """INSERT INTO restaurants(name, category, service_category, road_address, service_area_id, hours_text, delivery_available,
                                                   takeout_available, min_order_amount, delivery_fee, source_url, source_type, second_source_url,
                                                   verified_date, verify_status, area_flag, source_notes, updated_at, external_ref, status,
                                                   admin_approved, created_at)
                           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,0,?)""", vals + (ref, status, now)).lastrowid
                out["restaurants"] += 1
    for p in mfiles:
        with open(p, encoding="utf-8-sig", newline="") as f:
            for i, row in enumerate(csv.DictReader(f)):
                rid = ids.get((row.get("rid") or "").strip())
                name = g(row, "menu_name")
                if not rid or not name:
                    continue
                code = "c-" + hashlib.sha1(name.encode("utf-8")).hexdigest()[:10]
                vals = (name, g(row, "description"), _int(row.get("price_krw")), g(row, "source_url"), g(row, "source_type"),
                        g(row, "verified_date"), g(row, "verify_status") or "미확인", g(row, "price_note"), g(row, "notes"), i, now)
                ex = conn.execute("SELECT id FROM menus WHERE restaurant_id = ? AND code = ?", (rid, code)).fetchone()
                if ex:
                    conn.execute("""UPDATE menus SET name = ?, description = ?, price = ?, source_url = ?, source_type = ?, verified_date = ?,
                                           verify_status = ?, price_note = ?, source_notes = ?, sort_order = ?, updated_at = ? WHERE id = ?""",
                                 vals + (ex["id"],))
                else:
                    conn.execute("""INSERT INTO menus(name, description, price, source_url, source_type, verified_date, verify_status, price_note,
                                                      source_notes, sort_order, updated_at, restaurant_id, code, created_at)
                                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", vals + (rid, code, now))
                out["menus"] += 1
    return out


# ---------------------------------------------------------------- 데모 계정·가족
def _demo_user(conn, st: Settings, *, login_id: str, role: str, name: str) -> int:
    r = conn.execute("SELECT id FROM users WHERE login_id = ?", (login_id,)).fetchone()
    if r:
        return r["id"]
    return auth.create_user(conn, st, role=role, display_name=name, login_id=login_id, password=DEMO_PASSWORD, is_demo=True)


def _demo_member(conn, st: Settings, fid: int, guardian_id: int, *, role: str, name: str, relation: str, title: str, band: str | None) -> int:
    r = conn.execute(
        """SELECT m.user_id FROM family_members m JOIN users u ON u.id = m.user_id
           WHERE m.family_id = ? AND u.display_name = ? AND m.member_role = ? AND m.status <> 'unlinked'""", (fid, name, role)).fetchone()
    if r:
        return r["user_id"]
    now = clock.now_iso()
    uid = auth.create_user(conn, st, role=role, display_name=name, child_age_band=band, managed=True, is_demo=True)
    mid = conn.execute(
        """INSERT INTO family_members(family_id, user_id, member_role, relation_label, guardian_title, status, created_by_user_id,
                                      created_at, updated_at, consented_at) VALUES (?,?,?,?,?,'active',?,?,?,?)""",
        (fid, uid, role, relation, title, guardian_id, now, now, now)).lastrowid
    kind, by = ("child_guardian", guardian_id) if role == "child" else ("family_link", uid)
    conn.execute("INSERT INTO consents(user_id, kind, version, granted, given_by_user_id, related_id, created_at) VALUES (?,?,?,1,?,?,?)",
                 (uid, kind, st.privacy_version, by, mid, now))
    return uid


def _demo_address(conn, user_id: int, by: int, area: int) -> None:
    if conn.execute("SELECT 1 FROM addresses WHERE user_id = ? AND is_demo = 1", (user_id,)).fetchone():
        return
    now = clock.now_iso()
    conn.execute(
        """INSERT INTO addresses(user_id, label, sigungu, dong, detail, service_area_id, is_default, is_demo, created_by_user_id, created_at, updated_at)
           VALUES (?, '집', ?, ?, ?, ?, 1, 1, ?, ?, ?)""", (user_id, DEMO_ADDRESS[0], DEMO_ADDRESS[1], DEMO_ADDRESS[2], area, by, now, now))


def put_profile_item(conn, user_id: int, kind: str, key: str, value, *, source: str, confirm_status: str, by_user_id: int | None) -> bool:
    """개인화 항목 하나(같은 종류·이름이 이미 있으면 그대로 둔다). 넣었으면 True."""
    if conn.execute("SELECT 1 FROM profile_items WHERE user_id = ? AND kind = ? AND key = ? AND deleted_at IS NULL", (user_id, kind, key)).fetchone():
        return False
    now = clock.now_iso()
    sensitive = 1 if kind in ("allergy", "health_condition", "dietary_restriction") else 0
    conn.execute(
        """INSERT INTO profile_items(user_id, kind, key, value_json, source, confirm_status, is_sensitive, created_by_user_id,
                                     confirmed_by_user_id, confirmed_at, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
        (user_id, kind, key, json.dumps(value, ensure_ascii=False), source, confirm_status, sensitive, by_user_id,
         by_user_id if confirm_status == "confirmed" else None, now if confirm_status == "confirmed" else None, now, now))
    return True


def _demo_required_consents(conn, st: Settings, uid: int) -> None:
    now = clock.now_iso()
    for kind, ver in (("terms", st.terms_version), ("privacy", st.privacy_version)):
        if not conn.execute("SELECT 1 FROM consents WHERE user_id = ? AND kind = ?", (uid, kind)).fetchone():
            conn.execute("INSERT INTO consents(user_id, kind, version, granted, given_by_user_id, created_at) VALUES (?,?,?,1,?,?)",
                         (uid, kind, ver, uid, now))


def seed_demo_accounts(conn, st: Settings, restaurant_id: int | None) -> dict:
    """데모 가족(보호자 1 + 어르신 2 + 아이 2 — D31), 일반 사용자, 데모 가게 사장님. 모두 지어낸 이름·주소다(is_demo=1).
    데모 운영자(demoadmin)는 BM_DEMO_ADMIN=1 일 때만 만든다 — 진짜 운영자 계정과는 별개다."""
    area = ensure_service_areas(conn)
    demo = {}
    p = st.legacy_data_dir / "demo_accounts.json"
    legacy = _read_json(p) if p.exists() else {}
    g = _demo_user(conn, st, login_id="demo", role="guardian", name=(legacy.get("guardian") or {}).get("name") or "이정민")
    fid = family.ensure_family(conn, g, auth.get_user(conn, g)["display_name"])
    senior = _demo_member(conn, st, fid, g, role="senior", name=(legacy.get("parent") or {}).get("name") or "김순자",
                          relation="어머니", title="따님", band=None)
    senior2 = _demo_member(conn, st, fid, g, role="senior", name="박영호", relation="아버님", title="며느님", band=None)
    kid1 = _demo_member(conn, st, fid, g, role="child", name="하늘", relation="첫째", title="엄마", band="lower_elementary")
    kid2 = _demo_member(conn, st, fid, g, role="child", name="별", relation="둘째", title="엄마", band="preschool")
    general = _demo_user(conn, st, login_id="demouser", role="general", name="박일반")
    merchant = _demo_user(conn, st, login_id="demostore", role="merchant", name="데모 식당 사장님")
    for uid in (g, senior, senior2, kid1, kid2, general):
        _demo_address(conn, uid, g if uid in (senior, senior2, kid1, kid2) else uid, area)
    # S-07: 가입한 계정처럼 로그인 계정(보호자·일반·사장님)에 약관·개인정보 필수 동의 기록을 남긴다(데모 시드가 대신 넣었다는 뜻).
    for uid in (g, general, merchant):
        _demo_required_consents(conn, st, uid)
    if restaurant_id:
        conn.execute("INSERT OR IGNORE INTO restaurant_staff(restaurant_id, user_id, staff_role, created_at) VALUES (?,?, 'owner', ?)",
                     (restaurant_id, merchant, clock.now_iso()))
    # 데모 어르신의 선호·제한(옛 sample_settings.json — 지어낸 값). 건강 정보 동의도 데모로 넣는다(PR-10).
    sp = st.legacy_data_dir / "sample_settings.json"
    if sp.exists():
        s = _read_json(sp)
        if not conn.execute("SELECT 1 FROM consents WHERE user_id = ? AND kind = 'health_info'", (senior,)).fetchone():
            conn.execute("INSERT INTO consents(user_id, kind, version, granted, given_by_user_id, created_at) VALUES (?, 'health_info', ?, 1, ?, ?)",
                         (senior, st.privacy_version, senior, clock.now_iso()))
        for kind, key_list in (("allergy", s.get("allergies")), ("required_tag", s.get("requiredTags")),
                               ("category_pref", s.get("preferredCategories")), ("tag_pref", s.get("preferredTags"))):
            for k in key_list or []:
                put_profile_item(conn, senior, kind, k, None, source="guardian_entered", confirm_status="confirmed", by_user_id=g)
    if st.demo_admin:
        demo["admin"] = _demo_user(conn, st, login_id="demoadmin", role="admin", name="데모 운영자")
        _demo_required_consents(conn, st, demo["admin"])
    _demo_member_settings(conn, g, fid, restaurant_id, {senior: "김순자", senior2: "박영호", kid1: "하늘", kid2: "별"})
    demo.update(guardian=g, family=fid, senior=senior, senior2=senior2, child_lower=kid1, child_preschool=kid2, general=general,
                merchant=merchant, restaurant=restaurant_id)
    return demo


# 구성원별 데모 설정(D30·D31, T036). 금액은 하루 한도(배달비 2,000원 포함 총액 기준), 메뉴는 데모 가게 메뉴 이름.
# 모두 지어낸 시연 값이다. 별(미취학)은 7천 원이라 데모 메뉴(최소 7,000원 + 배달비)가 모두 한도를 넘어 보호자 승인 흐름을 보여 준다.
DEMO_MEMBER_SETTINGS = {
    "김순자": {"daily_max": 12000, "menus_mode": "all", "excluded": ["소불고기 정식"]},
    "박영호": {"daily_max": 15000, "menus_mode": "allowlist",
              "allowed": ["된장찌개 정식", "버섯두부전골", "닭가슴살 채소찜", "가자미조림 정식", "고등어구이 정식"]},
    "하늘": {"daily_max": 9000, "menus_mode": "allowlist", "allowed": ["잔치국수", "단호박죽", "들깨미역국 정식", "소불고기 정식"],
           "prefs": [("category_pref", "밥·면")]},
    "별": {"daily_max": 7000, "menus_mode": "allowlist", "allowed": ["단호박죽", "잔치국수", "전복죽"],
          "prefs": [("tag_pref", "부드러운음식")]},
}


def _demo_member_settings(conn, guardian_id: int, fid: int, restaurant_id: int | None, members: dict) -> None:
    """구성원마다 한도·허용(또는 빼는) 메뉴·무인 결제 동의를 넣는다. 이미 있으면 그대로 둔다(보호자가 바꾼 값을 지키려고)."""
    from .services import payments
    now = clock.now_iso()
    names = {}
    if restaurant_id:
        names = {r["name"]: r["id"] for r in conn.execute("SELECT id, name FROM menus WHERE restaurant_id = ? AND deleted_at IS NULL",
                                                          (restaurant_id,))}
    for uid, name in members.items():
        cfg = DEMO_MEMBER_SETTINGS.get(name)
        if not cfg:
            continue
        if not conn.execute("SELECT 1 FROM spending_limits WHERE member_user_id = ?", (uid,)).fetchone():
            conn.execute("""INSERT INTO spending_limits(member_user_id, family_id, daily_max, menus_mode, always_require_approval,
                            same_item_qty_threshold, set_by_user_id, created_at, updated_at) VALUES (?,?,?,?,0,?,?,?,?)""",
                         (uid, fid, cfg["daily_max"], cfg["menus_mode"], cfg.get("same_item_qty_threshold", 3), guardian_id, now, now))
            for i, mname in enumerate(cfg.get("allowed", [])):
                if mname in names:
                    conn.execute("INSERT OR IGNORE INTO limit_allowed_menus(member_user_id, menu_id, sort_order) VALUES (?,?,?)",
                                 (uid, names[mname], i))
            for mname in cfg.get("excluded", []):
                if mname in names:
                    conn.execute("INSERT OR IGNORE INTO limit_excluded_menus(member_user_id, menu_id, created_at) VALUES (?,?,?)",
                                 (uid, names[mname], now))
        for kind, key in cfg.get("prefs", []):
            put_profile_item(conn, uid, kind, key, None, source="guardian_entered", confirm_status="confirmed", by_user_id=guardian_id)
        # 데모 가족은 보호자의 테스트 결제수단(모의 PG, 실제 카드 아님)·무인 결제 동의를 미리 넣는다 → 한도 안 주문은 바로 결제.
        # 실제 가입한 가족은 보호자가 화면에서 동의해야 한다. 보호자가 철회한 적이 있으면 다시 넣지 않는다.
        if not conn.execute("SELECT 1 FROM stored_method_consents WHERE guardian_user_id = ? AND member_user_id = ?",
                            (guardian_id, uid)).fetchone():
            conn.execute("""INSERT INTO stored_method_consents(guardian_user_id, member_user_id, provider, method_token, consent_text_version,
                            consented_at) VALUES (?,?, 'mock', 'mock_pm_ok', ?, ?)""", (guardian_id, uid, payments.CONSENT_VERSION, now))


def seed_demo(conn, st: Settings) -> dict:
    with tx(conn):
        rid = import_demo_restaurant(conn, st)
        cand = import_candidates(conn, st)
        ctx = seed_demo_accounts(conn, st, rid)
        for fn in EXTRA_DEMO_SEEDERS:
            fn(conn, st, ctx)
    return {"demo": ctx, "candidates": cand}


def bootstrap(conn, st: Settings) -> None:
    """서버가 뜰 때 한 번."""
    with tx(conn):
        ensure_service_areas(conn)
        import_health_conditions(conn, st)
        ensure_admin(conn, st)
    if st.demo_seed:
        out = seed_demo(conn, st)
        log.info("데모 데이터 준비: 조사 음식점 %d곳·메뉴 %d개(candidate)", out["candidates"]["restaurants"], out["candidates"]["menus"])
