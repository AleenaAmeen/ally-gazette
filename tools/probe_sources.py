"""Probe every configured source and report status + item count.

Run on GitHub Actions (workflow_dispatch) to see which sites block cloud IPs.
Usage: python tools/probe_sources.py   -> prints a table, writes .tmp/probe.json
"""
from __future__ import annotations

import concurrent.futures as cf
import re
import sys
from pathlib import Path

import feedparser

sys.path.insert(0, str(Path(__file__).parent))
from common import TMP, cfg, get, save_json  # noqa: E402


def probe_feed(name: str, url: str) -> dict:
    try:
        r = get(url, timeout=20)
        n = len(feedparser.parse(r.content).entries)
        return {"name": name, "url": url, "status": r.status_code, "items": n, "ok": n > 0}
    except Exception as e:  # noqa: BLE001
        return {"name": name, "url": url, "status": "ERR", "items": 0, "ok": False, "error": str(e)[:120]}


def probe_json(name: str, url: str, count) -> dict:
    try:
        r = get(url, timeout=20)
        n = count(r)
        return {"name": name, "url": url, "status": r.status_code, "items": n, "ok": n > 0}
    except Exception as e:  # noqa: BLE001
        return {"name": name, "url": url, "status": "ERR", "items": 0, "ok": False, "error": str(e)[:120]}


def probe_markets() -> list[dict]:
    out = []
    try:
        import yfinance as yf
        h = yf.Ticker("^NSEI").history(period="5d")
        out.append({"name": "markets: yfinance ^NSEI", "url": "yfinance", "status": 200, "items": len(h), "ok": len(h) > 0})
    except Exception as e:  # noqa: BLE001
        out.append({"name": "markets: yfinance ^NSEI", "url": "yfinance", "status": "ERR", "items": 0, "ok": False, "error": str(e)[:120]})
    return out


def probe_reddit(subs: list[str]) -> list[dict]:
    """Sequential with a delay, exactly like fetch_social.reddit (parallel requests trigger 429s)."""
    import time
    res = []
    for sub in subs:
        res.append(probe_feed(f"reddit: r/{sub}", f"https://www.reddit.com/r/{sub}/top/.rss?t=day&limit=3"))
        time.sleep(2.5)
    return res


def main() -> int:
    src = cfg("sources")
    jobs = []
    for section, feeds in src.items():
        if isinstance(feeds, list) and feeds and isinstance(feeds[0], dict):
            for f in feeds:
                jobs.append(("feed", f"{section}: {f['outlet']}", f["url"]))
    wl = cfg("watchlist").get("topics", [])[:2]
    for w in wl:
        from urllib.parse import quote_plus
        jobs.append(("feed", f"watchlist: {w['label']}",
                     f"https://news.google.com/rss/search?q={quote_plus(w['query'] + ' when:2d')}&hl=en-IN&gl=IN&ceid=IN:en"))

    json_jobs = [
        ("HN Algolia", "https://hn.algolia.com/api/v1/search?tags=front_page", lambda r: len(r.json()["hits"])),
        ("GitHub search", "https://api.github.com/search/repositories?q=created:>2025-01-01&sort=stars&per_page=5",
         lambda r: len(r.json()["items"])),
        ("Launch Library 2", "https://ll.thespacedevs.com/2.3.0/launches/upcoming/?limit=5", lambda r: len(r.json()["results"])),
        ("NASA APOD", "https://api.nasa.gov/planetary/apod?api_key=DEMO_KEY", lambda r: 1 if r.json().get("title") else 0),
        ("Open-Meteo", "https://api.open-meteo.com/v1/forecast?latitude=17.38&longitude=78.48&current=temperature_2m",
         lambda r: 1 if "current" in r.json() else 0),
        ("TheMealDB", "https://www.themealdb.com/api/json/v1/1/search.php?s=biryani", lambda r: len(r.json()["meals"] or [])),
        ("Wikipedia top", "https://wikimedia.org/api/rest_v1/metrics/pageviews/top/en.wikipedia/all-access/2025/01/01",
         lambda r: len(r.json()["items"][0]["articles"])),
        ("trends24 India (X)", "https://trends24.in/india/", lambda r: len(re.findall(
            r'<a[^>]*href="https://(?:twitter|x)\.com/search\?q=[^"]*"[^>]*>([^<]+)</a>', r.text))),
        ("markets: Yahoo v8 chart", "https://query2.finance.yahoo.com/v8/finance/chart/%5ENSEI?range=5d&interval=1d",
         lambda r: len(r.json()["chart"]["result"][0]["timestamp"])),
        ("markets: gold-api XAU", "https://api.gold-api.com/price/XAU", lambda r: 1 if r.json().get("price") else 0),
        ("markets: open.er-api USD", "https://open.er-api.com/v6/latest/USD", lambda r: 1 if r.json().get("rates", {}).get("INR") else 0),
        ("markets: CoinGecko BTC", "https://api.coingecko.com/api/v3/simple/price?ids=bitcoin&vs_currencies=usd",
         lambda r: 1 if r.json().get("bitcoin") else 0),
    ]

    results = []
    with cf.ThreadPoolExecutor(max_workers=12) as ex:
        futs = [ex.submit(probe_feed, n, u) for _, n, u in jobs]
        futs += [ex.submit(probe_json, n, u, c) for n, u, c in json_jobs]
        for f in cf.as_completed(futs):
            results.append(f.result())
    results += probe_markets()
    results += probe_reddit(src.get("reddit_subs", []))
    results.sort(key=lambda r: (r["ok"], r["name"]))

    for r in results:
        mark = "OK  " if r["ok"] else "FAIL"
        print(f"{mark} {str(r['status']):>4} {r['items']:>4}  {r['name']}  {r.get('error', '')}")
    bad = [r for r in results if not r["ok"]]
    print(f"\n{len(results) - len(bad)}/{len(results)} sources OK")
    save_json(TMP / "probe.json", results)
    # Also write a markdown summary for GitHub Actions job summary
    lines = ["| ok | status | items | source |", "|---|---|---|---|"]
    lines += [f"| {'✅' if r['ok'] else '❌'} | {r['status']} | {r['items']} | {r['name']} |" for r in results]
    (TMP / "probe.md").write_text("\n".join(lines), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
