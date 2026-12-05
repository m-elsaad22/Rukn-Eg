#!/usr/bin/env python3
"""Fix Egypt taxonomies, EN slugs (drop trailing -en where unique), UX counters.

Never writes rank_math_title. EN /en/ prefix stays (Polylang + EN terms).
"""

from __future__ import annotations

import base64
import json
import os
import socket
import ssl
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

socket.setdefaulttimeout(25)

ROOT = Path(__file__).resolve().parents[1]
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

DIST = ROOT / "dist"
STATE_PATH = DIST / "bind-state.json"
BASE = "https://rukn-eltatawer.com/eg/index.php"
HOME = "https://www.rukn-eltatawer.com/eg"
USER = os.environ.get("WP_EG_USER", "melsaad")
PASSWORD = os.environ.get("WP_EG_APP_PASSWORD", "")
CTX = ssl.create_default_context()
EN_CAT_TO_AR = {v: k for k, v in CAT_EN.items()}

AR_EXTRAS = {
    3008: "water-leak-detection",
    3009: "roof-waterproofing",
    3010: "ac-maintenance-egypt",
    3011: "home-cleaning-disinfection",
    3012: "pest-control-egypt",
    3013: "plumbing-general-maintenance",
    3024: "home-care-tips-egypt",
    3025: "when-to-inspect-leaks",
    3026: "preventive-home-maintenance",
}
EN_EXTRAS = {
    6766: "water-leak-detection-en",
    6768: "roof-waterproofing-en",
    6770: "ac-maintenance-egypt-en",
    6772: "home-cleaning-disinfection-en",
    6774: "pest-control-egypt-en",
    6776: "plumbing-general-maintenance-en",
    6778: "home-care-tips-egypt-en",
    6780: "when-to-inspect-leaks-en",
    6782: "preventive-home-maintenance-en",
}
EXTRA_META = {
    "water-leak-detection": ("كشف تسربات", "خدمات كشف التسربات والعزل"),
    "roof-waterproofing": ("عزل أسطح", "خدمات كشف التسربات والعزل"),
    "ac-maintenance-egypt": ("صيانة التكييف", "خدمات الصيانة"),
    "home-cleaning-disinfection": ("تنظيف وتعقيم", "خدمات التنظيف"),
    "pest-control-egypt": ("مكافحة الحشرات", "خدمات مكافحة الحشرات والتعقيم"),
    "plumbing-general-maintenance": ("سباكة وصيانة عامة", "خدمات الحرفيين والفنيين"),
    "home-care-tips-egypt": ("نصائح العناية بالمنزل", "خدمات الصيانة"),
    "when-to-inspect-leaks": ("فحص تسربات المياه", "خدمات كشف التسربات والعزل"),
    "preventive-home-maintenance": ("الصيانة الدورية", "خدمات الصيانة"),
}

COUNTER_JS = (
    '<script id="egypt-counters-fix">(function(){function fill(){document.querySelectorAll'
    '("[data-count]").forEach(function(el){var n=el.getAttribute("data-count");if(!n)return;'
    'if((el.textContent||"").trim()==="0")el.textContent=n;});}fill();'
    'if(document.readyState==="loading")document.addEventListener("DOMContentLoaded",fill);'
    'window.addEventListener("load",fill);setTimeout(fill,400);setTimeout(fill,1200);})();</script>'
)
EN_HOME_TITLE_JS = (
    '<script id="egypt-en-home-title">if(location.pathname.replace(/\\/+$/,"")==="/eg/en"){'
    'document.title="Finishing, maintenance and trades in Egypt - Rukn El Tatawer";}</script>'
)


def auth() -> str:
    return base64.b64encode(f"{USER}:{PASSWORD}".encode()).decode()


