"""Render the edition: HTML page, email HTML, latest.json, latest.txt, front-card.png, icon.png, archive.

Site layout (.tmp/out/site/, deployed to GitHub Pages; existing archive is preserved):
  index.html            today's edition
  YYYY-MM-DD/index.html archived edition
  latest.json           widget feed (iPhone Scriptable)
  latest.txt            widget feed (Rainmeter, plain text)
  front-card.png        image for Telegram / email
  archive.html          list of past editions
"""
from __future__ import annotations

import html
import json
import re
import sys
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

sys.path.insert(0, str(Path(__file__).parent))
from common import OUT, RAW, TEMPLATES, load_json, log, save_json, site_url  # noqa: E402

SITE = OUT / "site"


# ---------- formatting & charts ----------
def fmt_val(t: dict) -> str:
    v, u = t["value"], t.get("unit", "")
    if u == "₹" and v > 1000:
        return f"₹{v:,.0f}"
    if u == "₹":
        return f"₹{v:,.2f}"
    if u == "$":
        return f"${v:,.0f}" if v > 1000 else f"${v:,.2f}"
    return f"{v:,.0f}" if v > 1000 else f"{v:,.2f}"


def spark(values: list[float], change: float | None, w: int = 96, h: int = 22) -> str:
    """Sparkline: de-emphasis grey line, last point in the direction colour (dataviz stat-tile contract)."""
    if not values or len(values) < 2:
        return ""
    lo, hi = min(values), max(values)
    rng = (hi - lo) or 1
    pts = [(i * (w - 4) / (len(values) - 1) + 2, h - 3 - (v - lo) / rng * (h - 6)) for i, v in enumerate(values)]
    d = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
    col = "var(--good)" if (change or 0) >= 0 else "var(--bad)"
    lx, ly = pts[-1]
    return (f'<svg viewBox="0 0 {w} {h}" preserveAspectRatio="none" aria-hidden="true">'
            f'<polyline points="{d}" fill="none" stroke="var(--spark)" stroke-width="1.5" stroke-linejoin="round" stroke-linecap="round"/>'
            f'<circle cx="{lx:.1f}" cy="{ly:.1f}" r="2.6" fill="{col}"/></svg>')


def gold_svg(series: list, w: int = 520, h: int = 150) -> str:
    """Single-series line: 2px series-1 line, recessive grid, 3 y ticks, hover handled by page JS."""
    s = series[-30:]
    if len(s) < 3:
        return ""
    vals = [v for _, v in s]
    lo, hi = min(vals), max(vals)
    pad = (hi - lo) * 0.12 or 1
    lo, hi = lo - pad, hi + pad
    L, R, T, B = 58, 8, 8, 22
    def X(i): return L + i * (w - L - R) / (len(s) - 1)
    def Y(v): return T + (hi - v) / (hi - lo) * (h - T - B)
    grid = ""
    for k in range(3):
        v = lo + (hi - lo) * (k + 0.5) / 3
        grid += (f'<line x1="{L}" x2="{w - R}" y1="{Y(v):.1f}" y2="{Y(v):.1f}" stroke="var(--rule)" stroke-width="1"/>'
                 f'<text x="{L - 6}" y="{Y(v) + 4:.1f}" text-anchor="end" font-size="10.5" fill="var(--ink-3)">₹{v / 1000:,.1f}k</text>')
    path = " ".join(f"{'M' if i == 0 else 'L'}{X(i):.1f},{Y(v):.1f}" for i, (_, v) in enumerate(s))
    pts = "".join(f'<circle cx="{X(i):.1f}" cy="{Y(v):.1f}" r="0" data-v="{v:.0f}" data-d="{d}"/>' for i, (d, v) in enumerate(s))
    lx, ly = X(len(s) - 1), Y(vals[-1])
    return (f'<svg viewBox="0 0 {w} {h}" width="100%" role="img" aria-label="Gold price, last {len(s)} sessions, '
            f'from ₹{vals[0]:,.0f} to ₹{vals[-1]:,.0f} per 10 g">{grid}'
            f'<line id="gx" x1="0" x2="0" y1="{T}" y2="{h - B}" stroke="var(--ink-3)" stroke-width="1" style="display:none"/>'
            f'<path d="{path}" fill="none" stroke="var(--series-1)" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>'
            f'<circle cx="{lx:.1f}" cy="{ly:.1f}" r="4" fill="var(--series-1)" stroke="var(--surface)" stroke-width="2"/>'
            f'<text x="{lx - 4:.1f}" y="{ly - 9:.1f}" text-anchor="end" font-size="11" font-weight="600" fill="var(--ink)">₹{vals[-1]:,.0f}</text>'
            f'<text x="{L}" y="{h - 6}" font-size="10.5" fill="var(--ink-3)">{s[0][0]}</text>'
            f'<text x="{w - R}" y="{h - 6}" text-anchor="end" font-size="10.5" fill="var(--ink-3)">{s[-1][0]}</text>'
            f'<circle id="gdot" r="4.5" fill="var(--series-1)" stroke="var(--surface)" stroke-width="2" style="display:none"/>'
            f'{pts}</svg>')


