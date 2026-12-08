// Ally Gazette – iPhone home-screen widget (Scriptable app, free on the App Store)
// Setup: Scriptable → + → paste this → rename "Ally Gazette" → run once.
// Home screen → long-press → + → Scriptable → Medium or Large → Edit widget → Script: Ally Gazette.
// Tapping the widget opens today's full edition.

const SITE = "https://YOUR-GITHUB-USERNAME.github.io/ally-gazette"; // ← set this to your Pages URL

const NAVY = new Color("#14213d"), GOLD = new Color("#e0b84a");
const UP = new Color("#3fbf5f"), DOWN = new Color("#f06262"), MUTED = new Color("#c9d3ea");

async function load() {
  const fm = FileManager.local();
  const cache = fm.joinPath(fm.cacheDirectory(), "ally-gazette.json");
  try {
    const req = new Request(`${SITE}/latest.json?t=${Date.now()}`);
    req.timeoutInterval = 15;
    const j = await req.loadJSON();
    fm.writeString(cache, JSON.stringify(j));
    return j;
  } catch (e) {
    return fm.fileExists(cache) ? JSON.parse(fm.readString(cache)) : null;
  }
}

function arrow(m) {
  if (!m || m.change_pct === null || m.change_pct === undefined) return ["", MUTED];
  return [`${m.change_pct >= 0 ? "▲" : "▼"}${Math.abs(m.change_pct).toFixed(2)}%`, m.change_pct >= 0 ? UP : DOWN];
}

async function build() {
  const j = await load();
  const w = new ListWidget();
  w.backgroundColor = NAVY;
  w.setPadding(12, 14, 12, 14);
  w.refreshAfterDate = new Date(Date.now() + 60 * 60 * 1000);
  if (!j) { w.addText("Ally Gazette: no edition yet").textColor = Color.white(); return w; }
  w.url = j.url || SITE;

  const head = w.addStack(); head.centerAlignContent();
  const t = head.addText("Ally Gazette"); t.font = new Font("Georgia-Bold", 16); t.textColor = Color.white();
  head.addSpacer();
  const ed = head.addText(j.edition); ed.font = Font.mediumSystemFont(10); ed.textColor = GOLD;
  const sub = w.addText(j.date_long + (j.weather ? `  ·  ${j.weather.temp}°C ${j.weather.desc}` : ""));
  sub.font = Font.systemFont(9); sub.textColor = MUTED;
  w.addSpacer(6);

  const n = config.widgetFamily === "large" ? 5 : 3;
  for (const [i, h] of j.headlines.slice(0, n).entries()) {
    const row = w.addStack(); row.spacing = 5;
    const num = row.addText(`${i + 1}`); num.font = new Font("Georgia-Bold", 12); num.textColor = GOLD;
    const tx = row.addText(h.title); tx.font = Font.semiboldSystemFont(12); tx.textColor = Color.white(); tx.lineLimit = 2;
    w.addSpacer(3);
  }
  if (config.widgetFamily === "large" && j.hyderabad && j.hyderabad.length) {
    w.addSpacer(3);
    const hy = w.addText("🏙️ " + j.hyderabad[0]); hy.font = Font.systemFont(11); hy.textColor = MUTED; hy.lineLimit = 2;
  }
  w.addSpacer();
  const m = w.addStack(); m.spacing = 10;
  for (const k of ["Nifty 50", "Gold ₹/10g", "USD/INR"]) {
    const v = j.markets[k]; if (!v) continue;
    const s = m.addStack(); s.layoutVertically();
    const l = s.addText(k); l.font = Font.systemFont(8); l.textColor = MUTED;
    const val = s.addText(v.value); val.font = Font.boldSystemFont(11); val.textColor = Color.white();
    const [a, c] = arrow(v); const at = s.addText(a); at.font = Font.mediumSystemFont(9); at.textColor = c;
  }
  return w;
}

const widget = await build();
if (config.runsInWidget) Script.setWidget(widget);
else if (config.runsInApp) { const j = await load(); if (j && j.url) Safari.open(j.url); else widget.presentLarge(); }
Script.complete();
