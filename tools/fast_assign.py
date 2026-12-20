#!/usr/bin/env python3
"""Assign categories/cities via one REST call per post. Optional worker split."""

from __future__ import annotations

import fcntl
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fix_egypt_bind_and_slugs import (  # noqa: E402
    AR_EXTRAS,
    DIST,
    EN_EXTRAS,
    extra_plan,
    ids_for,
    load_state,
    plan_for_network,
    req,
    save_state,
    strip_en,
)

MOD = int(os.environ.get("WORKER_MOD", "1"))
IDX = int(os.environ.get("WORKER_IDX", "0"))


def main() -> None:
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
        posts.append({"id": pid, "slug": short})

    mine = [p for i, p in enumerate(posts) if i % MOD == IDX]
    state = load_state()
    done = set(state.get("assigned") or [])
    print(f"worker {IDX}/{MOD} mine={len(mine)} done={len(done)}", flush=True)
    ok = fail = skip = 0
    for i, post in enumerate(mine, 1):
        if post["id"] in done:
            skip += 1
            continue
        plan = plans_by_slug.get(post["slug"])
        bound = ids_for(state, plan) if plan else None
        if not bound:
            fail += 1
            print(" fail terms", post["id"], post["slug"], flush=True)
            continue
        cats, cities = bound
        st, data = req(
            f"/wp/v2/posts/{post['id']}",
            "POST",
            {"categories": cats, "cities": cities},
            timeout=22,
        )
        if st in (200, 201):
            ok += 1
            done.add(post["id"])
            link = data.get("link") if isinstance(data, dict) else ""
            if plan["lang"] == "en" and link and "/en/" not in link:
                print(" WARN /en/", post["id"], link, flush=True)
        else:
            fail += 1
            print(" fail", post["id"], post["slug"], st, str(data)[:100], flush=True)
        if (ok + fail) % 5 == 0 or i == len(mine):
            with open(DIST / "bind-state.lock", "a+", encoding="utf-8") as lock:
                fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
                state = load_state()
                merged = set(state.get("assigned") or []) | done
                state["assigned"] = list(merged)
                done = merged
                save_state(state)
            print(f"  w{IDX} {i}/{len(mine)} ok={ok} skip={skip} fail={fail} assigned={len(done)}", flush=True)
        time.sleep(0.25)
    with open(DIST / "bind-state.lock", "a+", encoding="utf-8") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        state = load_state()
        state["assigned"] = list(set(state.get("assigned") or []) | done)
        save_state(state)
    print(f"worker {IDX} done ok={ok} skip={skip} fail={fail} assigned={len(state['assigned'])}", flush=True)


if __name__ == "__main__":
    main()