def special_block(sp: dict) -> str:
    if not sp or not isinstance(sp, dict):
        return ""
    items = "".join(f"<li>{html.escape(str(b))}</li>" for b in sp.get("bullets", []))
    return f'<div class="card special"><h4>{html.escape(sp.get("title", ""))}</h4><ul class="brief">{items}</ul></div>'


def word_count(e: dict) -> int:
    texts = [s["headline"] + " " + s["blurb"] + " " + s.get("why", "") for s in e["top"]]
    texts += [s["headline"] + (" " + s["blurb"] if i == 0 else "") for v in e["sections"].values() for i, s in enumerate(v)]
    texts += [t["line"] for t in e["trends"]] + [i.get("what", "") for i in e["ideas"]]
    texts += [p["use"] + " " + p.get("tip", "") for p in e["platforms"]]
    texts += [g["desc"] for g in e["pulse"]["github"]] + [r["title"] for r in e["pulse"]["reddit"]]
    texts += [h["title"] for h in e["pulse"]["hn"]] + [e["markets"].get("line") or ""]
    if e.get("special"):
        texts += [str(b) for b in e["special"].get("bullets", [])]
    return len(" ".join(texts).split())


# ---------- front card (Pillow) ----------
FONTS = Path(__file__).resolve().parent.parent / "assets" / "fonts"


def _font(size: int, bold: bool = False, serif: bool = False):
    """Bundled DejaVu fonts first (same look locally and on GitHub's Linux runner; they include ₹ ▲ ▼)."""
    from PIL import ImageFont
    name = "DejaVuSerif-Bold.ttf" if serif else ("DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf")
    for c in [FONTS / name, Path("/usr/share/fonts/truetype/dejavu") / name]:
        try:
            return ImageFont.truetype(str(c), size)
        except OSError:
            continue
    return ImageFont.load_default(size)


