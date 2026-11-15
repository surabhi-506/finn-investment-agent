"""End-of-day alert engine. The investor decides what 'unusual' means; this evaluates it.

Definitions (also shown in the app):
  price move   = close / previous close - 1
  volume ratio = day's volume / mean volume of the previous `lookback` sessions (day excluded)
"""
from __future__ import annotations
from datetime import date, timedelta


def day_stats(rows: list[dict], lookback: int) -> list[dict]:
    out = []
    for i in range(1, len(rows)):
        prev, cur = rows[i - 1], rows[i]
        pct = (cur["close"] / prev["close"] - 1) * 100 if prev["close"] else None
        ratio = avg = None
        if i >= lookback:
            window = [r["volume"] for r in rows[i - lookback:i]]
            avg = sum(window) / lookback
            ratio = cur["volume"] / avg if avg > 0 else None
        out.append({"date": cur["date"], "close": cur["close"], "volume": cur["volume"],
                    "pct": None if pct is None else round(pct, 2),
                    "vol_ratio": None if ratio is None else round(ratio, 2),
                    "avg_volume": None if avg is None else round(avg)})
    return out


def evaluate(prices: dict[str, list[dict]], settings: dict, start: str, end: str) -> list[dict]:
    """Events between start and end (inclusive ISO dates), newest first."""
    p_thr = float(settings.get("price_pct", 3))
    v_thr = float(settings.get("volume_multiple", 2))
    lookback = int(settings.get("lookback", 20))
    events = []
    for sym, rows in prices.items():
        for s in day_stats(rows, lookback):
            if not (start <= s["date"] <= end):
                continue
            price_hit = s["pct"] is not None and abs(s["pct"]) >= p_thr
            vol_hit = s["vol_ratio"] is not None and s["vol_ratio"] >= v_thr
            if price_hit or vol_hit:
                events.append({"symbol": sym, **s,
                               "kind": "both" if price_hit and vol_hit else "price" if price_hit else "volume"})
    events.sort(key=lambda e: (e["date"], abs(e["pct"] or 0)), reverse=True)
    return events


EXPLAINS = {"results", "mna", "management", "orders", "capital", "capex", "regulatory", "rating",
            "payout", "update"}
MARKET_CLOSE = "15:30"


def explain(events: list[dict], filings: list[dict]) -> list[dict]:
    """Attach the filing that plausibly explains each move: a substantive filing by the same
    company made between the previous day and that day's market close. A filing published
    after the close cannot have moved that day's price. No such filing -> unexplained."""
    by_sym: dict[str, list[dict]] = {}
    for f in filings:
        if f.get("tier") == "high" or f.get("category") in EXPLAINS:
            by_sym.setdefault(f["symbol"], []).append(f)
    for e in events:
        d = date.fromisoformat(e["date"])
        lo = (d - timedelta(days=1)).isoformat() + "T00:00"
        hi = d.isoformat() + "T" + MARKET_CLOSE
        cands = [f for f in by_sym.get(e["symbol"], []) if lo <= f["dt"] <= hi]
        cands.sort(key=lambda f: (f["tier"] != "high", f["dt"]))
        e["explained_by"] = ({"id": cands[0]["id"], "label": cands[0]["label"],
                              "title": cands[0]["title"]} if cands else None)
    return events