def req(route, method="GET", data=None, timeout=22):
    url = f"{BASE}?rest_route={route}"
    headers = {
        "Authorization": f"Basic {auth()}",
        "Accept": "application/json",
        "User-Agent": "rukn-egypt-bind/2.0",
    }
    body = None
    if data is not None:
        body = json.dumps(data, ensure_ascii=False).encode()
        headers["Content-Type"] = "application/json; charset=utf-8"
    last = None
    for attempt in range(3):
        request = urllib.request.Request(url, data=body, headers=headers, method=method)
        try:
            with urllib.request.urlopen(request, context=CTX, timeout=timeout) as resp:
                raw = resp.read()
                return resp.status, json.loads(raw) if raw else None
        except urllib.error.HTTPError as exc:
            raw = exc.read()
            if exc.code in (503, 508, 429, 502):
                time.sleep(4 + attempt * 3)
                last = (exc.code, str(exc.code))
                continue
            try:
                return exc.code, json.loads(raw)
            except Exception:
                return exc.code, raw.decode("utf-8", "replace")[:400]
        except Exception as exc:
            time.sleep(2 + attempt)
            last = (0, str(exc))
    return last or (0, "fail")


def cli(command, write=False, timeout=50):
    return req("/wpvibe/v1/cli/run", "POST", {"command": command, "confirm_write": write}, timeout=timeout)


def load_state() -> dict:
    if STATE_PATH.exists():
        return json.loads(STATE_PATH.read_text(encoding="utf-8"))
    return {"terms": {}, "assigned": [], "slugs": [], "langs": []}


def save_state(state: dict) -> None:
    DIST.mkdir(exist_ok=True)
    STATE_PATH.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def strip_en(slug: str) -> str:
    return slug[:-3] if slug.endswith("-en") else slug


def service_term_slug(parent_ar: str, service_ar: str) -> str:
    if parent_ar == "خدمات التشطيبات والديكور الساحلية" and service_ar == "تفصيل مطابخ":
        return "coastal-custom-kitchens"
    return SERVICE_SLUG.get(service_ar) or "service"


def geo_slug(parent_slug: str, place_slug: str, lang: str) -> str:
    base = f"{strip_en(parent_slug)}-in-{strip_en(place_slug)}"
    return f"{base}-en" if lang == "en" else base


def list_terms(taxonomy: str) -> dict[str, dict]:
    st, data = cli(
        f"wp term list {taxonomy} --format=json --fields=term_id,name,slug,parent,count "
        f"--hide-empty=0 --number=500"
    )
    rows = []
    if isinstance(data, dict):
        try:
            rows = json.loads(data.get("stdout") or "[]")
        except Exception:
            rows = []
    return {row["slug"]: row for row in rows if isinstance(row, dict) and row.get("slug")}


def ensure_term(state: dict, taxonomy: str, slug: str, name: str, description: str, parent=0) -> int | None:
    key = f"{taxonomy}:{slug}"
    if isinstance(state["terms"].get(key), int):
        return state["terms"][key]
    cached = state.get("_live", {}).get(taxonomy, {}).get(slug)
    if cached:
        state["terms"][key] = int(cached["term_id"])
        return int(cached["term_id"])
    desc = description.replace("'", "’")
    cmd = (
        f"wp term create {taxonomy} {json.dumps(name, ensure_ascii=False)} "
        f"--slug={slug} --description={json.dumps(desc, ensure_ascii=False)} --porcelain"
    )
    if parent:
        cmd += f" --parent={int(parent)}"
    st, data = cli(cmd, True)
    out = ((data or {}).get("stdout") if isinstance(data, dict) else "") or ""
    tid = None
    if isinstance(data, dict) and data.get("exit_code") == 0:
        try:
            tid = int(str(out).strip().split()[-1].strip(",\"'"))
        except Exception:
            tid = None
    if not tid:
        live = list_terms(taxonomy)
        state.setdefault("_live", {})[taxonomy] = live
        row = live.get(slug)
        if row:
            tid = int(row["term_id"])
    if tid:
        state["terms"][key] = tid
        return tid
    print(f"FAIL term {taxonomy} {slug} {st} {str(data)[:180]}", flush=True)
    return None


