"""Fetch all RSS sections from config/sources.yaml -> .tmp/raw/rss.json

Each item: {id, section, outlet, title, link, published (ISO), summary}
Google News items are attributed to their real outlet (from <source>), so the
outlet count used for ranking stays honest.
"""
from __future__ import annotations

import concurrent.futures as cf
import hashlib
import html
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import feedparser

sys.path.insert(0, str(Path(__file__).parent))
from common import RAW, SETTINGS, cfg, get, log, save_json  # noqa: E402

RANKED_SECTIONS = ["world", "india", "hyderabad", "tech", "business", "space"]
EXTRA_SECTIONS = ["product_hunt", "google_trends"]
TAG_RE = re.compile(r"<[^>]+>")


def clean(text: str, limit: int = 300) -> str:
    text = html.unescape(TAG_RE.sub(" ", text or ""))
    text = re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m.group(1), 16)), text)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:limit]


def published(entry) -> datetime | None:
    for key in ("published_parsed", "updated_parsed"):
        t = entry.get(key)
        if t:
            return datetime(*t[:6], tzinfo=timezone.utc)
    return None


def fetch_feed(section: str, outlet: str, url: str) -> list[dict]:
    try:
        r = get(url, timeout=25)
        feed = feedparser.parse(r.content)
    except Exception as e:  # noqa: BLE001
        log.warning("feed failed %s %s: %s", section, outlet, e)
        return []
    items = []
    for e in feed.entries[:80]:
        title = clean(e.get("title", ""), 220)
        if not title:
            continue
        real_outlet = outlet
        src = e.get("source")
        if outlet == "Google News":
            if src and getattr(src, "get", None) and src.get("title"):
                real_outlet = src.get("title")
            title = re.sub(r"\s+-\s+[^-]{2,60}$", "", title)  # strip " - Outlet" suffix
        summary = "" if outlet == "Google News" else clean(e.get("summary", ""))
        pub = published(e)
        extra = {}
        if section == "google_trends":
            extra["traffic"] = e.get("ht_approx_traffic", "")
            extra["news"] = clean(e.get("ht_news_item_title", ""), 160)
        items.append({
            "id": hashlib.sha1((e.get("link", "") + title).encode()).hexdigest()[:10],
            "section": section,
            "outlet": real_outlet,
            "title": title,
            "link": e.get("link", ""),
            "published": pub.isoformat() if pub else None,
            "summary": summary,
            **extra,
        })
    return items


def run() -> dict:
    src = cfg("sources")
    cutoff = datetime.now(timezone.utc) - timedelta(hours=SETTINGS.get("lookback_hours", 30))
    jobs = [(s, f["outlet"], f["url"]) for s in RANKED_SECTIONS + EXTRA_SECTIONS for f in src.get(s, [])]
    out: dict[str, list] = {s: [] for s in RANKED_SECTIONS + EXTRA_SECTIONS}
    failed = []
    with cf.ThreadPoolExecutor(max_workers=12) as ex:
        futs = {ex.submit(fetch_feed, *j): j for j in jobs}
        for f in cf.as_completed(futs):
            sec, outlet, _ = futs[f]
            items = f.result()
            if not items:
                failed.append(f"{sec}:{outlet}")
            for it in items:
                if sec in RANKED_SECTIONS and it["published"]:
                    if datetime.fromisoformat(it["published"]) < cutoff:
                        continue
                out[sec].append(it)
    for s in out:
        log.info("rss %-14s %4d items", s, len(out[s]))
    data = {"sections": out, "failed": failed}
    save_json(RAW / "rss.json", data)
    return data


if __name__ == "__main__":
    run()
