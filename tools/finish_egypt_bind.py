#!/usr/bin/env python3
"""Retry failed binds, fix extras AR/EN by id, UX, languages sample, verify."""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fix_egypt_bind_and_slugs import (  # noqa: E402
    AR_EXTRAS,
    COUNTER_JS,
    DIST,
    EN_EXTRAS,
    EN_HOME_TITLE_JS,
    HOME,
    cli,
    extra_plan,
    fetch_noredirect,
    ids_for,
    list_terms,
    load_state,
    req,
    save_state,
)

FAILED = [
    252,
    253,
    254,
    256,
    257,
    258,
    288,
    289,
    290,
    320,
]


def assign_id(state, pid, plan) -> bool:
    bound = ids_for(state, plan)
    if not bound:
        print(" missing terms", pid, plan.get("service_ar"), plan.get("parent_ar"), flush=True)
        return False
    cats, cities = bound
    st, data = req(
        f"/wp/v2/posts/{pid}",
        "POST",
        {"categories": cats, "cities": cities},
        timeout=25,
    )
    ok = st in (200, 201)
    link = data.get("link") if isinstance(data, dict) else ""
    print(f"  assign {pid} {st} {link} cats={cats} cities={cities}", flush=True)
    if ok and plan.get("lang") == "en" and link and "/en/" not in link:
        print("  WARN lost /en/", pid, flush=True)
    return ok


def main() -> None:
    state = load_state()
    payload = json.loads((DIST / "egypt-posts.json").read_text(encoding="utf-8"))
    publish = json.loads((DIST / "publish-state.json").read_text(encoding="utf-8"))
    from fix_egypt_bind_and_slugs import plan_for_network

    ar_plans = [plan_for_network(p) for p in payload["arabic"]]
    ar_by_slug = {p["slug"]: p for p in ar_plans}
    en_plans = [plan_for_network(p, ar_by_slug) for p in payload["english"]]
    plans_by_slug = {p["slug"]: p for p in ar_plans + en_plans}
    id_to_slug = {int(pid): slug for slug, pid in (publish.get("posts") or {}).items()}

    print("retry failed", FAILED, flush=True)
    done = set(state.get("assigned") or [])
    for pid in FAILED:
        slug = id_to_slug.get(pid)
        plan = plans_by_slug.get(slug) if slug else None
        if not plan:
            print(" no plan", pid, slug, flush=True)
            continue
        if assign_id(state, pid, plan):
            done.add(pid)
        time.sleep(0.4)
    state["assigned"] = list(done)
    save_state(state)

    print("rebind extras by id", flush=True)
    for pid, slug in AR_EXTRAS.items():
        assign_id(state, pid, extra_plan(pid, slug, "ar"))
        time.sleep(0.3)
    for pid, slug in EN_EXTRAS.items():
        assign_id(state, pid, extra_plan(pid, slug[:-3] if slug.endswith("-en") else slug, "en"))
        time.sleep(0.3)

    print("languages extras + samples", flush=True)
    for pid in list(AR_EXTRAS) + [256]:
        st, data = cli(f"wp post term set {pid} language ar", True)
        print(" lang ar", pid, (data or {}).get("exit_code") if isinstance(data, dict) else data, flush=True)
        time.sleep(0.2)
    for pid in list(EN_EXTRAS) + [677]:
        st, data = cli(f"wp post term set {pid} language en", True)
        print(" lang en", pid, (data or {}).get("exit_code") if isinstance(data, dict) else data, flush=True)
        time.sleep(0.2)

    print("phase ux", flush=True)
    st, data = cli("wp option get header___codes")
    current = ((data or {}).get("stdout") or "") if isinstance(data, dict) else ""
    html = current if isinstance(current, str) else ""
    if "egypt-counters-fix" not in html:
        tail = html[-90:] if len(html) > 90 else html
        st, data = req(
            "/wpvibe/v1/content/edit",
            "POST",
            {
                "target_type": "option",
                "option_name": "header___codes",
                "field": "option_value",
                "old_content": tail,
                "new_content": tail + COUNTER_JS + EN_HOME_TITLE_JS,
                "replace_all": False,
            },
        )
        print("header", st, str(data)[:200], flush=True)
    else:
        print("header already patched", flush=True)

    print("phone search", flush=True)
    st, data = req("/wpvibe/v1/content/search", "POST", {"query": "01151481000", "limit": 20})
    print("phone", st, str(data)[:300], flush=True)

    print("noindex junk", flush=True)
    cats = list_terms("category")
    cities = list_terms("cities")
    n = 0
    for tax, rows in (("category", cats), ("cities", cities)):
        for slug, row in rows.items():
            if "unused" not in slug and not slug.endswith("-en-en"):
                continue
            req(
                "/rankmath/v1/updateMeta",
                "POST",
                {
                    "objectType": "term",
                    "objectID": int(row["term_id"]),
                    "meta": {"rank_math_robots": ["noindex", "follow"]},
                },
            )
            n += 1
            time.sleep(0.05)
    print("noindex", n, flush=True)

    print("verify", flush=True)
    for url in [
        f"{HOME}/en/water-leak-detection/",
        f"{HOME}/en/water-leak-detection-en/",
        f"{HOME}/en/apartment-finishing-fifth-settlement-en/",
        f"{HOME}/apartment-finishing-fifth-settlement/",
        f"{HOME}/",
        f"{HOME}/en/",
    ]:
        print(" ", url, fetch_noredirect(url), flush=True)
    for pid in (256, 677, 6766, 3008):
        st, p = req(f"/wp/v2/posts/{pid}&_fields=id,slug,link,categories,cities")
        print(pid, p, flush=True)


if __name__ == "__main__":
    main()
