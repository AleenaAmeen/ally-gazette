"""Telegram delivery: front-card photo + top headlines + "Read full edition" button.
Env: TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID (never committed)."""
from __future__ import annotations

import html
import os
import sys
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).parent))
from common import OUT, RAW, load_json, log  # noqa: E402

API = "https://api.telegram.org/bot{token}/{method}"


def _creds():
    t, c = os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    return (t, c) if t and c else (None, None)


def send(url: str) -> bool:
    token, chat = _creds()
    if not token:
        log.warning("telegram: TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID not set, skipping")
        return False
    e = load_json(RAW / "edition.json")
    lines = [f"<b>☕ Ally Gazette · {html.escape(e['edition']['name'])}</b>", html.escape(e["date_long"]), ""]
    for i, s in enumerate(e["top"][:5], 1):
        lines.append(f"<b>{i}.</b> {html.escape(s['headline'])} <i>({s['n_outlets']} outlets)</i>")
    if e["markets"].get("line"):
        lines += ["", "📈 " + html.escape(e["markets"]["line"])]
    caption = "\n".join(lines)[:1020]
    markup = {"inline_keyboard": [[{"text": "📰 Read full edition", "url": url}]]} if url.startswith("http") else None
    card = OUT / "site" / "front-card.png"
    data = {"chat_id": chat, "caption": caption, "parse_mode": "HTML"}
    if markup:
        import json
        data["reply_markup"] = json.dumps(markup)
    with open(card, "rb") as f:
        r = requests.post(API.format(token=token, method="sendPhoto"), data=data, files={"photo": f}, timeout=60)
    ok = r.ok and r.json().get("ok")
    log.info("telegram: %s", "sent" if ok else f"failed {r.status_code} {r.text[:200]}")
    return bool(ok)


def alert(message: str) -> None:
    token, chat = _creds()
    if not token:
        return
    try:
        requests.post(API.format(token=token, method="sendMessage"),
                      data={"chat_id": chat, "text": f"⚠️ Ally Gazette: {message}"[:4000]}, timeout=30)
    except Exception as ex:  # noqa: BLE001
        log.warning("telegram alert failed: %s", ex)


if __name__ == "__main__":
    send(sys.argv[1] if len(sys.argv) > 1 else "")
