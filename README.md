# Ally Gazette

A daily news brief for Hyderabad, built and published automatically every day.

Live edition: https://aleenaameen.github.io/ally-gazette

## Why it exists

I built this in one night to get hands-on experience with AI coding tools. Most of the code was written by Claude Code while I directed it. I'm keeping it as a record of where I started.

## What it does

- Runs on GitHub Actions every day (scheduled for 06:13 IST, but GitHub usually starts it several hours late)
- Pulls headlines, markets, weather, space launches and trending topics from free sources (RSS feeds, Yahoo Finance, Open-Meteo, Launch Library 2, NASA APOD, Hacker News, Reddit and others)
- Groups the same story across outlets and ranks stories by how many outlets cover them and how recent they are
- Uses Gemini, at most 3 API calls a day, to write short summaries
- Publishes a web page to GitHub Pages and sends the edition to Telegram and email; iPhone (Scriptable) and Windows (Rainmeter) widgets read the latest edition

## How it's organised

| Folder | Holds |
| --- | --- |
| `tools/` | Python scripts, one per step: fetch, rank, compose, render, deliver |
| `workflows/` | Plain-language run book for the daily edition |
| `config/` | Sources, section limits and settings (no personal data) |
| `templates/` | HTML templates for the page and the email |
| `widgets/` | iPhone and Windows widgets |
| `.github/workflows/` | The daily schedule and a manual source health check |

## Run it locally

```bash
pip install -r requirements.txt
python tools/run_edition.py --dry-run
```

Setup steps and the secrets it needs are in [`workflows/ally_gazette_daily.md`](workflows/ally_gazette_daily.md).
