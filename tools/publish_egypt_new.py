#!/usr/bin/env python3
"""Publish unique new Egypt AR+EN posts. Does not rewrite existing rank_math_title."""

from __future__ import annotations

import json
import os
import re
import sys
import time
from pathlib import Path

H1_RE = re.compile(r"<h1\b([^>]*)>(.*?)</h1>", re.I | re.S)

sys.path.insert(0, str(Path(__file__).resolve().parent))
from egypt_data import (  # noqa: E402
    CAT_EN,
    CAT_SLUG,
    GOV_SLUG,
    SERVICE_EN,
    SERVICE_SLUG,
    city_info,
    service_key,
)
from fix_egypt_bind_and_slugs import (  # noqa: E402
    cli,
    ensure_term,
    geo_slug,
    list_terms,
    req,
    service_term_slug,
)

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
PAYLOAD = DIST / "egypt-new-posts.json"
STATE = DIST / "publish-new-state.json"
FEATURED_ID = 1742


def load_state() -> dict:
    if STATE.exists():
        return json.loads(STATE.read_text(encoding="utf-8"))
    return {"posts": {}, "terms": {}}


def save_state(state: dict) -> None:
    DIST.mkdir(exist_ok=True)
    STATE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def seed_live_terms(state: dict) -> None:
    cats = list_terms("category")
    cities = list_terms("cities")
    state.setdefault("terms", {})
    for slug, row in cats.items():
        if "unused" in slug or slug.endswith("-parked"):
            continue
        state["terms"][f"category:{slug}"] = int(row["term_id"])
    for slug, row in cities.items():
        if "unused" in slug or slug.endswith("-parked"):
            continue
        state["terms"][f"cities:{slug}"] = int(row["term_id"])
    state["_live"] = {"category": cats, "cities": cities}


def needed_terms(items: list[dict]) -> None:
    return None


def ensure_for_item(state: dict, item: dict) -> tuple[list[int], list[int]] | None:
    lang = item.get("lang") or "ar"
    if lang == "en":
        parent_en = item.get("categories") or ""
        parent_ar = next((k for k, v in CAT_EN.items() if v == parent_en), "")
        service_ar = ""
        # translation_of points at AR slug; service from AR title is not here
        service_en = item.get("post_title", "").split(" in ")[0].strip()
        service_ar = next((k for k, v in SERVICE_EN.items() if v == service_en), service_en)
        city_ar = item.get("city_ar") or ""
        city_en = item.get("city") or city_info(city_ar).get("en")
    else:
        parent_ar = item.get("categories") or ""
        parent_en = CAT_EN.get(parent_ar, parent_ar)
        city_ar = item.get("city") or ""
        city_en = city_info(city_ar).get("en")
        service_ar = service_key(item["post_title"], city_ar)
        service_en = SERVICE_EN.get(service_ar, service_ar)
    parent_slug = CAT_SLUG.get(parent_ar)
    if not parent_slug:
        return None
    suffix = "-en" if lang == "en" else ""
    parent_name = parent_en if lang == "en" else parent_ar
    parent_id = ensure_term(
        state,
        "category",
        parent_slug + suffix,
        parent_name,
        f"{parent_name} in Egypt." if lang == "en" else f"تصنيف {parent_name} في مصر.",
        0,
    )
    svc_slug = SERVICE_SLUG.get(service_ar) or service_term_slug(parent_ar, service_ar)
    svc_name = service_en if lang == "en" else service_ar
    svc_id = ensure_term(
        state,
        "category",
        svc_slug + suffix,
        svc_name,
        f"{svc_name} under {parent_name}." if lang == "en" else f"تصنيف {svc_name} ضمن {parent_name}.",
        parent_id or 0,
    )
    info = city_info(city_ar)
    city_slug = info.get("slug") or "egypt-nationwide"
    gov_ar = info.get("gov_ar") or ""
    gov_slug, gov_en = GOV_SLUG.get(gov_ar, (None, None))
    if gov_slug == city_slug:
        gov_slug = None
    city_id = ensure_term(
        state,
        "cities",
        city_slug + suffix,
        city_en if lang == "en" else city_ar,
        f"Rukn El Tatawer in {city_en}." if lang == "en" else f"خدمات ركن التطور في {city_ar}.",
        0,
    )
    geo_id = ensure_term(
        state,
        "category",
        geo_slug(parent_slug, city_slug, lang),
        f"{parent_en} in {city_en}" if lang == "en" else f"{parent_ar} في {city_ar}",
        f"{parent_name} in {city_en or city_ar}.",
        parent_id or 0,
    )
    cats = [tid for tid in (parent_id, svc_id, geo_id) if tid]
    cities = [tid for tid in (city_id,) if tid]
    if gov_slug:
        gov_city = ensure_term(
            state,
            "cities",
            gov_slug + suffix,
            gov_en if lang == "en" else gov_ar,
            f"Services in {gov_en}." if lang == "en" else f"خدمات في {gov_ar}.",
            0,
        )
        gov_geo = ensure_term(
            state,
            "category",
            geo_slug(parent_slug, gov_slug, lang),
            f"{parent_en} in {gov_en}" if lang == "en" else f"{parent_ar} في {gov_ar}",
            f"{parent_name} in {gov_en or gov_ar}.",
            parent_id or 0,
        )
        if gov_city:
            cities.append(gov_city)
        if gov_geo:
            cats.append(gov_geo)
    # unique preserve order
    uniq_c, seen = [], set()
    for x in cats:
        if x not in seen:
            uniq_c.append(x)
            seen.add(x)
    uniq_y, seen = [], set()
    for x in cities:
        if x not in seen:
            uniq_y.append(x)
            seen.add(x)
    if not uniq_c or not uniq_y:
        return None
    return uniq_c, uniq_y


