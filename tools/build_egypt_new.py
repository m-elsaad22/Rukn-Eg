#!/usr/bin/env python3
"""Select unique new Egypt rows (skip live + GCC) and build AR+EN publish JSON."""

from __future__ import annotations

import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_egypt_content import build_en, rebuild_ar, seo_ar  # noqa: E402
from egypt_data import CAT_SLUG  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
LIVE_SLUGS = DIST / "publish-state.json"
LIVE_DUMP = Path("/tmp/live-posts.json")

NEW_CSVS = [
    ROOT / "rukn-egypt-install-finish-1000.csv",
    ROOT / "rukn-egypt-kitchens.csv",
    ROOT / "rukn-egypt-kitchens-delta.csv",
    ROOT / "rukn-eltatawer-egypt-phase4-delta-new-upscale.csv",
]


def live_slugs() -> set[str]:
    slugs: set[str] = set()
    if LIVE_SLUGS.exists():
        data = json.loads(LIVE_SLUGS.read_text(encoding="utf-8"))
        slugs.update(data.get("posts") or {})
    if LIVE_DUMP.exists():
        slugs.update(json.loads(LIVE_DUMP.read_text(encoding="utf-8")))
    extra = set()
    for slug in list(slugs):
        extra.add(slug[:-3] if slug.endswith("-en") else slug + "-en")
    return slugs | extra


def load_new_rows() -> list[dict]:
    occupied = live_slugs()
    best: dict[str, dict] = {}
    skipped_live = skipped_country = 0
    for path in NEW_CSVS:
        with path.open(newline="", encoding="utf-8-sig") as fh:
            for raw in csv.DictReader(fh):
                row = {k.strip().strip('"'): v for k, v in raw.items()}
                country = (row.get("country") or "").strip()
                if country not in ("مصر", "Egypt", ""):
                    skipped_country += 1
                    continue
                slug = (row.get("post_name") or "").strip()
                if not slug:
                    continue
                if slug in occupied or slug + "-en" in occupied:
                    skipped_live += 1
                    continue
                row["_file"] = path.name
                row["_len"] = len(row.get("post_content") or "")
                cur = best.get(slug)
                if not cur or row["_len"] > cur["_len"]:
                    best[slug] = row
    rows = list(best.values())
    print(
        f"selected {len(rows)} unique new slugs; skipped live={skipped_live} gcc={skipped_country}",
        flush=True,
    )
    return rows


def main() -> None:
    rows = load_new_rows()
    by_city: dict[str, list] = defaultdict(list)
    by_cat: dict[str, list] = defaultdict(list)
    for r in rows:
        by_city[r["emirate"]].append(r)
        by_cat[r["categories"]].append(r)
    ar_out = []
    en_out = []
    for r in rows:
        title, desc, focus = seo_ar(r)
        ar_out.append(
            {
                "post_type": "post",
                "post_status": "publish",
                "categories": r["categories"],
                "category_slug": CAT_SLUG.get(r["categories"], "egypt-services"),
                "country": "مصر",
                "city": r["emirate"],
                "post_title": r["post_title"],
                "post_name": r["post_name"],
                "rank_math_title": title,
                "rank_math_description": desc,
                "rank_math_focus_keyword": focus,
                "tags": f"{r.get('tags','')}, مصر, جنيه مصري",
                "post_content": rebuild_ar(r, by_city, by_cat),
                "lang": "ar",
            }
        )
        en_out.append(build_en(r, by_city))
    DIST.mkdir(exist_ok=True)
    payload = {"arabic": ar_out, "english": en_out}
    (DIST / "egypt-new-posts.json").write_text(
        json.dumps(payload, ensure_ascii=False), encoding="utf-8"
    )
    print(f"AR {len(ar_out)} EN {len(en_out)} -> dist/egypt-new-posts.json", flush=True)


if __name__ == "__main__":
    main()
