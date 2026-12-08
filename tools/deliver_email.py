"""Gmail delivery over SMTP with an app password.
Env: GMAIL_ADDRESS, GMAIL_APP_PASSWORD, EMAIL_TO (optional, comma list; defaults to GMAIL_ADDRESS)."""
from __future__ import annotations

import os
import smtplib
import sys
from email.mime.image import MIMEImage
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from common import OUT, RAW, load_json, log  # noqa: E402


def send() -> bool:
    user, pw = os.environ.get("GMAIL_ADDRESS"), os.environ.get("GMAIL_APP_PASSWORD")
    if not user or not pw:
        log.warning("email: GMAIL_ADDRESS / GMAIL_APP_PASSWORD not set, skipping")
        return False
    to = [a.strip() for a in (os.environ.get("EMAIL_TO") or user).split(",") if a.strip()]
    e = load_json(RAW / "edition.json")
    msg = MIMEMultipart("related")
    msg["Subject"] = f"☕ Ally Gazette · {e['edition']['name']} · {e['top'][0]['headline'] if e['top'] else e['date']}"
    msg["From"] = f"Ally Gazette <{user}>"
    msg["To"] = ", ".join(to)
    alt = MIMEMultipart("alternative")
    text = "\n".join(f"{i}. {s['headline']}" for i, s in enumerate(e["top"], 1))
    alt.attach(MIMEText(text, "plain", "utf-8"))
    alt.attach(MIMEText((OUT / "email.html").read_text(encoding="utf-8"), "html", "utf-8"))
    msg.attach(alt)
    card = OUT / "site" / "front-card.png"
    if card.exists():
        img = MIMEImage(card.read_bytes(), name="ally-gazette.png")
        img.add_header("Content-Disposition", "attachment", filename=f"ally-gazette-{e['date']}.png")
        msg.attach(img)
    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=60) as s:
            s.login(user, pw)
            s.sendmail(user, to, msg.as_string())
        log.info("email: sent to %d recipient(s)", len(to))
        return True
    except Exception as ex:  # noqa: BLE001
        log.warning("email failed: %s", ex)
        return False


if __name__ == "__main__":
    send()
