"""End-of-day price and volume. Yahoo chart endpoint first, yfinance second, .BO as last resort."""
from __future__ import annotations
from datetime import datetime, timezone, timedelta
from .. import util

IST = timezone(timedelta(hours=5, minutes=30))
CHART = "https://query1.finance.yahoo.com/v8/finance/chart/{sym}"


def parse_chart(payload: dict) -> list[dict]:
    """Yahoo chart JSON -> [{date, close, volume}] oldest first. Rows with gaps are dropped."""
    res = (payload.get("chart", {}).get("result") or [None])[0]
    if not res:
        return []
    ts = res.get("timestamp") or []
    q = (res.get("indicators", {}).get("quote") or [{}])[0]
    closes, vols = q.get("close") or [], q.get("volume") or []
    out = []
    for i, t in enumerate(ts):
        c = closes[i] if i < len(closes) else None
        v = vols[i] if i < len(vols) else None
        if c is None or v is None:
            continue
        d = datetime.fromtimestamp(t, IST).strftime("%Y-%m-%d")
        out.append({"date": d, "close": round(float(c), 2), "volume": int(v)})
    return out


def _via_chart(sym: str) -> list[dict]:
    r = util.http_get(CHART.format(sym=sym), params={"range": "6mo", "interval": "1d"})
    return parse_chart(r.json())


def _via_yfinance(sym: str) -> list[dict]:
    import yfinance as yf  # optional dependency, imported lazily
    df = yf.Ticker(sym).history(period="6mo", interval="1d", auto_adjust=False)
    out = []
    for idx, row in df.iterrows():
        if row["Close"] != row["Close"]:  # NaN
            continue
        out.append({"date": idx.strftime("%Y-%m-%d"), "close": round(float(row["Close"]), 2),
                    "volume": int(row["Volume"])})
    return out


def history(symbol: str, ttl: float = 6 * 3600) -> dict:
    """Returns {symbol, yahoo, rows, source}. Raises RuntimeError if every route fails."""
    k = util.key("px", symbol)
    hit = util.cache_get("prices", k, ttl)
    if hit:
        return hit
    errors = []
    for sym in (f"{symbol}.NS", f"{symbol}.BO"):
        for name, fn in (("yahoo-chart", _via_chart), ("yfinance", _via_yfinance)):
            try:
                rows = fn(sym)
                if len(rows) >= 5:
                    out = {"symbol": symbol, "yahoo": sym, "rows": rows, "source": name}
                    util.cache_put("prices", k, out)
                    return out
                errors.append(f"{name}:{sym}: only {len(rows)} rows")
            except Exception as e:  # noqa: BLE001 - try the next route
                errors.append(f"{name}:{sym}: {e}")
    raise RuntimeError("; ".join(errors)[:600])
