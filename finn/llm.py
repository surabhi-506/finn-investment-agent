"""Gemini client with two tiers, a disk cache and a usage ledger.

Routing rule used across FINN:
  bulk   -> extraction and one-line summaries (many calls, long inputs, little reasoning)
  reason -> judging promises against outcomes, bull/bear, answering questions
Every response is cached by (tier, prompt, attachment), so a document is only ever paid for once.
"""
from __future__ import annotations
import base64
import json
import re
import sys
import time
from datetime import datetime
import requests
from . import config, util

API = "https://generativelanguage.googleapis.com/v1beta"
_resolved: dict[str, str] = {}
TIMEOUT = 120


def _note(msg: str) -> None:
    print(f"  [model] {msg}", file=sys.stderr, flush=True)


class LLMUnavailable(RuntimeError):
    pass


def available() -> bool:
    return bool(config.GEMINI_KEY)


def _headers() -> dict:
    return {"x-goog-api-key": config.GEMINI_KEY, "Content-Type": "application/json"}


def _discover(tier: str, exclude: str = "") -> str | None:
    """If the configured model name is gone, pick the newest flash-lite (bulk) or flash (reason)."""
    try:
        r = requests.get(f"{API}/models", headers=_headers(), params={"pageSize": 200}, timeout=20)
        names = [m["name"].split("/")[-1] for m in r.json().get("models", [])
                 if "generateContent" in m.get("supportedGenerationMethods", [])]
    except Exception:  # noqa: BLE001
        return None
    def ok(n: str) -> bool:
        if not re.match(r"gemini-[\d.]+-flash", n) or re.search(r"tts|image|live|audio|exp", n):
            return False
        return n != exclude and ("lite" in n) == (tier == "bulk")
    picks = sorted((n for n in names if ok(n)),
                   key=lambda n: (float(re.search(r"gemini-([\d.]+)", n).group(1)), "preview" not in n))
    return picks[-1] if picks else None


def _model(tier: str) -> str:
    return _resolved.get(tier) or (config.MODEL_BULK if tier == "bulk" else config.MODEL_REASON)


def _log(tier: str, model: str, purpose: str, usage: dict, cached: bool) -> None:
    rec = {"ts": datetime.now().isoformat(timespec="seconds"), "tier": tier, "model": model,
           "purpose": purpose, "cached": cached,
           "in": usage.get("promptTokenCount", 0), "out": usage.get("candidatesTokenCount", 0)}
    config.LEDGER.parent.mkdir(parents=True, exist_ok=True)
    with config.LEDGER.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec) + "\n")


def parse_json(text: str):
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        m = re.search(r"[\[{].*[\]}]", t, re.S)
        if m:
            return json.loads(m.group(0))
        raise


def ask_json(prompt: str, *, tier: str = "bulk", purpose: str = "", system: str = "",
             pdf: bytes | None = None, max_out: int = 8192):
    """Send one prompt, get parsed JSON back. Raises LLMUnavailable if there is no key or the
    call fails after retries; callers degrade to their no-LLM path."""
    ck = util.key("llm", tier, system, prompt, util.key(pdf.hex()[:4000]) if pdf else "")
    hit = util.cache_get("llm", ck)
    if hit is not None:
        _log(tier, hit.get("model", "?"), purpose, hit.get("usage", {}), cached=True)
        return hit["data"]
    if not available():
        raise LLMUnavailable("GEMINI_API_KEY is not set")
    parts: list[dict] = [{"text": prompt}]
    if pdf:
        parts.append({"inline_data": {"mime_type": "application/pdf",
                                      "data": base64.b64encode(pdf).decode()}})
    body = {"contents": [{"role": "user", "parts": parts}],
            "generationConfig": {"temperature": 0, "responseMimeType": "application/json",
                                 "maxOutputTokens": max_out}}
    if system:
        body["systemInstruction"] = {"parts": [{"text": system}]}
    last = ""
    for attempt in range(4):
        model = _model(tier)
        try:
            r = requests.post(f"{API}/models/{model}:generateContent", headers=_headers(),
                              json=body, timeout=TIMEOUT)
        except requests.Timeout:
            last = f"{model} did not answer within {TIMEOUT}s"
            _note(f"{last}, retrying")
            continue
        except requests.RequestException as e:
            last = str(e)
            time.sleep(3)
            continue
        # Model retired, or not on this key's free tier: switch to one that is, once per tier.
        no_quota = r.status_code == 429 and re.search(r"limit:\s*0\b|free_tier", r.text)
        if (r.status_code == 404 or no_quota) and tier not in _resolved:
            found = _discover(tier, exclude=model)
            if found:
                _note(f"{model} is not available to this key ({r.status_code}); switching to {found}")
                _resolved[tier] = found
                continue
        if no_quota:
            raise LLMUnavailable(f"{model} has no free-tier quota for this key. Set FINN_MODEL_{tier.upper()} in .env")
        if r.status_code in (429, 500, 503):
            last = f"{r.status_code} from {model}"
            wait = 6 * (attempt + 1)
            _note(f"{last}, waiting {wait}s")
            time.sleep(wait)
            continue
        if r.status_code != 200:
            raise LLMUnavailable(f"Gemini {r.status_code} from {model}: {r.text[:200]}")
        j = r.json()
        try:
            text = "".join(p.get("text", "") for p in j["candidates"][0]["content"]["parts"])
            data = parse_json(text)
        except Exception as e:  # noqa: BLE001
            last = f"unparseable response from {model}: {e}"
            continue
        usage = j.get("usageMetadata", {})
        util.cache_put("llm", ck, {"model": model, "usage": usage, "data": data})
        _log(tier, model, purpose, usage, cached=False)
        return data
    raise LLMUnavailable(f"Gemini call failed: {last}")


def usage_summary() -> dict:
    """Totals for the usage panel: paid calls, tokens, and calls served from cache."""
    out = {"calls": 0, "cached": 0, "bulk": {"calls": 0, "in": 0, "out": 0},
           "reason": {"calls": 0, "in": 0, "out": 0}, "cost_usd": None}
    if not config.LEDGER.exists():
        return out
    for line in config.LEDGER.read_text(encoding="utf-8").splitlines():
        try:
            r = json.loads(line)
        except json.JSONDecodeError:
            continue
        if r.get("cached"):
            out["cached"] += 1
            continue
        out["calls"] += 1
        t = out.get(r.get("tier", "bulk"), out["bulk"])
        t["calls"] += 1
        t["in"] += r.get("in", 0)
        t["out"] += r.get("out", 0)
    cost, priced = 0.0, False
    for tier, price in (("bulk", config.PRICE_BULK), ("reason", config.PRICE_REASON)):
        if price:
            pin, pout = (float(x) for x in price.split(","))
            cost += out[tier]["in"] / 1e6 * pin + out[tier]["out"] / 1e6 * pout
            priced = True
    out["cost_usd"] = round(cost, 4) if priced else None
    return out