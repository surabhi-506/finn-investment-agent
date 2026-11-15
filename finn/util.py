"""Small shared helpers: disk cache, HTTP session, number parsing."""
from __future__ import annotations
import hashlib
import json
import re
import time
from pathlib import Path
import requests
from . import config

_session: requests.Session | None = None


def session() -> requests.Session:
    global _session
    if _session is None:
        _session = requests.Session()
        _session.headers.update({"User-Agent": config.USER_AGENT, "Accept-Language": "en-US,en;q=0.9"})
    return _session


def http_get(url: str, *, headers: dict | None = None, params: dict | None = None,
             timeout: int = 25, tries: int = 3) -> requests.Response:
    last: Exception | None = None
    for i in range(tries):
        try:
            r = session().get(url, headers=headers, params=params, timeout=timeout)
            if r.status_code in (429, 500, 502, 503, 504):
                raise requests.ConnectionError(f"{r.status_code} from {url}")
            if r.status_code >= 400:  # a definite answer (not found, forbidden): retrying will not help
                raise RuntimeError(f"{r.status_code} from {url}")
            return r
        except (requests.ConnectionError, requests.Timeout) as e:  # transient: retry, then surface
            last = e
            if i < tries - 1:
                time.sleep(1.5 * (i + 1))
    raise RuntimeError(f"GET failed: {url}: {last}")


def key(*parts: str) -> str:
    return hashlib.sha1("|".join(parts).encode()).hexdigest()[:20]


def cache_path(ns: str, k: str, ext: str = "json") -> Path:
    p = config.CACHE / ns
    p.mkdir(parents=True, exist_ok=True)
    return p / f"{k}.{ext}"


def cache_get(ns: str, k: str, ttl: float | None = None):
    p = cache_path(ns, k)
    if not p.exists():
        return None
    if ttl is not None and time.time() - p.stat().st_mtime > ttl:
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001 - a corrupt cache entry is just a miss
        return None


def cache_put(ns: str, k: str, value) -> None:
    cache_path(ns, k).write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


def to_num(s) -> float | None:
    """'1,23,456.7' -> 123456.7 ; '12%' -> 12.0 ; '' -> None ; '(45)' -> -45."""
    if s is None:
        return None
    if isinstance(s, (int, float)):
        return float(s)
    t = str(s).replace(",", "").replace("%", "").replace("₹", "").strip()
    neg = t.startswith("(") and t.endswith(")")
    t = t.strip("()")
    if not re.fullmatch(r"-?\d+(\.\d+)?", t):
        return None
    v = float(t)
    return -v if neg else v


def pct_change(cur: float | None, base: float | None) -> float | None:
    """Percent change vs base. None when either side is missing or base is not positive
    (a change off a zero or negative base is not a meaningful percentage)."""
    if cur is None or base is None or base <= 0:
        return None
    return round((cur - base) / base * 100, 1)
