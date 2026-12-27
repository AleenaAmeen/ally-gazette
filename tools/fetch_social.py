"""Social pulse -> .tmp/raw/social.json
Reddit (public .rss, sequential + polite delay), X trends (trends24.in scrape),
GitHub (Search API: new repos by stars), Hacker News (Algolia front page + Show HN).
Every source is optional; failures are listed under "failed".
"""
from __future__ import annotations

import html
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import feedparser

sys.path.insert(0, str(Path(__file__).parent))
from common import RAW, cfg, get, log, save_json, session  # noqa: E402


def reddit(subs: list[str], per_sub: int = 3) -> list[dict]:
    posts = []
    s = session()
    for sub in subs:
        for attempt in range(2):
            try:
                r = s.get(f"https://www.reddit.com/r/{sub}/top/.rss?t=day&limit={per_sub}", timeout=20)
                if r.status_code == 429:
                    time.sleep(6)
                    continue
                r.raise_for_status()
                for e in feedparser.parse(r.content).entries[:per_sub]:
                    posts.append({"sub": sub, "title": html.unescape(e.get("title", "")), "link": e.get("link", "")})
                break
            except Exception as ex:  # noqa: BLE001
                log.warning("reddit r/%s failed: %s", sub, ex)
                break
        time.sleep(2.5)
    return posts


def x_trends(place: str = "india", n: int = 10) -> list[str]:
    # Decode as UTF-8 ourselves: the site sends no charset, so .text guesses Latin-1 and garbles Hindi tags.
    t = get(f"https://trends24.in/{place}/").content.decode("utf-8", errors="replace")
    names = re.findall(r'<a[^>]*href="https://(?:twitter|x)\.com/search\?q=[^"]*"[^>]*>([^<]+)</a>', t)
    seen, out = set(), []
    for nm in names:
        nm = html.unescape(nm).strip()
        if nm and nm not in seen:
            seen.add(nm)
            out.append(nm)
        if len(out) >= n:
            break
    return out


def github_repos(n: int = 8) -> list[dict]:
    since = (datetime.now(timezone.utc) - timedelta(days=7)).strftime("%Y-%m-%d")
    headers = {"Accept": "application/vnd.github+json"}
    if os.environ.get("GITHUB_TOKEN"):
        headers["Authorization"] = f"Bearer {os.environ['GITHUB_TOKEN']}"
    r = get(f"https://api.github.com/search/repositories?q=created:>{since}&sort=stars&order=desc&per_page={n}", headers=headers)
    return [{"name": i["full_name"], "desc": (i["description"] or "")[:160], "stars": i["stargazers_count"],
             "lang": i["language"], "link": i["html_url"]} for i in r.json()["items"]]


def hacker_news() -> dict:
    since = int((datetime.now(timezone.utc) - timedelta(hours=24)).timestamp())
    def q(tags: str, n: int):
        r = get(f"https://hn.algolia.com/api/v1/search?tags={tags}&numericFilters=created_at_i>{since}&hitsPerPage={n}")
        hits = sorted(r.json()["hits"], key=lambda h: h.get("points") or 0, reverse=True)
        return [{"title": h["title"], "points": h.get("points"), "link": h.get("url") or f"https://news.ycombinator.com/item?id={h['objectID']}",
                 "hn": f"https://news.ycombinator.com/item?id={h['objectID']}"} for h in hits[:n]]
    return {"front": q("story", 30)[:10], "show": q("show_hn", 30)[:8]}


def run() -> dict:
    src = cfg("sources")
    data, failed = {}, []
    for key, fn in [("x_india", lambda: x_trends("india")), ("x_world", lambda: x_trends("")),
                    ("github", github_repos), ("hn", hacker_news),
                    ("reddit", lambda: reddit(src.get("reddit_subs", [])))]:
        try:
            data[key] = fn()
            if not data[key]:
                failed.append(key)
        except Exception as e:  # noqa: BLE001
            log.warning("%s failed: %s", key, e)
            data[key] = [] if key != "hn" else {"front": [], "show": []}
            failed.append(key)
    data["failed"] = failed
    save_json(RAW / "social.json", data)
    log.info("social: reddit=%d x_in=%d x_w=%d github=%d hn=%d failed=%s", len(data["reddit"]), len(data["x_india"]),
             len(data["x_world"]), len(data["github"]), len(data["hn"]["front"]), failed)
    return data


if __name__ == "__main__":
    run()