def _wrap(draw, text, font, width):
    words, lines, cur = text.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if draw.textlength(t, font=font) <= width:
            cur = t
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def front_card(e: dict, path: Path) -> None:
    from PIL import Image, ImageDraw
    W, H = 1080, 1350
    img = Image.new("RGB", (W, H), "#fbfaf7")
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W, 230], fill="#14213d")
    d.text((W / 2, 92), "Ally Gazette", font=_font(96, True, True), fill="#ffffff", anchor="mm")
    sub = f'{e["date_long"]}  ·  {e["edition"]["name"]}'
    d.text((W / 2, 178), sub, font=_font(34), fill="#c9d3ea", anchor="mm")
    y = 270
    d.text((60, y), "TOP STORIES", font=_font(28, True), fill="#14213d")
    y += 50
    for i, s in enumerate(e["top"][:5], 1):
        d.text((60, y), f"{i}", font=_font(52, True, True), fill="#b8860b")
        lines = _wrap(d, s["headline"], _font(40, True, True), W - 170)[:2]
        for ln in lines:
            d.text((130, y + 4), ln, font=_font(40, True, True), fill="#191919")
            y += 50
        d.text((130, y + 4), f'{s["n_outlets"]} outlets · {", ".join(s["outlets"][:3])}', font=_font(24), fill="#8a8a8a")
        y += 58
    # ticker strip
    tiles = (e["markets"].get("tiles") or [])[:6]
    if tiles:
        y0 = H - 210
        d.line([60, y0, W - 60, y0], fill="#191919", width=3)
        cw = (W - 120) / 3
        for k, t in enumerate(tiles):
            cx, cy = 60 + (k % 3) * cw, y0 + 20 + (k // 3) * 90
            d.text((cx, cy), t["name"], font=_font(24), fill="#555555")
            d.text((cx, cy + 30), fmt_val(t), font=_font(32, True), fill="#191919")
            if t.get("change_pct") is not None:
                up = t["change_pct"] >= 0
                vw = d.textlength(fmt_val(t), font=_font(32, True))
                d.text((cx + vw + 12, cy + 36), f'{"▲" if up else "▼"}{abs(t["change_pct"]):.2f}%', font=_font(24, True),
                       fill="#0a7d28" if up else "#c62828")
    img.save(path, optimize=True)


def icon(path: Path) -> None:
    from PIL import Image, ImageDraw
    img = Image.new("RGB", (512, 512), "#14213d")
    d = ImageDraw.Draw(img)
    d.text((256, 270), "AG", font=_font(250, True, True), fill="#ffffff", anchor="mm")
    d.rectangle([96, 420, 416, 430], fill="#b8860b")
    img.save(path)


# ---------- widget feeds ----------
def widget_feeds(e: dict, url: str) -> tuple[dict, str]:
    tiles = {t["name"]: t for t in e["markets"].get("tiles", [])}
    def tv(name):
        t = tiles.get(name)
        if not t:
            return None
        return {"value": fmt_val(t), "change_pct": None if t.get("change_pct") is None else round(t["change_pct"], 2)}
    j = {
        "title": "Ally Gazette", "date": e["date"], "date_long": e["date_long"], "edition": e["edition"]["name"],
        "url": url or "", "generated": e["generated"],
        "weather": e.get("weather"),
        "headlines": [{"title": s["headline"], "outlets": s["n_outlets"], "link": s["link"]} for s in e["top"]],
        "hyderabad": [s["headline"] for s in e["sections"].get("hyderabad", [])],
        "markets": {k: tv(k) for k in ("Nifty 50", "Sensex", "Gold ₹/10g", "USD/INR", "S&P 500", "Bitcoin") if tv(k)},
    }
    def arrow(m):
        return "" if not m or m["change_pct"] is None else f' {"▲" if m["change_pct"] >= 0 else "▼"}{abs(m["change_pct"]):.2f}%'
    m = j["markets"]
    # Plain text, fixed line order: Rainmeter reads it with a simple line-by-line RegExp.
    lines = [f'ALLY GAZETTE · {e["date_long"]}', e["edition"]["name"]]
    lines += [f'{i}. {h["title"]}' for i, h in enumerate(j["headlines"][:5], 1)]
    while len(lines) < 7:
        lines.append("")
    lines.append(" | ".join(f"{k} {v['value']}{arrow(v)}" for k, v in m.items() if k in ("Nifty 50", "Gold ₹/10g", "USD/INR")))
    w = e.get("weather")
    lines.append(f'{w["city"]} {w["temp"]}°C {w["desc"]}' if w else "")
    lines.append(url or "")
    return j, "\n".join(lines) + "\n"


def archive_page(site: Path) -> str:
    dates = sorted([p.name for p in site.iterdir() if p.is_dir() and re.fullmatch(r"\d{4}-\d{2}-\d{2}", p.name)], reverse=True)
    rows = []
    for dname in dates:
        meta = load_json(site / dname / "meta.json", {}) or {}
        rows.append(f'<li data-q="{html.escape((meta.get("edition", "") + " " + " ".join(meta.get("headlines", []))).lower())}">'
                    f'<a href="{dname}/"><b>{dname}</b></a> · {html.escape(meta.get("edition", ""))}'
                    f'<div style="color:#777;font-size:13px">{html.escape(" · ".join(meta.get("headlines", [])[:3]))}</div></li>')
    return ("<!DOCTYPE html><html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
            "<title>Ally Gazette · Archive</title><style>body{font:15px/1.5 Segoe UI,Arial,sans-serif;max-width:760px;margin:0 auto;padding:20px}"
            "h1{font:700 36px Georgia,serif}li{list-style:none;padding:8px 0;border-bottom:1px solid #eee}a{color:#14213d}"
            "input{width:100%;padding:8px;font-size:15px;border:1px solid #ccc;border-radius:6px}</style></head><body>"
            "<h1>Ally Gazette · Archive</h1><input placeholder='Search past headlines…' oninput=\"for(const li of document.querySelectorAll('li'))"
            "li.style.display=li.dataset.q.includes(this.value.toLowerCase())?'':'none'\"><ul style='padding:0'>"
            + "".join(rows) + "</ul><p><a href='./'>← Today's edition</a></p></body></html>")


def run() -> dict:
    e = load_json(RAW / "edition.json")
    url = site_url()
    SITE.mkdir(parents=True, exist_ok=True)
    env = Environment(loader=FileSystemLoader(TEMPLATES), autoescape=select_autoescape(["html", "j2"]))
    env.globals.update(fmt_val=fmt_val, spark=spark, special_block=special_block)
    words = word_count(e)
    read_min = max(3, round(words / 200))
    gsvg = gold_svg(e["markets"].get("gold_inr_series") or [])

    day_dir = SITE / e["date"]
    day_dir.mkdir(exist_ok=True)
    tpl = env.get_template("gazette.html.j2")
    (SITE / "index.html").write_text(tpl.render(e=e, root="", read_min=read_min, gold_svg=gsvg), encoding="utf-8")
    (day_dir / "index.html").write_text(tpl.render(e=e, root="../", read_min=read_min, gold_svg=gsvg), encoding="utf-8")
    save_json(day_dir / "meta.json", {"edition": e["edition"]["name"], "headlines": [s["headline"] for s in e["top"]]})

    edition_url = f"{url}/{e['date']}/" if url else ""
    email = env.get_template("email.html.j2").render(e=e, url=edition_url or "#")
    (OUT / "email.html").write_text(email, encoding="utf-8")

    j, txt = widget_feeds(e, f"{url}/" if url else "")
    save_json(SITE / "latest.json", j)
    (SITE / "latest.txt").write_text(txt, encoding="utf-8")
    front_card(e, SITE / "front-card.png")
    if not (SITE / "icon.png").exists():
        icon(SITE / "icon.png")
    (SITE / "archive.html").write_text(archive_page(SITE), encoding="utf-8")
    (SITE / ".nojekyll").write_text("", encoding="utf-8")

    log.info("rendered %s: ~%d words (%d min read) -> %s", e["date"], words, read_min, SITE)
    if words > 1100:
        log.warning("edition is %d words, over the ~1,100-word (2-page) budget", words)
    return {"words": words, "site": str(SITE), "edition_url": edition_url}


if __name__ == "__main__":
    run()