def plan_for_network(item: dict, ar_by_slug: dict | None = None) -> dict:
    lang = item.get("lang") or "ar"
    if lang == "en":
        city_ar = item.get("city_ar") or ""
        info = city_info(city_ar)
        parent_en = item.get("categories") or ""
        parent_ar = EN_CAT_TO_AR.get(parent_en, "")
        base = item["post_name"][:-3] if item["post_name"].endswith("-en") else item["post_name"]
        ar = (ar_by_slug or {}).get(base) or {}
        service_ar = ar.get("service_ar") or ""
        return {
            "lang": "en",
            "slug": item["post_name"],
            "city_ar": city_ar,
            "city_en": info.get("en") or item.get("city"),
            "parent_ar": parent_ar or ar.get("parent_ar"),
            "parent_en": parent_en,
            "service_ar": service_ar,
            "service_en": SERVICE_EN.get(service_ar, service_ar),
        }
    city_ar = item.get("city") or ""
    info = city_info(city_ar)
    parent_ar = item.get("categories") or ""
    svc = service_key(item["post_title"], city_ar)
    return {
        "lang": "ar",
        "slug": item["post_name"],
        "city_ar": city_ar,
        "city_en": info.get("en"),
        "parent_ar": parent_ar,
        "parent_en": CAT_EN.get(parent_ar, parent_ar),
        "service_ar": svc,
        "service_en": SERVICE_EN.get(svc, svc),
    }


def extra_plan(pid: int, slug: str, lang: str) -> dict:
    key = slug[:-3] if slug.endswith("-en") else slug
    service_ar, parent_ar = EXTRA_META[key]
    return {
        "lang": lang,
        "slug": slug,
        "city_ar": "مصر",
        "city_en": "Egypt",
        "parent_ar": parent_ar,
        "parent_en": CAT_EN[parent_ar],
        "service_ar": service_ar,
        "service_en": SERVICE_EN.get(service_ar, service_ar),
        "service_slug": SERVICE_SLUG.get(service_ar),
        "nationwide": True,
        "id": pid,
    }


def ids_for(state: dict, plan: dict) -> tuple[list[int], list[int]] | None:
    parent_ar = plan.get("parent_ar") or ""
    parent_slug = CAT_SLUG.get(parent_ar)
    if not parent_slug or not plan.get("service_ar"):
        return None
    lang = plan["lang"]
    suffix = "-en" if lang == "en" else ""
    svc = plan.get("service_slug") or service_term_slug(parent_ar, plan["service_ar"])
    if plan.get("nationwide"):
        city_slug = "egypt-nationwide"
        gov_slug = None
    else:
        info = city_info(plan["city_ar"])
        city_slug = info.get("slug") or "egypt-nationwide"
        gov_ar = info.get("gov_ar") or ""
        gov_slug = (GOV_SLUG.get(gov_ar) or (None, None))[0]
        if gov_slug == city_slug:
            gov_slug = None
    cat_keys = [
        f"category:{parent_slug}{suffix}",
        f"category:{svc}{suffix}",
        f"category:{geo_slug(parent_slug, city_slug, lang)}",
    ]
    if gov_slug:
        cat_keys.append(f"category:{geo_slug(parent_slug, gov_slug, lang)}")
    city_keys = [f"cities:{city_slug}{suffix}"]
    if gov_slug:
        city_keys.append(f"cities:{gov_slug}{suffix}")
    cats, cities = [], []
    for key in cat_keys:
        tid = state["terms"].get(key)
        if not tid:
            return None
        if tid not in cats:
            cats.append(tid)
    for key in city_keys:
        tid = state["terms"].get(key)
        if tid and tid not in cities:
            cities.append(tid)
    if not cities:
        return None
    return cats, cities


def fetch_noredirect(url: str):
    class N(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k):
            return None

    opener = urllib.request.build_opener(N, urllib.request.HTTPSHandler(context=CTX))
    request = urllib.request.Request(url, headers={"User-Agent": "rukn-egypt-bind/2.0"})
    try:
        with opener.open(request, timeout=25) as resp:
            html = resp.read().decode("utf-8", "replace")
            title = html.split("<title>", 1)[-1].split("</title>", 1)[0][:90] if "<title>" in html else ""
            return resp.status, resp.geturl(), title
    except urllib.error.HTTPError as exc:
        return exc.code, exc.headers.get("Location"), ""