def create_post(item: dict, cats: list[int], cities: list[int]) -> tuple[int | None, str]:
    content = H1_RE.sub(r"<h2\1>\2</h2>", item["post_content"] or "", count=1)
    payload = {
        "title": item["post_title"],
        "content": content,
        "status": "publish",
        "slug": item["post_name"],
        "comment_status": "closed",
        "ping_status": "closed",
        "featured_media": FEATURED_ID,
        "categories": cats,
        "cities": cities,
    }
    st, data = req("/wp/v2/posts", "POST", payload, timeout=40)
    if st in (200, 201) and isinstance(data, dict) and data.get("id"):
        pid = int(data["id"])
        link = data.get("link") or ""
        lang = "en" if item.get("lang") == "en" else "ar"
        cli(f"wp post term set {pid} language {lang}", True, timeout=18)
        return pid, link
    return None, f"{st} {str(data)[:180]}"


def main() -> None:
    if not os.environ.get("WP_EG_APP_PASSWORD"):
        raise SystemExit("Set WP_EG_APP_PASSWORD")
    payload = json.loads(PAYLOAD.read_text(encoding="utf-8"))
    items = payload["arabic"] + payload["english"]
    state = load_state()
    print("seed terms", flush=True)
    seed_live_terms(state)
    save_state(state)
    done = state.get("posts") or {}
    ok = skip = fail = 0
    print(f"publishing {len(items)} already={len(done)}", flush=True)
    for i, item in enumerate(items, 1):
        slug = item["post_name"]
        if slug in done:
            skip += 1
            continue
        bound = ensure_for_item(state, item)
        if not bound:
            fail += 1
            print("  no terms", slug, item.get("categories"), flush=True)
            continue
        cats, cities = bound
        pid, info = create_post(item, cats, cities)
        if pid:
            done[slug] = pid
            state["posts"] = done
            ok += 1
            if item.get("lang") == "en" and "/en/" not in info:
                print("  WARN no /en/", pid, slug, info, flush=True)
        else:
            fail += 1
            print("  FAIL", slug, info, flush=True)
        if (ok + fail) % 10 == 0:
            save_state(state)
            print(f"  {i}/{len(items)} ok={ok} skip={skip} fail={fail}", flush=True)
        time.sleep(0.2)
    save_state(state)
    print(f"DONE ok={ok} skip={skip} fail={fail} total_ids={len(done)}", flush=True)


if __name__ == "__main__":
    main()
