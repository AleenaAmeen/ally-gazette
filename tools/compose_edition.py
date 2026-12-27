"""Select items within the page budget, call Gemini once (batched), apply fallbacks.

Reads .tmp/raw/{ranked,rss,markets,social,space,misc}.json + state/history.json
Writes .tmp/raw/edition.json (everything the renderer needs).
"""
from __future__ import annotations

import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from rapidfuzz import fuzz

sys.path.insert(0, str(Path(__file__).parent))
import summarize_gemini as gem  # noqa: E402
from common import RAW, SETTINGS, STATE, TZ, cfg, is_clean, load_json, log, now, save_json  # noqa: E402

DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


def first_sentence(text: str, max_words: int = 28) -> str:
    text = (text or "").strip()
    # split at a sentence end, but not after initials like "A." or "Dr."
    s = re.split(r"(?<=[a-z0-9\"')][.!?])\s+(?=[A-Z])", text, maxsplit=1)[0]
    words = s.split()
    if len(words) < 6:
        words = text.split()
    return " ".join(words[:max_words]) + ("…" if len(words) > max_words else "")


def is_promo(title: str) -> bool:
    """A social-media caption posing as a headline: several hashtags, or far too long."""
    return len(re.findall(r"#\w+", title)) >= 2 or len(title.split()) > 30


def upcoming(launches: list[dict]) -> list[dict]:
    """Launch Library keeps a launch in its "upcoming" list for a while after lift-off: drop those."""
    t = datetime.now(timezone.utc)
    return [x for x in launches if x.get("net") and datetime.fromisoformat(x["net"].replace("Z", "+00:00")) > t]


def slim(story: dict) -> dict:
    return {"id": story["id"], "title": story["title"], "link": story["link"], "summary": story.get("summary", ""),
            "outlets": story["outlets"], "n_outlets": story["n_outlets"], "developing": story["developing"],
            "sources": story["items"][:4], "key": story["key"]}


def merge_top(ranked: dict) -> list[dict]:
    """Optional Gemini call #1: merge candidates that fuzzy matching kept apart."""
    cands = ranked["top"][:20]
    groups = gem.merge_clusters([{"id": c["id"], "title": c["title"]} for c in cands]) if gem.available() else None
    if not groups:
        return cands
    by_id = {c["id"]: c for c in cands}
    merged, used = [], set()
    for g in groups:
        members = [by_id[i] for i in g if i in by_id and i not in used]
        if len(members) < 2:
            continue
        base = dict(max(members, key=lambda m: m["score"]))
        outlets = sorted({o for m in members for o in m["outlets"]})
        base.update(outlets=outlets, n_outlets=len(outlets), items=[i for m in members for i in m["items"]][:6],
                    score=sum(m["score"] for m in members))
        merged.append(base)
        used.update(m["id"] for m in members)
    merged += [c for c in cands if c["id"] not in used]
    merged.sort(key=lambda s: s["score"], reverse=True)
    return merged


def pick_sections(ranked: dict, top: list[dict], lim: dict, drop: set) -> dict:
    chosen_keys = [t["key"] for t in top]
    out = {}
    for sec in ["world", "india", "hyderabad", "tech", "space"]:
        picks = []
        for s in ranked["sections"].get(sec, []):
            if any(fuzz.token_set_ratio(s["key"], k) >= 75 for k in chosen_keys):
                continue
            picks.append(slim(s))
            chosen_keys.append(s["key"])
            if len(picks) >= lim.get(sec, 3) - (1 if sec in drop else 0):
                break
        out[sec] = picks
    return out


def pick_platforms(hist: dict, n: int = 2) -> list[dict]:
    plats = cfg("ai_platforms")["platforms"]
    used = set(hist.get("platforms", []))
    out = []
    for tier in ("popular", "hidden"):
        pool = [p for p in plats if p["tier"] == tier and p["name"] not in used] or [p for p in plats if p["tier"] == tier]
        out.append(pool[0])
    return out[:n]


