"""Shared helpers: paths, config, HTTP session, JSON IO, logging."""
from __future__ import annotations

import json
import logging
import os
from datetime import datetime
from pathlib import Path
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


def session() -> requests.Session:
    s = requests.Session()
    s.headers.update({"User-Agent": UA, "Accept": "*/*"})
    return s


def get(url: str, timeout: int = 20, **kw) -> requests.Response:
    r = session().get(url, timeout=timeout, **kw)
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
