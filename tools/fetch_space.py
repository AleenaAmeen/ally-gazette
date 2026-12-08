"""Space -> .tmp/raw/space.json : upcoming launches (Launch Library 2) + NASA APOD."""
from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from common import RAW, get, log, save_json  # noqa: E402


def run() -> dict:
    data, failed = {"launches": [], "apod": None}, []
    try:
        r = get("https://ll.thespacedevs.com/2.3.0/launches/upcoming/?limit=8&mode=normal", timeout=30)
        for l in r.json()["results"]:
            data["launches"].append({
                "name": l["name"], "net": l["net"],
                "provider": (l.get("launch_service_provider") or {}).get("name", ""),
                "status": (l.get("status") or {}).get("abbrev", ""),
                "pad": ((l.get("pad") or {}).get("location") or {}).get("name", ""),
                "mission": ((l.get("mission") or {}).get("description") or "")[:200],
            })
    except Exception as e:  # noqa: BLE001
        log.warning("launches failed: %s", e)
        failed.append("launches")
    try:
        key = os.environ.get("NASA_API_KEY") or "DEMO_KEY"  # unset secrets arrive as ""
        j = get(f"https://api.nasa.gov/planetary/apod?api_key={key}", timeout=30).json()
        data["apod"] = {"title": j.get("title"), "url": j.get("url"), "media": j.get("media_type"),
                        "explanation": (j.get("explanation") or "")[:400]}
    except Exception as e:  # noqa: BLE001
        log.warning("apod failed: %s", e)
        failed.append("apod")
    data["failed"] = failed
    save_json(RAW / "space.json", data)
    log.info("space: %d launches, apod=%s", len(data["launches"]), bool(data["apod"]))
    return data


if __name__ == "__main__":
    run()