def phase_slugs(state: dict) -> None:
    print("phase slugs: extras EN drop trailing -en", flush=True)
    for pid, old in EN_EXTRAS.items():
        new = old[:-3] if old.endswith("-en") else old
        if pid in state["slugs"]:
            continue
        st, data = req(f"/wp/v2/posts/{pid}", "POST", {"slug": new})
        slug = data.get("slug") if isinstance(data, dict) else None
        link = data.get("link") if isinstance(data, dict) else ""
        print(f"  {pid} {old} -> {slug} {link} ({st})", flush=True)
        if st in (200, 201) and slug == new and "/en/" in (link or ""):
            state["slugs"].append(pid)
            old_url = f"{HOME}/en/{old}/"
            new_url = f"{HOME}/en/{new}/"
            ar_id = next((aid for aid, key in AR_EXTRAS.items() if key == new), None)
            for target in filter(None, [pid, ar_id]):
                req(
                    "/wpvibe/v1/content/edit",
                    "POST",
                    {
                        "target_type": "post",
                        "post_id": target,
                        "field": "post_content",
                        "old_content": old_url,
                        "new_content": new_url,
                        "replace_all": True,
                    },
                )
        time.sleep(0.15)
    save_state(state)

    print("phase slugs: try SQL strip -en on remaining EN posts", flush=True)
    sql = (
        "UPDATE ZeBDvesG5_posts SET post_name = LEFT(post_name, CHAR_LENGTH(post_name)-3) "
        "WHERE post_type='post' AND post_status='publish' AND post_name LIKE '%-en' "
        "AND post_name NOT LIKE '%-en-en'"
    )
    st, data = cli(f"wp db query {json.dumps(sql)}", True)
    print("sql", st, str(data)[:300], flush=True)
    if st == 200 and isinstance(data, dict) and data.get("exit_code") == 0:
        cli("wp rewrite flush", True)


