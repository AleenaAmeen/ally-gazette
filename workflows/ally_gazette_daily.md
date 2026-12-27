# Workflow: Ally Gazette daily edition

## Objective
Build a 1–2 page daily news brief ("Ally Gazette") from free, reputable sources and deliver it to: iPhone widget, Windows desktop widget, Telegram, Gmail and a web page on GitHub Pages. It runs automatically on GitHub Actions at about 06:13 IST every day.

## Pipeline (tools/)
| Step | Tool | Output |
|---|---|---|
| Fetch news feeds | `fetch_rss.py` (sections from `config/sources.yaml`) | `.tmp/raw/rss.json` |
| Fetch markets | `fetch_markets.py` (yfinance → Yahoo chart API → gold-api / er-api / CoinGecko) | `.tmp/raw/markets.json` |
| Fetch social | `fetch_social.py` (Reddit RSS, trends24 X trends, GitHub Search, HN Algolia) | `.tmp/raw/social.json` |
| Fetch space | `fetch_space.py` (Launch Library 2, NASA APOD) | `.tmp/raw/space.json` |
| Fetch misc | `fetch_misc.py` (Open-Meteo, Google News watchlist, Wikipedia top, TheMealDB) | `.tmp/raw/misc.json` |
| Rank | `cluster_rank.py`: cluster headlines, score = distinct outlets × recency, "Developing" if seen in the last 4 days | `.tmp/raw/ranked.json` |
| Compose | `compose_edition.py` + `summarize_gemini.py`: pick items within budget, ≤3 Gemini calls, fallbacks | `.tmp/raw/edition.json` |
| Render | `render_report.py`: HTML, email HTML, `latest.json`, `latest.txt`, `front-card.png`, archive | `.tmp/out/site/` |
| Deliver | `deliver_telegram.py`, `deliver_email.py` | — |
| Orchestrate | `run_edition.py` (also updates `state/history.json`) | — |
| Source health | `probe_sources.py` | `.tmp/probe.md` |

## Running it
```
python tools/run_edition.py --dry-run          # build locally, don't send, don't touch state
python tools/run_edition.py --no-deliver       # build + update state, don't send
python tools/run_edition.py --day fri          # force a weekday edition
python tools/run_edition.py --skip-fetch       # re-render from cached .tmp/raw (fast)
python tools/probe_sources.py                  # check every source
```
Open `.tmp/out/site/index.html` to view it. On GitHub: Actions → "Ally Gazette daily edition" → Run workflow. You can choose the day and turn delivery off.

## Inputs (secrets: in .env locally, GitHub → Settings → Secrets and variables → Actions)
| Name | Kind | Needed? |
|---|---|---|
| `GEMINI_API_KEY` | secret | Recommended. Without it, the edition shows the original headlines and skips ideas, tips and specials |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` | secret | For Telegram delivery and failure alerts |
| `GMAIL_ADDRESS`, `GMAIL_APP_PASSWORD` | secret | For email (app password needs 2-step verification) |
| `EMAIL_TO` | secret | Optional comma list. Defaults to `GMAIL_ADDRESS` |
| `NASA_API_KEY` | secret | Optional. `DEMO_KEY` is used otherwise, and it often returns 503 |
| `SITE_URL` | **variable** (not secret) | e.g. `https://<user>.github.io/<repo>`. Used for links and widgets |

**Privacy rule:** the repo is public (free GitHub Pages). Never put email addresses, chat IDs or keys in `config/*.yaml` or any committed file.

