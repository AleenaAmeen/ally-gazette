"""Ally Gazette orchestrator.

  python tools/run_edition.py                 full run: fetch, rank, write, render, deliver, update state
  python tools/run_edition.py --no-deliver    build only (no Telegram/email)
  python tools/run_edition.py --dry-run       build only and do NOT update state/history.json
  python tools/run_edition.py --day fri       force a day-of-week edition (mon..sun)
  python tools/run_edition.py --skip-fetch    reuse .tmp/raw/*.json (fast re-render)
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import sys
import traceback
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import cluster_rank  # noqa: E402
import compose_edition  # noqa: E402
import deliver_email  # noqa: E402
import deliver_telegram  # noqa: E402
import fetch_markets  # noqa: E402
import fetch_misc  # noqa: E402
import fetch_rss  # noqa: E402
import fetch_social  # noqa: E402
import fetch_space  # noqa: E402
import render_report  # noqa: E402
from common import RAW, SETTINGS, STATE, load_json, log, now, save_json, site_url  # noqa: E402


def update_history(ed: dict) -> None:
    path = STATE / "history.json"
    h = load_json(path, {"stories": {}, "platforms": [], "editions": []})
    today = ed["date"]
    for s in ed["top"] + [s for v in ed["sections"].values() for s in v]:
        h["stories"][s["id"]] = {"key": s["key"], "date": today}
    cutoff = (datetime.fromisoformat(today) - timedelta(days=4)).strftime("%Y-%m-%d")
    h["stories"] = {k: v for k, v in h["stories"].items() if v["date"] >= cutoff}
    plats = h.get("platforms", []) + [p["name"] for p in ed["platforms"]]
    h["platforms"] = plats[-24:]  # rotate through the seed list before repeating
    eds = [e for e in h.get("editions", []) if e["date"] != today]
    eds.append({"date": today, "edition": ed["edition"]["name"], "top": [s["headline"] for s in ed["top"]]})
    h["editions"] = eds[-14:]
    h["last_run"] = datetime.now(timezone.utc).isoformat()
    save_json(path, h)
    log.info("history updated (%d stories, %d editions)", len(h["stories"]), len(h["editions"]))


def gem_expected(ed: dict) -> bool:
    import os
    return bool(os.environ.get("GEMINI_API_KEY")) and not ed["ai_written"]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-deliver", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--skip-fetch", action="store_true")
    ap.add_argument("--day", choices=compose_edition.DAYS)
    a = ap.parse_args()
    step = "start"
    try:
        if not a.skip_fetch:
            step = "fetch"
            fetchers = {"rss": fetch_rss.run, "markets": fetch_markets.run, "social": fetch_social.run,
                        "space": fetch_space.run, "misc": fetch_misc.run}
            with cf.ThreadPoolExecutor(max_workers=5) as ex:
                futs = {ex.submit(fn): name for name, fn in fetchers.items()}
                for f in cf.as_completed(futs):
                    name = futs[f]
                    try:
                        f.result()
                    except Exception as e:  # noqa: BLE001 - one source failing must not stop the edition
                        log.error("fetcher %s crashed: %s", name, e)
                        if name == "rss":
                            raise
                        save_json(RAW / f"{name}.json", {"failed": [name]})
        step = "rank"
        cluster_rank.run()
        step = "compose"
        ed = compose_edition.run(a.day)
        if not ed["top"]:
            raise RuntimeError("no top stories: news feeds returned nothing")
        step = "render"
        info = render_report.run()

        if not (a.no_deliver or a.dry_run):
            step = "deliver"
            url = info["edition_url"] or site_url()
            d = SETTINGS.get("delivery", {})
            sent = []
            if d.get("telegram", True):
                sent.append(deliver_telegram.send(url))
            if d.get("email", True):
                sent.append(deliver_email.send())
            if sent and not any(sent):
                log.warning("no delivery channel succeeded")
        if not a.dry_run:
            step = "state"
            update_history(ed)
        if gem_expected(ed) and not a.dry_run:
            deliver_telegram.alert("Gemini is configured but no AI summaries were written today "
                                   "(model retired? quota?). Check gemini.model in config/settings.yaml.")
        problems = []
        for name in ("rss", "markets", "social", "space", "misc"):
            problems += (load_json(RAW / f"{name}.json", {}) or {}).get("failed", [])
        log.info("DONE %s · %d words · AI=%s · failed sources: %s", ed["date"], info["words"], ed["ai_written"], problems or "none")
        return 0
    except Exception as e:  # noqa: BLE001
        tb = traceback.format_exc()
        log.error("edition failed at %s: %s\n%s", step, e, tb)
        if not a.dry_run:
            deliver_telegram.alert(f"edition failed at step '{step}': {e}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
