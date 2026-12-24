"""Optional weekly summary from a local Ollama model. Talks only to localhost."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from urllib.parse import urlparse

from .. import config as cfgmod
from .metrics import fmt_dur

PROMPT = """You are a blunt but kind productivity coach. Below are one person's computer
and phone usage statistics for {first} to {last}, already analysed. Write a short
weekly review in plain English (max 180 words): 1) what went well, 2) the single
biggest leak of time and when it happens, 3) exactly three specific, doable actions
for next week. Use the numbers. No preamble, no markdown headings.

TOTALS (per day): {totals}
TOP APPS/SITES: {top}
INSIGHTS:
{cards}
"""


def build_prompt(a) -> str:
    c = a.compare
    totals = ", ".join(f"{k} {fmt_dur(v['cur'])}" for k, v in c.items() if k != "score")
    totals += f", productivity score {c['score']['cur']:.0f}/100 (prev {c['score']['prev']:.0f})"
    top = "; ".join(f"{r.label} {fmt_dur(r.dur)} ({r.category})" for r in a.top.head(8).itertuples())
    cards = "\n".join(f"- [{c.kind}] {c.title}: {c.text}" for c in a.cards)
    return PROMPT.format(first=a.first, last=a.last, totals=totals, top=top, cards=cards)


def summarize(a, cfg: dict | None = None, timeout: float = 180) -> str:
    cfg = (cfg or cfgmod.config()).get("ollama", {})
    url = cfg.get("url", "http://127.0.0.1:11434")
    host = urlparse(url).hostname
    if host not in ("127.0.0.1", "localhost", "::1"):
        return f"(refusing to send data to non-local Ollama host {host!r}; timetrack is local-only)"
    body = json.dumps({"model": cfg.get("model", "qwen3:4b-instruct-2507-q4_K_M"),
                       "prompt": build_prompt(a), "stream": False,
                       "options": {"temperature": 0.4}}).encode()
    req = urllib.request.Request(url.rstrip("/") + "/api/generate", data=body,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            text = json.loads(r.read())["response"]
    except (urllib.error.URLError, TimeoutError, KeyError, json.JSONDecodeError) as e:
        return f"(Ollama unavailable: {e}. Start it with `ollama serve`.)"
    # qwen3 "thinking" models may wrap reasoning in <think> tags
    if "</think>" in text:
        text = text.split("</think>", 1)[1]
    return text.strip()
