"""Cluster headlines into stories and rank by distinct-outlet coverage.

Input: .tmp/raw/rss.json  Output: .tmp/raw/ranked.json
  {"top": [story...], "sections": {world: [story...], ...}}
story = {id, section, title, outlets[], n_outlets, score, items[], developing}
"""
from __future__ import annotations

import math
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

from rapidfuzz import fuzz

sys.path.insert(0, str(Path(__file__).parent))
from common import RAW, SETTINGS, STATE, load_json, log, save_json  # noqa: E402

STOP = set("""a an the of to in on for and or but with at by from as is are was were be been it its this that
these those after over into about amid says say said new news live latest update updates how why what who
will can could may might has have had not no up out more than just his her their they he she we you i us
vs via report reports watch video photos explained top day week year today""".split())
WORD = re.compile(r"[a-z0-9]+")


def norm(title: str) -> str:
    words = [w for w in WORD.findall(title.lower()) if w not in STOP and len(w) > 1]
    return " ".join(words)


def recency(pub: str | None) -> float:
    if not pub:
        return 0.6
    hours = (datetime.now(timezone.utc) - datetime.fromisoformat(pub)).total_seconds() / 3600
    return math.exp(-max(hours, 0) / 18)  # ~half weight after 12h


def cluster(items: list[dict], threshold: int) -> list[list[dict]]:
    clusters: list[dict] = []  # {"key": normalized rep, "items": [...]}
    for it in items:
        n = norm(it["title"])
        if len(n.split()) < 3:
            continue
        best, best_s = None, 0
        for c in clusters:
            s = fuzz.token_set_ratio(n, c["key"]) * 0.5 + fuzz.token_sort_ratio(n, c["key"]) * 0.5
            if s > best_s:
                best, best_s = c, s
        if best and best_s >= threshold:
            best["items"].append(it)
        else:
            clusters.append({"key": n, "items": [it]})
    return [c["items"] for c in clusters]


def to_story(items: list[dict], history_titles: list[str], last_run: str | None = None) -> dict:
    outlets = sorted({i["outlet"] for i in items})
    # representative: earliest-listed item from a preferred outlet, else first
    pref = ["BBC", "Al Jazeera", "Reuters", "The Hindu", "Siasat", "AP", "The Guardian"]
    rep = next((i for p in pref for i in items if i["outlet"].startswith(p)), items[0])
    rec = max(recency(i["published"]) for i in items)
    n = len(outlets)
    key = norm(rep["title"])
    seen = any(fuzz.token_set_ratio(key, h) >= 80 for h in history_titles)
    # Seen before: it's "Developing" only if some outlet published something after the last edition;
    # otherwise it's a repeat and gets dropped (stale).
    newest = max((i["published"] for i in items if i["published"]), default=None)
    developing = bool(seen and last_run and newest and newest > last_run)
    stale = seen and not developing
    return {
        "id": rep["id"],
        "section": rep["section"],
        "title": rep["title"],
        "link": rep["link"],
        "summary": next((i["summary"] for i in items if i["summary"]), ""),
        "outlets": outlets,
        "n_outlets": n,
        "score": round(n * (0.4 + rec), 3),
        "developing": developing,
        "stale": stale,
        "key": key,
        "items": [{"outlet": i["outlet"], "title": i["title"], "link": i["link"]} for i in items[:6]],
    }


def run() -> dict:
    rss = load_json(RAW / "rss.json")
    hist = load_json(STATE / "history.json", {"stories": {}})
    history_titles = [s["key"] for s in hist.get("stories", {}).values()]
    last_run = hist.get("last_run")  # ISO UTC timestamp of the previous edition
    th = SETTINGS.get("cluster_threshold", 62)
    sections = ["world", "india", "hyderabad", "tech", "business", "space"]

    all_items = [i for s in sections for i in rss["sections"].get(s, [])]
    stories = [s for s in (to_story(c, history_titles, last_run) for c in cluster(all_items, th)) if not s["stale"]]
    stories.sort(key=lambda s: s["score"], reverse=True)

    lim = SETTINGS["limits"]
    top = [s for s in stories if s["section"] in ("world", "india", "business", "tech")][: lim["top_stories"] + 10]
    top_ids = {s["id"] for s in top[: lim["top_stories"]]}

    by_section: dict[str, list] = {}
    for sec in sections:
        # re-cluster within the section so local stories (one city) rank among themselves
        sec_items = rss["sections"].get(sec, [])
        sec_stories = [s for s in (to_story(c, history_titles, last_run) for c in cluster(sec_items, th)) if not s["stale"]]
        sec_stories = [s for s in sec_stories if s["id"] not in top_ids]
        sec_stories.sort(key=lambda s: s["score"], reverse=True)
        by_section[sec] = sec_stories[:15]

    data = {"top": top, "sections": by_section}
    save_json(RAW / "ranked.json", data)
    for s in top[:8]:
        log.info("TOP %d outlets %.2f | %s", s["n_outlets"], s["score"], s["title"][:90])
    return data


if __name__ == "__main__":
    run()