SPECIALS = {
    "markets_week": 'Return {"title": "The week ahead", "bullets": [4 bullets, <= 20 words each, about what to watch '
                    'in Indian and global markets this week, based ONLY on the business headlines in input.business]}',
    "space_deep": 'Return {"title": "Space this week", "bullets": [3 bullets <= 22 words on the most interesting space '
                  'stories in input.space_extra and launches in input.launches]}',
    "reddit_best": "Return null.",
    "github_deep": 'Return {"title": "Open-source picks", "bullets": [3 bullets <= 22 words: what the most interesting '
                   'repos in input.github do and who would use them]}',
    "build_recipe": 'Return null (put 3 ideas in "ideas" instead of 2).',
    "weekend": 'Return {"title": "Weekend culture", "bullets": [4 bullets <= 20 words from input.trends about '
               'entertainment, fashion, gaming and social media]}',
    "week_review": 'Return {"title": "The week in 10 stories", "bullets": [10 bullets "<Day>: <= 14 words" '
                   'chosen from input.week_headlines, most important first; use several from the same day if needed; '
                   'fewer than 10 only if there are fewer than 10 different stories]}',
}


def run(day: str | None = None) -> dict:
    lim = SETTINGS["limits"]
    ranked, rss = load_json(RAW / "ranked.json"), load_json(RAW / "rss.json")
    markets = load_json(RAW / "markets.json", {}) or {}
    social = load_json(RAW / "social.json", {}) or {}
    space = load_json(RAW / "space.json", {}) or {}
    misc = load_json(RAW / "misc.json", {}) or {}
    hist = load_json(STATE / "history.json", {"stories": {}, "platforms": [], "editions": []})

    today = now()
    day = day or DAYS[today.weekday()]
    edition = dict(cfg("editions")[day], day=day)
    special = edition["special"]

    # The day special replaces the regular slot for that topic (keeps the 2-page budget).
    drop = {"space"} if special == "space_deep" else set()

    top_all = merge_top(ranked)
    top = [slim(s) for s in top_all[: lim["top_stories"]]]
    sections = pick_sections(ranked, top, lim, drop)

    # social pulse: Reddit, or Hacker News + Google Trends when Reddit is blocked
    reddit = [r for r in social.get("reddit") or [] if is_clean(r["title"])]
    n_reddit = 6 if special == "reddit_best" else lim["reddit"]
    hn = [h for h in (social.get("hn") or {}).get("front", []) if is_clean(h["title"])]
    show_hn = [h for h in (social.get("hn") or {}).get("show", []) if is_clean(h["title"])]
    github = [g for g in social.get("github") or [] if is_clean(g["name"], g["desc"])]
    pulse = {
        "reddit": reddit[:n_reddit],
        "hn": [] if reddit else hn[: (6 if special == "reddit_best" else lim["reddit"])],
        "x": [x for x in social.get("x_india") or [] if is_clean(x)][: lim["x_trends"]],
        "x_world": [x for x in social.get("x_world") or [] if is_clean(x)][:4],
        "github": github[: (5 if special == "github_deep" else lim["github"])],
        "show_hn": show_hn[:3] if special == "github_deep" else [],
    }

    gtrends = [g for g in rss["sections"].get("google_trends", []) if is_clean(g["title"], g.get("news", ""))]
    trend_topics = [{"label": w["label"], "items": ([i for i in w["items"] if not is_promo(i["title"])] or w["items"])[:2]}
                    for w in (misc.get("watchlist") or [])]
    launches = upcoming(space.get("launches") or [])
    platforms = pick_platforms(hist, lim["platforms"])

    week_headlines = [{"date": e["date"], "titles": e["top"][:4]} for e in hist.get("editions", [])[-7:]]

    payload = {
        "top_stories": [{"id": s["id"], "title": s["title"], "snippet": s["summary"][:240],
                         "other_headlines": [i["title"] for i in s["sources"][1:3]]} for s in top],
        "sections": {k: [{"id": s["id"], "title": s["title"], "snippet": s["summary"][:200]} for s in v]
                     for k, v in sections.items()},
        "markets": [{"name": t["name"], "value": round(t["value"], 2), "change_pct": t["change_pct"] and round(t["change_pct"], 2)}
                    for t in markets.get("tiles", [])],
        "gainers": markets.get("gainers", []), "losers": markets.get("losers", []),
        "ai_news": [s["title"] for s in ranked["sections"].get("tech", [])[:10]],
        "show_hn": [h["title"] for h in show_hn[:8]],
        "product_hunt": [i["title"] for i in rss["sections"].get("product_hunt", [])[:10]],
        "platforms_today": [{"name": p["name"], "use": p["use"]} for p in platforms],
        "trends": [{"label": t["label"], "headlines": [i["title"] for i in t["items"]]} for t in trend_topics]
                  + [{"label": "Google Trends India", "headlines": [g["title"] for g in gtrends[:8]]}],
        "business": [s["title"] for s in ranked["sections"].get("business", [])[:12]],
        "space_extra": [s["title"] for s in ranked["sections"].get("space", [])[:8]],
        "launches": [f'{l["name"]} ({l["provider"]}, {l["net"][:10]})' for l in launches[:6]],
        "github": [f'{g["name"]}: {g["desc"]}' for g in pulse["github"]],
        "week_headlines": week_headlines,
        "n_ideas": 3 if special == "build_recipe" else lim["ideas"],
    }

    written = gem.write_edition(payload, SPECIALS.get(special, "Return null.")) if gem.available() else None
    items_w = (written or {}).get("items", {})

    def apply(s: dict, top_story: bool = False) -> dict:
        w = items_w.get(s["id"], {})
        s["headline"] = w.get("headline") or s["title"]
        s["blurb"] = w.get("summary") or first_sentence(s["summary"])
        s["why"] = w.get("why", "") if top_story else ""
        return s

    top = [apply(s, True) for s in top]
    sections = {k: [apply(s) for s in v] for k, v in sections.items()}

    # Trends: Gemini line per label, or fall back to the first headline
    tlines = {t["label"]: t["line"] for t in (written or {}).get("trends", []) if isinstance(t, dict)}
    trends = []
    for t in trend_topics:
        if t["items"]:
            trends.append({"label": t["label"], "line": tlines.get(t["label"]) or first_sentence(re.sub(r"(\s*#\w+)+\s*$", "", t["items"][0]["title"]), 20),
                           "link": t["items"][0]["link"]})
    rising = [{"title": g["title"], "traffic": g.get("traffic", ""), "news": g.get("news", "")} for g in gtrends[:6]]

    tips = {p["name"]: p["tip"] for p in (written or {}).get("platforms", []) if isinstance(p, dict)}
    for p in platforms:
        p["tip"] = tips.get(p["name"], "")

    tiles = markets.get("tiles", [])
    def auto_market_line() -> str:
        bits = [f'{t["name"]} {"▲" if (t["change_pct"] or 0) >= 0 else "▼"}{abs(t["change_pct"] or 0):.2f}%'
                for t in tiles if t["name"] in ("Nifty 50", "S&P 500", "Gold ₹/10g") and t.get("change_pct") is not None]
        return " · ".join(bits)

    n_trends = 2 if special in ("weekend",) else lim["trends"]
    ed = {
        "date": today.strftime("%Y-%m-%d"),
        "date_long": today.strftime("%A, %d %B %Y"),
        "generated": today.strftime("%d %b %Y, %H:%M IST"),
        "edition": edition,
        "weather": misc.get("weather"),
        "markets": {**markets, "line": (written or {}).get("market_line") or auto_market_line()},
        "top": top,
        "sections": sections,
        "launches": launches[: (4 if special == "space_deep" else 1)],
        "apod": space.get("apod") if special == "space_deep" else None,
        "trends": trends[:n_trends],
        "rising": rising[: (4 if special == "weekend" else 3)],
        "wiki": [w for w in misc.get("wiki") or [] if is_clean(w["title"])][:3],
        "pulse": pulse,
        "ideas": (written or {}).get("ideas", [])[: payload["n_ideas"]],
        "platforms": platforms,
        "recipes": (misc.get("recipes") or [])[:1] if special in ("build_recipe", "weekend") else [],
        "special": (written or {}).get("special"),
        "ai_written": bool(written),
        "gemini_calls": gem.calls_used(),
    }
    # The model may return fewer than 10 bullets: make the title state the real number.
    if special == "week_review" and isinstance(ed["special"], dict) and ed["special"].get("bullets"):
        bullets = ed["special"]["bullets"][:10]
        ed["special"] = {"title": f"The week in {len(bullets)} stories", "bullets": bullets}
    # Fallback specials that need no AI
    if not ed["special"] and special == "week_review" and week_headlines:
        ed["special"] = {"title": "The week in review",
                         "bullets": [f'{datetime.fromisoformat(e["date"]).strftime("%a")}: {e["titles"][0]}'
                                     for e in week_headlines if e["titles"]]}
    save_json(RAW / "edition.json", ed)
    log.info("composed %s (%s): top=%d ai=%s calls=%d", ed["date"], edition["name"], len(top), ed["ai_written"], gem.calls_used())
    return ed


if __name__ == "__main__":
    run(sys.argv[1] if len(sys.argv) > 1 else None)
