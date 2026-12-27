"""Markets, FX, crypto, gold/silver -> .tmp/raw/markets.json

Primary: yfinance. Fallback per ticker: Yahoo v8 chart API via plain requests.
Gold/silver/USDINR/BTC extra fallbacks: gold-api.com, open.er-api.com, CoinGecko.
Gold is reported as INR per 10 g (international spot equivalent, excl. duty/GST).
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from common import RAW, SETTINGS, get, log, save_json  # noqa: E402

TROY_OZ_G = 31.1034768


def yf_history(symbol: str, period: str = "1mo") -> list[tuple[str, float]]:
    try:
        import yfinance as yf
        h = yf.Ticker(symbol).history(period=period, interval="1d")
        rows = [(d.strftime("%Y-%m-%d"), float(c)) for d, c in h["Close"].dropna().items()]
        if rows:
            return rows
    except Exception as e:  # noqa: BLE001
        log.warning("yfinance %s failed: %s", symbol, e)
    return yahoo_chart(symbol, period)


def yahoo_chart(symbol: str, period: str = "1mo") -> list[tuple[str, float]]:
    from datetime import datetime, timezone
    from urllib.parse import quote
    for host in ("query2", "query1"):
        try:
            r = get(f"https://{host}.finance.yahoo.com/v8/finance/chart/{quote(symbol)}?range={period}&interval=1d")
            res = r.json()["chart"]["result"][0]
            closes = res["indicators"]["quote"][0]["close"]
            return [(datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%d"), float(c))
                    for t, c in zip(res["timestamp"], closes) if c is not None]
        except Exception as e:  # noqa: BLE001
            log.warning("yahoo chart %s (%s) failed: %s", symbol, host, e)
    return []


def tile(name: str, series: list[tuple[str, float]], unit: str) -> dict | None:
    if len(series) < 2:
        return None
    last, prev = series[-1][1], series[-2][1]
    return {
        "name": name, "unit": unit, "value": last, "prev": prev,
        "change_pct": (last - prev) / prev * 100 if prev else 0.0,
        "spark": [round(v, 4) for _, v in series[-12:]],
        "asof": series[-1][0],
    }


def spot_fallbacks() -> dict:
    out = {}
    try:
        out["gold_usd_oz"] = float(get("https://api.gold-api.com/price/XAU").json()["price"])
        out["silver_usd_oz"] = float(get("https://api.gold-api.com/price/XAG").json()["price"])
    except Exception as e:  # noqa: BLE001
        log.warning("gold-api failed: %s", e)
    try:
        out["usdinr"] = float(get("https://open.er-api.com/v6/latest/USD").json()["rates"]["INR"])
    except Exception as e:  # noqa: BLE001
        log.warning("er-api failed: %s", e)
    try:
        j = get("https://api.coingecko.com/api/v3/simple/price?ids=bitcoin&vs_currencies=usd&include_24hr_change=true").json()
        out["btc"] = (float(j["bitcoin"]["usd"]), float(j["bitcoin"]["usd_24h_change"]))
    except Exception as e:  # noqa: BLE001
        log.warning("coingecko failed: %s", e)
    return out


def run() -> dict:
    m = SETTINGS["markets"]
    tiles, failed = [], []
    series_cache = {}
    for name, (sym, unit) in m["tickers"].items():
        s = yf_history(sym)
        series_cache[sym] = s
        t = tile(name, s, unit)
        (tiles.append(t) if t else failed.append(name))

    fb = None
    # USD/INR series for conversions
    fx = series_cache.get("USDINR=X") or []
    gold = yf_history(m["gold"], "3mo")
    silver = yf_history(m["silver"], "1mo")
    gold_inr = []
    if gold and fx:
        fx_map = dict(fx)
        last_fx = fx[-1][1]
        gold_inr = [(d, v * fx_map.get(d, last_fx) / TROY_OZ_G * 10) for d, v in gold]
    if not gold_inr:
        fb = fb or spot_fallbacks()
        if "gold_usd_oz" in fb and "usdinr" in fb:
            gold_inr = [("today", fb["gold_usd_oz"] * fb["usdinr"] / TROY_OZ_G * 10)]
    gold_tile = tile("Gold ₹/10g", gold_inr, "₹") if len(gold_inr) > 1 else (
        {"name": "Gold ₹/10g", "unit": "₹", "value": gold_inr[0][1], "change_pct": None, "spark": [], "asof": "today"}
        if gold_inr else None)
    if gold_tile:
        tiles.insert(4, gold_tile)
    else:
        failed.append("Gold")

    # BTC fallback
    if "Bitcoin" in failed:
        fb = fb or spot_fallbacks()
        if "btc" in fb:
            tiles.append({"name": "Bitcoin", "unit": "$", "value": fb["btc"][0], "change_pct": fb["btc"][1], "spark": [], "asof": "today"})
            failed.remove("Bitcoin")

    # Nifty movers
    movers = []
    try:
        import yfinance as yf
        h = yf.download(m["nifty_movers"], period="5d", interval="1d", progress=False, auto_adjust=True)["Close"]
        for sym in m["nifty_movers"]:
            col = h[sym].dropna()
            if len(col) >= 2:
                movers.append({"symbol": sym.replace(".NS", ""), "price": float(col.iloc[-1]),
                               "change_pct": float((col.iloc[-1] - col.iloc[-2]) / col.iloc[-2] * 100)})
    except Exception as e:  # noqa: BLE001
        log.warning("movers failed: %s", e)
    movers.sort(key=lambda x: x["change_pct"], reverse=True)
    # On a day when most stocks fall, the "top 3" can include a faller: keep only real gains and real losses.
    gainers = [x for x in movers if x["change_pct"] >= 0.005]
    losers = [x for x in reversed(movers) if x["change_pct"] <= -0.005]

    data = {
        "tiles": tiles,
        "gold_inr_series": [(d, round(v, 0)) for d, v in gold_inr[-60:]],
        "silver_inr_kg": (silver[-1][1] * fx[-1][1] / TROY_OZ_G * 1000) if silver and fx else None,
        "gainers": gainers[:3],
        "losers": losers[:3],
        "failed": failed,
    }
    save_json(RAW / "markets.json", data)
    for t in tiles:
        cp = t["change_pct"]
        log.info("%-12s %12.2f %s", t["name"], t["value"], f"{cp:+.2f}%" if cp is not None else "")
    return data


if __name__ == "__main__":
    run()