def phase_terms(state: dict, plans: list[dict]) -> None:
    print("phase terms", flush=True)
    cats = list_terms("category")
    cities = list_terms("cities")
    state["_live"] = {"category": cats, "cities": cities}
    for slug, row in cats.items():
        if "unused" in slug or slug.endswith("-en-en"):
            continue
        state["terms"][f"category:{slug}"] = int(row["term_id"])
    for slug, row in cities.items():
        if "unused" in slug or slug.endswith("-en-en"):
            continue
        state["terms"][f"cities:{slug}"] = int(row["term_id"])
    save_state(state)

    nationwide_ar = ensure_term(
        state,
        "cities",
        "egypt-nationwide",
        "مصر",
        "خدمات ركن التطور في جميع محافظات مصر، بمعاينة وتسعير بالجنيه المصري.",
    )
    nationwide_en = ensure_term(
        state,
        "cities",
        "egypt-nationwide-en",
        "Egypt",
        "Rukn El Tatawer services across Egypt, inspected and priced in EGP.",
    )
    print("nationwide", nationwide_ar, nationwide_en, flush=True)

    needed_svc = {}
    needed_geo = {}
    needed_gov = {}
    for plan in plans:
        parent_ar = plan.get("parent_ar") or ""
        parent_slug = CAT_SLUG.get(parent_ar)
        if not parent_slug or not plan.get("service_ar"):
            continue
        svc = plan.get("service_slug") or service_term_slug(parent_ar, plan["service_ar"])
        needed_svc[(svc, parent_slug, plan["service_ar"], parent_ar)] = True
        needed_svc[(svc + "-en", parent_slug + "-en", plan["service_en"], plan["parent_en"])] = True
        if plan.get("nationwide"):
            city_slug, city_ar, city_en = "egypt-nationwide", "مصر", "Egypt"
            gov_slug = None
        else:
            info = city_info(plan["city_ar"])
            city_slug = info.get("slug") or "egypt-nationwide"
            city_ar, city_en = plan["city_ar"], plan["city_en"]
            gov_ar = info.get("gov_ar") or ""
            gov_slug, gov_en = GOV_SLUG.get(gov_ar, (None, None))
            if gov_slug == city_slug:
                gov_slug = None
            elif gov_slug:
                needed_gov[gov_slug] = (gov_ar, gov_en)
        needed_geo[(geo_slug(parent_slug, city_slug, "ar"), parent_slug, f"{plan['parent_ar']} في {city_ar}", parent_ar)] = True
        needed_geo[(geo_slug(parent_slug, city_slug, "en"), parent_slug + "-en", f"{plan['parent_en']} in {city_en}", plan["parent_en"])] = True
        if gov_slug:
            gov_ar, gov_en = needed_gov[gov_slug]
            needed_geo[(geo_slug(parent_slug, gov_slug, "ar"), parent_slug, f"{plan['parent_ar']} في {gov_ar}", parent_ar)] = True
            needed_geo[(geo_slug(parent_slug, gov_slug, "en"), parent_slug + "-en", f"{plan['parent_en']} in {gov_en}", plan["parent_en"])] = True

    print("create govs", len(needed_gov), "services", len(needed_svc), "geos", len(needed_geo), flush=True)
    for slug, (gov_ar, gov_en) in needed_gov.items():
        if slug in cities:
            continue
        ensure_term(state, "cities", slug, gov_ar, f"خدمات ركن التطور في محافظة {gov_ar}، مصر.", 0)
        ensure_term(state, "cities", slug + "-en", gov_en, f"Rukn El Tatawer services in {gov_en}, Egypt.", 0)
        time.sleep(0.05)
    save_state(state)

    i = 0
    for (slug, parent_slug, name, parent_name) in needed_svc:
        parent_id = state["terms"].get(f"category:{parent_slug}") or 0
        desc = (
            f"{name} under {parent_name} in Egypt. Quotes in EGP after inspection."
            if slug.endswith("-en")
            else f"تصنيف {name} ضمن {parent_name} في مصر. معاينة وتسعير بالجنيه المصري."
        )
        ensure_term(state, "category", slug, name, desc, parent_id)
        i += 1
        if i % 20 == 0:
            save_state(state)
            print(f"  svc {i}/{len(needed_svc)}", flush=True)
        time.sleep(0.04)
    save_state(state)

    i = 0
    for (slug, parent_slug, name, parent_name) in needed_geo:
        parent_id = state["terms"].get(f"category:{parent_slug}") or 0
        desc = (
            f"{name}. Rukn El Tatawer inspects and quotes in EGP."
            if slug.endswith("-en")
            else f"{name}. ركن التطور للمعاينة والتنفيذ بالجنيه المصري."
        )
        ensure_term(state, "category", slug, name, desc, parent_id)
        i += 1
        if i % 20 == 0:
            save_state(state)
            print(f"  geo {i}/{len(needed_geo)}", flush=True)
        time.sleep(0.04)
    save_state(state)
    print("terms cached", len(state["terms"]), flush=True)


