"""Weather, trend watchlist (Google News), Wikipedia most-viewed, recipes -> .tmp/raw/misc.json"""
from __future__ import annotations

import random
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote_plus

import feedparser

sys.path.insert(0, str(Path(__file__).parent))
from common import RAW, SETTINGS, cfg, get, log, save_json  # noqa: E402

WMO = {0: "Clear", 1: "Mostly clear", 2: "Partly cloudy", 3: "Overcast", 45: "Fog", 48: "Fog", 51: "Drizzle",
       53: "Drizzle", 55: "Drizzle", 61: "Light rain", 63: "Rain", 65: "Heavy rain", 80: "Showers", 81: "Showers",
       82: "Heavy showers", 95: "Thunderstorm", 96: "Thunderstorm", 99: "Thunderstorm"}


def weather() -> dict:
    c = SETTINGS["city"]
    j = get(f"https://api.open-meteo.com/v1/forecast?latitude={c['lat']}&longitude={c['lon']}"
            "&current=temperature_2m,weather_code&daily=temperature_2m_max,temperature_2m_min,precipitation_probability_max"
            "&timezone=Asia%2FKolkata&forecast_days=1").json()
    return {"city": c["name"], "temp": round(j["current"]["temperature_2m"]),
            "desc": WMO.get(j["current"]["weather_code"], ""), "max": round(j["daily"]["temperature_2m_max"][0]),
            "min": round(j["daily"]["temperature_2m_min"][0]), "rain": j["daily"]["precipitation_probability_max"][0]}


def watchlist() -> list[dict]:
    out = []
    for t in cfg("watchlist").get("topics", []):
        url = f"https://news.google.com/rss/search?q={quote_plus(t['query'] + ' when:2d')}&hl=en-IN&gl=IN&ceid=IN:en"
        try:
            entries = feedparser.parse(get(url).content).entries[:4]
            out.append({"label": t["label"], "items": [
                {"title": re.sub(r"\s+-\s+[^-]{2,60}$", "", e.title), "link": e.link,
                 "outlet": (e.get("source") or {}).get("title", "")} for e in entries]})
        except Exception as e:  # noqa: BLE001
            log.warning("watchlist %s failed: %s", t["label"], e)
    return out


def wiki_top(n: int = 8) -> list[dict]:
    d = datetime.now(timezone.utc) - timedelta(days=1)
    j = get(f"https://wikimedia.org/api/rest_v1/metrics/pageviews/top/en.wikipedia/all-access/{d:%Y/%m/%d}").json()
    skip = re.compile(r"^(Main_Page|Special:|Wikipedia:|Portal:|File:|Help:|Talk:|.*_\(disambiguation\))")
    arts = [a for a in j["items"][0]["articles"] if not skip.match(a["article"]) and a["article"] != "-"]
    return [{"title": a["article"].replace("_", " "), "views": a["views"],
             "link": f"https://en.wikipedia.org/wiki/{a['article']}"} for a in arts[:n]]


def recipes(n: int = 2) -> list[dict]:
    # TheMealDB "area" filter is unreliable; search a rotating Indian dish list, plus one random dish.
    dishes = ["biryani", "dal", "paneer", "curry", "masala", "tandoori", "korma", "samosa", "dosa", "kheer", "naan", "chickpea"]
    random.seed(datetime.now().strftime("%Y%W%w"))
    out = []
    for q in random.sample(dishes, 4):
        meals = get(f"https://www.themealdb.com/api/json/v1/1/search.php?s={q}").json().get("meals") or []
        if meals:
            out.append(random.choice(meals))
        if len(out) >= n - 1:
            break
    out += get("https://www.themealdb.com/api/json/v1/1/random.php").json().get("meals") or []
    res = []
    for m in out[:n]:
        ings = [f"{(m.get(f'strMeasure{i}') or '').strip()} {m.get(f'strIngredient{i}')}".strip()
                for i in range(1, 21) if (m.get(f"strIngredient{i}") or "").strip()]
        res.append({"name": m["strMeal"], "area": m.get("strArea"), "category": m.get("strCategory"),
                    "thumb": m.get("strMealThumb"), "ingredients": ings[:10], "n_ingredients": len(ings),
                    "instructions": (m.get("strInstructions") or "")[:600], "link": m.get("strSource") or m.get("strYoutube") or ""})
    return res


def run() -> dict:
    data, failed = {}, []
    for key, fn in [("weather", weather), ("watchlist", watchlist), ("wiki", wiki_top), ("recipes", recipes)]:
        try:
            data[key] = fn()
        except Exception as e:  # noqa: BLE001
            log.warning("%s failed: %s", key, e)
            data[key] = None
            failed.append(key)
    data["failed"] = failed
    save_json(RAW / "misc.json", data)
    log.info("misc: weather=%s watch=%d wiki=%d recipes=%d failed=%s", bool(data["weather"]), len(data["watchlist"] or []),
             len(data["wiki"] or []), len(data["recipes"] or []), failed)
    return data


if __name__ == "__main__":
    run()
