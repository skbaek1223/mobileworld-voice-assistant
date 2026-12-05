#!/usr/bin/env python3
"""기존(v5) 추천 규칙의 기준선 숫자 (T002). v5 사본의 rules.py·data/*.json 을 읽기만 한다."""
import itertools, json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "v5", "product", "server"))
import rules as R
D = R.load_data(os.path.join(HERE, "v5", "product", "app"))
menus, rules, nut = D["menus"], D["health_rules"], D["nutrition"]
NOW = 1762394400000
out = {"menus_total": len(menus), "menus_available": sum(1 for m in menus if m.get("available") is not False)}
# 영양값 채움 정도
keys = ["kcal", "sodium_mg", "sugars_g", "protein_g", "potassium_mg"]
out["nutrition_null_cells"] = sum(1 for m in menus for k in keys if nut["menus"][m["id"]].get(k) is None)
out["nutrition_cells"] = len(menus) * len(keys)
out["confidence"] = {}
for m in menus:
    c = nut["menus"][m["id"]].get("confidence")
    out["confidence"][c] = out["confidence"].get(c, 0) + 1
base = {"allergies": [], "requiredTags": [], "preferredTags": [], "preferredCategories": []}
conds = [c["id"] for c in rules["conditions"]]
out["pass_count_no_condition"] = len(R.rank_menus(menus, base, [], NOW, rules, nut))
out["pass_by_condition"] = {}
for c in conds:
    s = dict(base, healthConditions=[c])
    out["pass_by_condition"][c] = [m["id"] for m in R.rank_menus(menus, s, [], NOW, rules, nut)]
out["pass_by_combo_counts"] = {}
for r in range(2, len(conds) + 1):
    for combo in itertools.combinations(conds, r):
        s = dict(base, healthConditions=list(combo))
        out["pass_by_combo_counts"]["+".join(combo)] = len(R.rank_menus(menus, s, [], NOW, rules, nut))
S = D["sample_settings"]
out["sample_settings_cards"] = [m["id"] + " " + m["name"] for m in R.recommend(menus, S, [], NOW, rules, nut)]
out["sample_settings_more"] = [m["id"] + " " + m["name"] for m in R.more_menus(menus, S, [], NOW, rules, nut)]
out["sample_scores"] = {m["id"]: R.score_menu(m, S, [], NOW, menus) for m in menus if R.passes_filter(m, S, rules, nut)}
# 같은 메뉴를 방금 주문했을 때
o = [{"id": "o1", "menuId": "m01", "category": "국·찌개", "createdAt": NOW - 3600_000}]
out["sample_after_ordering_m01"] = [m["id"] for m in R.recommend(menus, S, o, NOW, rules, nut)]
print(json.dumps(out, ensure_ascii=False, indent=1))