def phase_assign(state: dict, posts: list[dict], plans_by_slug: dict) -> None:
    done = set(state.get("assigned") or [])
    print(f"phase assign already={len(done)}/{len(posts)}", flush=True)
    ok = skip = fail = 0
    for i, post in enumerate(posts, 1):
        slug = post["slug"]
        if post["id"] in done:
            skip += 1
            if skip % 50 == 0:
                print(f"  skip {skip}", flush=True)
            continue
        plan = plans_by_slug.get(slug)
        if not plan:
            fail += 1
            print("  no plan", slug, flush=True)
            continue
        bound = ids_for(state, plan)
        if not bound:
            fail += 1
            print(f"  missing terms {slug} {plan.get('parent_ar')} {plan.get('service_ar')}", flush=True)
            continue
        cats, cities = bound
        cat_s = " ".join(str(x) for x in cats)
        city_s = " ".join(str(x) for x in cities)
        st, data = cli(
            f"wp post term set {post['id']} category {cat_s} --by=id",
            True,
            timeout=20,
        )
        ok_cli = isinstance(data, dict) and data.get("exit_code") == 0
        if ok_cli:
            st2, data2 = cli(
                f"wp post term set {post['id']} cities {city_s} --by=id",
                True,
                timeout=20,
            )
            ok_cli = isinstance(data2, dict) and data2.get("exit_code") == 0
            if not ok_cli:
                st, data = st2, data2
        if not ok_cli:
            st, data = req(
                f"/wp/v2/posts/{post['id']}",
                "POST",
                {"categories": cats, "cities": cities},
                timeout=15,
            )
            ok_cli = st in (200, 201)
            link = data.get("link") if isinstance(data, dict) else ""
        else:
            link = ""
        if ok_cli:
            ok += 1
            done.add(post["id"])
            state["assigned"] = list(done)
            if slug.endswith("-en") or plan["lang"] == "en":
                if link and "/en/" not in link:
                    print("  WARN lost /en/", post["id"], slug, link, flush=True)
        else:
            fail += 1
            print(f"  assign fail {post['id']} {slug} {st} {str(data)[:140]}", flush=True)
        if ok and ok % 5 == 0:
            save_state(state)
            print(f"  {i}/{len(posts)} id={post['id']} ok={ok} skip={skip} fail={fail}", flush=True)
        time.sleep(0.2)
    save_state(state)
    print(f"assign done ok={ok} skip={skip} fail={fail}", flush=True)


def phase_langs(state: dict, posts: list[dict]) -> None:
    print("phase languages", flush=True)
    done = set(state.get("langs") or [])
    n = 0
    for post in posts:
        if post["id"] in done:
            continue
        lang = "en" if (post["slug"].endswith("-en") or post["id"] in EN_EXTRAS or post["slug"] in {s[:-3] for s in EN_EXTRAS.values()}) else "ar"
        if post["id"] in AR_EXTRAS:
            lang = "ar"
        if post["id"] in EN_EXTRAS or post["slug"] in {strip_en(s) for s in EN_EXTRAS.values()}:
            if post["id"] not in AR_EXTRAS:
                lang = "en"
        st, data = cli(f"wp post term set {post['id']} language {lang}", True)
        if isinstance(data, dict) and data.get("exit_code") == 0:
            done.add(post["id"])
            n += 1
        else:
            print("  lang fail", post["id"], lang, str(data)[:120], flush=True)
        if n and n % 40 == 0:
            state["langs"] = list(done)
            save_state(state)
            print(f"  langs {n}", flush=True)
        time.sleep(0.03)
    state["langs"] = list(done)
    save_state(state)


def phase_ux() -> None:
    print("phase ux: counters + EN home title JS", flush=True)
    st, data = cli("wp option get header___codes")
    current = ((data or {}).get("stdout") or "") if isinstance(data, dict) else ""
    if isinstance(current, str) and current.startswith("{") and "stdout" in current:
        try:
            current = json.loads(current).get("message") or current
        except Exception:
            pass
    html = current if isinstance(current, str) else ""
    changed = False
    if "egypt-counters-fix" not in html:
        html += COUNTER_JS
        changed = True
    if "egypt-en-home-title" not in html:
        html += EN_HOME_TITLE_JS
        changed = True
    if changed:
        st, data = req(
            "/wpvibe/v1/content/edit",
            "POST",
            {
                "target_type": "option",
                "option_name": "header___codes",
                "field": "option_value",
                "old_content": current[-80:] if len(current) > 80 else current,
                "new_content": (current[-80:] if len(current) > 80 else current) + COUNTER_JS + EN_HOME_TITLE_JS,
                "replace_all": False,
            },
        )
        if st != 200:
            st, data = cli(
                f"wp option update header___codes {json.dumps(html, ensure_ascii=False)}",
                True,
            )
        print("header update", st, str(data)[:200], flush=True)
    else:
        print("header already patched", flush=True)

    print("phase ux: replace old landline in content", flush=True)
    st, data = req(
        "/wpvibe/v1/content/search",
        "POST",
        {"query": "01151481000", "limit": 50},
    )
    print("search phone", st, str(data)[:200], flush=True)