## One-time setup
1. **GitHub:** create a *public* repo (e.g. `ally-gazette`) and push this folder. Settings → Pages → Source: "Deploy from a branch" → `gh-pages` / root. This only works after the first run has created the branch.
2. **Gemini:** at https://aistudio.google.com/apikey, create a key and add it as the `GEMINI_API_KEY` secret. Check which model is on the free tier and set `gemini.model` in `config/settings.yaml`.
3. **Telegram:** message @BotFather → `/newbot` → copy the token. Send your bot any message, then open `https://api.telegram.org/bot<TOKEN>/getUpdates` and copy `chat.id`. Add both as secrets.
4. **Gmail:** Google Account → Security → 2-Step Verification on → App passwords → create "Ally Gazette". Add `GMAIL_ADDRESS` and `GMAIL_APP_PASSWORD` as secrets.
5. **Repo variable:** `SITE_URL` = your Pages URL.
6. **Probe:** Actions → "Probe sources" → Run. Read the job summary table and swap out any feed that fails from GitHub's servers (see "Known source behaviour").
7. **iPhone widget:** install *Scriptable*, paste `widgets/iphone_scriptable.js`, set `SITE`, then add a Medium or Large Scriptable widget. Optional: open the edition in Safari → Share → *Add to Home Screen* for an app icon.
8. **Desktop widget:** install Rainmeter and copy `widgets/rainmeter/AllyGazette` to `Documents\Rainmeter\Skins\`. Set `SiteURL` in the .ini, then load the skin.
9. **Optional pop-up:** register `widgets/windows_toast.ps1` with Task Scheduler (commands are in the file header).

## Budgets and limits
- **Length:** about 900–1,100 words (2 printed A4 pages). `render_report.py` warns above 1,100. Item counts are in `config/settings.yaml → limits`. The day special *replaces* a regular slot.
- **Gemini:** hard limit `gemini.max_calls` (default 3): 1 cluster-merge call, 1 batched write and 1 retry.
- **Schedule:** cron `43 0 * * *` (06:13 IST). GitHub starts it late: 18–27 Dec 2026 editions all finished between 11:10 and 12:32 IST. Avoid scheduling on the hour.
- **GitHub disables crons** after 60 days of repo inactivity. The daily `state/history.json` commit keeps it active.

## Known source behaviour (update as you learn)
- **2026-12-09 (local probe):** 36/51 OK at first; after fixes, all news feeds are OK.
  - Siasat feeds live at `/news/<section>/feed/`. `/hyderabad/feed/` returns HTML.
  - ESA's working feed is `https://www.esa.int/rssfeed/TopNews`.
  - **Stooq CSV now requires JavaScript, so it's unusable.** The markets fallback is the Yahoo v8 chart API plus gold-api.com, open.er-api.com and CoinGecko.
  - **Reddit `.rss` returns 429 and then 404 for unauthenticated requests, even from home.** The social pulse automatically uses Hacker News instead. Fix this only with an approved Reddit API app.
  - TheMealDB `filter.php?a=Indian` returns null. Search by dish name instead (done in `fetch_misc.recipes`).
  - The NASA APOD `DEMO_KEY` often returns 503. Get a free key at api.nasa.gov.
  - `TATAMOTORS.NS` was delisted after the demerger and replaced with `TATASTEEL.NS`.
- **2026-12-09 (GitHub Actions probe):** 49/58 OK.
  - yfinance, the Yahoo v8 chart API and trends24 all **work** from GitHub's servers.
  - **Indian Express returns 403 to GitHub's servers** (it works from home). It was replaced by Hindustan Times, India Today and The Print, all OK from GitHub.
  - Reddit (429/404) and NASA `DEMO_KEY` (503) fail there too, as they do from home. The fallbacks cover them.
  - Actions bumped to `checkout@v5` and `setup-python@v6`, because Node 20 is deprecated on runners.

- **2026-12-27 (fixes after reading the live page):**
  - trends24 sends no charset, so `requests` guessed Latin-1 and garbled Hindi tags. `x_trends` now decodes UTF-8 itself.
  - Launch Library's "upcoming" list still includes launches that already happened. `compose_edition.upcoming()` drops them.
  - Wikipedia's most-read list can include adult pages. Trend lists now skip `blocked_terms` in `config/settings.yaml`.
  - Google News can return social captions full of hashtags as headlines. `is_promo()` skips them when there is another item.
  - "vEen before" was TechCrunch's own typo in its feed summary, shown because Gemini had skipped that item. The prompt now asks for every item.

## Gemini notes (2026-12-09)
- **Key format:** new AI Studio keys don't start with `AIza` and are about 53 characters. That's fine.
- **Model aliases:** `gemini-flash-latest` (primary) and `gemini-flash-lite-latest` (fallback) only exist on the **v1beta** API. The client pins `api_version="v1beta"`, because v1 returns 404 for them.
- **`gemini-2.5-flash` is closed to new users** (404 "no longer available to new users"). Use the aliases.
- **The newest Flash can return 503 "high demand".** After any failure, the next call waits `retry_wait_s` and moves to the fallback model, still within `max_calls: 3`.
- **Speed:** `thinking: "low"` brings the batched write to about 30s, but calls can still take 1–2 minutes when the service is busy. `timeout_s: 180` caps each call.
- **Setting the secret without printing it:** pipe the value from `.env` into `gh secret set GEMINI_API_KEY --repo AleenaAmeen/ally-gazette`.

## Checking the 2-page limit
`msedge --headless=new --no-pdf-header-footer --print-to-pdf=ed.pdf file:///.../.tmp/out/site/index.html`, then count the pages.
- 2026-12-09: the mobile CSS must be `@media screen and (...)`; otherwise it applies in print (A4 ≈ 718px) and the edition comes out as 4 pages.
- A forced page break before page 2 left page 1 a third empty, so it was removed and the content now flows.
- With every item at full AI length (worst case: 3 ideas plus a 10-item special), it's about 1,020 words and 2 pages. Column lists show a summary for the first item only.

## Edge cases
- One fetcher crashing → its section is hidden. The RSS fetcher crashing or 0 top stories → the run fails and sends a Telegram alert.
- No Gemini key, or the limit is used up → the original headlines plus the first sentence of each feed summary. The footer notes "AI summaries unavailable". If a key IS set but nothing was written, a Telegram alert is sent.
- A story covered on an earlier day is **skipped**, unless an outlet published on it after the last edition (`last_run` in history). Then it gets a "Developing" badge.
- Platform spotlight rotates through `config/ai_platforms.yaml` without repeats until the list is exhausted.
