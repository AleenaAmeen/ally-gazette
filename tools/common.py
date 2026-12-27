"""Shared helpers: paths, config, HTTP session, JSON IO, logging."""
from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

import requests
import yaml

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "config"
TMP = ROOT / ".tmp"
RAW = TMP / "raw"
OUT = TMP / "out"
STATE = ROOT / "state"
TEMPLATES = ROOT / "templates"

try:
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
except ImportError:
    pass

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("gazette")

UA = "AllyGazette/1.0 (personal daily news digest; +https://github.com)"


def cfg(name: str) -> dict:
    with open(CONFIG / f"{name}.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


SETTINGS = cfg("settings")
TZ = ZoneInfo(SETTINGS.get("timezone", "Asia/Kolkata"))


def now() -> datetime:
    return datetime.now(TZ)


_blocked = SETTINGS.get("blocked_terms") or []
_BLOCKED_RE = re.compile(r"(?<![a-z0-9])(?:" + "|".join(map(re.escape, _blocked)) + r")(?![a-z0-9])", re.I) if _blocked else None


def is_clean(*texts: str) -> bool:
    """False if any text contains a whole word from settings.blocked_terms."""
    return not (_BLOCKED_RE and any(_BLOCKED_RE.search(t or "") for t in texts))


def session() -> requests.Session:
    s = requests.Session()
    s.headers.update({"User-Agent": UA, "Accept": "*/*"})
    return s


# Hosts that rate-limit bursts: requests to them are spaced out (seconds between calls).
PACED_HOSTS = {"news.google.com": 1.5}
_host_locks: dict[str, threading.Lock] = {}
_host_last: dict[str, float] = {}


def get(url: str, timeout: int = 20, **kw) -> requests.Response:
    host = urlparse(url).hostname or ""
    gap = PACED_HOSTS.get(host)
    for attempt in range(2):
        if gap:
            lock = _host_locks.setdefault(host, threading.Lock())
            with lock:
                wait = _host_last.get(host, 0) + gap - time.time()
                if wait > 0:
                    time.sleep(wait)
                _host_last[host] = time.time()
        r = session().get(url, timeout=timeout, **kw)
        if r.status_code == 429 and attempt == 0:
            time.sleep(8)
            continue
        r.raise_for_status()
        return r
    r.raise_for_status()
    return r


def save_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, default=str), encoding="utf-8")


def load_json(path: Path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def site_url() -> str:
    return (os.environ.get("SITE_URL") or SETTINGS.get("site_url") or "").rstrip("/")