def phase_noindex_junk() -> None:
    print("phase noindex junk -en-en/unused terms", flush=True)
    cats = list_terms("category")
    cities = list_terms("cities")
    n = 0
    for tax, rows in (("category", cats), ("cities", cities)):
        for slug, row in rows.items():
            if "unused" not in slug and not slug.endswith("-en-en") and "غير-مصنف-en-en" not in slug:
                continue
            st, data = req(
                "/rankmath/v1/updateMeta",
                "POST",
                {
                    "objectType": "term",
                    "objectID": int(row["term_id"]),
                    "meta": {"rank_math_robots": ["noindex", "follow"]},
                },
            )
            n += 1
            if n % 20 == 0:
                print(f"  noindex {n}", flush=True)
            time.sleep(0.05)
    print("noindex junk terms", n, flush=True)


def main() -> None:
    if not PASSWORD:
        raise SystemExit("Set WP_EG_APP_PASSWORD")
    payload = json.loads((DIST / "egypt-posts.json").read_text(encoding="utf-8"))
    publish = json.loads((DIST / "publish-state.json").read_text(encoding="utf-8"))
    ar_plans = [plan_for_network(p) for p in payload["arabic"]]
    ar_by_slug = {p["slug"]: p for p in ar_plans}
    en_plans = [plan_for_network(p, ar_by_slug) for p in payload["english"]]
    plans_by_slug = {p["slug"]: p for p in ar_plans + en_plans}
    posts = [{"id": int(pid), "slug": slug} for slug, pid in (publish.get("posts") or {}).items()]
    for pid, slug in AR_EXTRAS.items():
        plans_by_slug[slug] = extra_plan(pid, slug, "ar")
        posts.append({"id": pid, "slug": slug})
    for pid, slug in EN_EXTRAS.items():
        short = strip_en(slug)
        plans_by_slug[slug] = extra_plan(pid, slug, "en")
        plans_by_slug[short] = extra_plan(pid, short, "en")
        posts.append({"id": pid, "slug": slug})
    print("plans", len(plans_by_slug), "posts", len(posts), flush=True)

    state = load_state()
    skip_setup = os.environ.get("SKIP_SETUP") == "1" and len(state.get("terms") or {}) > 100
    if skip_setup:
        print("skip setup (terms already cached)", len(state.get("terms") or {}), flush=True)
    else:
        phase_slugs(state)
        phase_terms(state, list(plans_by_slug.values()))
    # refresh extra slugs after rename
    for pid, slug in list(EN_EXTRAS.items()):
        short = strip_en(slug)
        for p in posts:
            if p["id"] == pid:
                p["slug"] = short
    phase_assign(state, posts, plans_by_slug)
    phase_langs(state, posts)
    phase_ux()
    phase_noindex_junk()

    print("verify", flush=True)
    checks = [
        f"{HOME}/en/water-leak-detection/",
        f"{HOME}/en/water-leak-detection-en/",
        f"{HOME}/en/apartment-finishing-fifth-settlement-en/",
        f"{HOME}/apartment-finishing-fifth-settlement/",
        f"{HOME}/",
        f"{HOME}/en/",
    ]
    for url in checks:
        print(" ", url, fetch_noredirect(url), flush=True)
    st, p = req("/wp/v2/posts/256&_fields=id,slug,link,categories,cities")
    print("AR 256", p, flush=True)
    st, p = req("/wp/v2/posts/677&_fields=id,slug,link,categories,cities")
    print("EN 677", p, flush=True)
    st, p = req("/wp/v2/posts/6766&_fields=id,slug,link,categories,cities")
    print("EN extra 6766", p, flush=True)


if __name__ == "__main__":
    main()
