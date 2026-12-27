"""Gemini helper with a hard per-edition call budget (settings.gemini.max_calls).

Call plan per edition:
  1. merge_clusters()  - which candidate stories are the same event
  2. write_edition()   - ONE batched JSON prompt writes every summary/idea/commentary
  3. (retry of 2 if it fails, budget permitting)
If GEMINI_API_KEY is missing or the budget is used up, callers get None and use fallbacks.
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from common import SETTINGS, log  # noqa: E402

_calls = 0


def available() -> bool:
    return bool(os.environ.get("GEMINI_API_KEY"))


_failures = 0  # consecutive failures; each failure moves the next call to the next fallback model


def _models() -> list[str]:
    g = SETTINGS.get("gemini", {})
    return [g.get("model", "gemini-flash-latest")] + list(g.get("fallback_models", ["gemini-flash-lite-latest"]))


def _ask(prompt: str) -> dict | list | None:
    global _calls, _failures
    import time
    g = SETTINGS.get("gemini", {})
    if not available():
        return None
    if _calls >= g.get("max_calls", 3):
        log.warning("gemini call budget (%s) exhausted", g.get("max_calls", 3))
        return None
    models = _models()
    model = models[min(_failures, len(models) - 1)]
    if _failures:
        time.sleep(g.get("retry_wait_s", 15))  # "high demand" 503s are usually brief
    _calls += 1
    try:
        from google import genai
        from google.genai import types
        # v1beta: the API version where the "-latest" model aliases live (v1 returns 404 for them)
        client = genai.Client(api_key=os.environ["GEMINI_API_KEY"],
                              http_options=types.HttpOptions(api_version="v1beta",
                                                             timeout=int(g.get("timeout_s", 180)) * 1000))
        conf = dict(response_mime_type="application/json", temperature=g.get("temperature", 0.4))
        if g.get("thinking") and "-2.5-" not in model:  # 2.5 models use a different thinking setting
            conf["thinking_config"] = types.ThinkingConfig(thinking_level=g["thinking"])
        t0 = time.time()
        resp = client.models.generate_content(model=model, contents=prompt,
                                              config=types.GenerateContentConfig(**conf))
        log.info("gemini call %d (%s) took %.0fs", _calls, model, time.time() - t0)
        text = resp.text or ""
        text = re.sub(r"^```(?:json)?|```$", "", text.strip())
        result = json.loads(text)
        _failures = 0
        return result
    except Exception as e:  # noqa: BLE001
        _failures += 1
        log.warning("gemini call %d (%s) failed: %s", _calls, model, str(e)[:200])
        return None


def calls_used() -> int:
    return _calls


def merge_clusters(candidates: list[dict]) -> list[list[str]] | None:
    """candidates: [{id, title}] -> groups of ids describing the SAME news event."""
    lines = "\n".join(f'{c["id"]}: {c["title"]}' for c in candidates)
    prompt = (
        "These are news headlines from different outlets. Group the IDs that report the SAME specific "
        "event (not merely the same topic). Return JSON: {\"groups\": [[id, id, ...], ...]} including only "
        "groups with 2+ ids.\n\n" + lines)
    res = _ask(prompt)
    return res.get("groups") if isinstance(res, dict) else None


WRITE_INSTRUCTIONS = """You are the editor of "Ally Gazette", a crisp daily briefing for a reader in Hyderabad, India
who follows AI, tech, markets, gold, geopolitics/war, space and culture. Write in plain, neutral, factual
English. Never invent facts beyond the given headlines/snippets; if unsure, stay general. No clickbait.

"items" must contain one entry for EVERY id in top_stories and in every section, each with a headline and a summary.
"trends" must contain one entry for EVERY label in input.trends, with the label copied exactly.
Fix obvious typos from the snippets in your own text.

Return ONLY JSON with this shape:
{
 "items": {"<id>": {"headline": "<= 12 words, rewritten clearly", "summary": "<= 25 words", "why": "<= 14 words: why it matters (only for top stories, else empty)"}},
 "market_line": "<= 30 words describing today's market + gold move using the numbers given",
 "ideas": [{"title": "...", "what": "<= 25 words", "tools": "comma list of real tools", "difficulty": "Easy|Medium|Hard", "first_step": "<= 15 words"}],
 "platforms": [{"name": "...", "tip": "<= 20 words: one concrete way to use it today"}],
 "trends": [{"label": "...", "line": "<= 18 words summarising what is trending and why"}],
 "special": <object described in SPECIAL below or null>
}
"""


def write_edition(payload: dict, special_instructions: str) -> dict | None:
    prompt = (WRITE_INSTRUCTIONS + "\nSPECIAL: " + special_instructions +
              "\n\nINPUT JSON:\n" + json.dumps(payload, ensure_ascii=False))
    for _ in range(2):
        res = _ask(prompt)
        if isinstance(res, dict) and "items" in res:
            return res
    return None
