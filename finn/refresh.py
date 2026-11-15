"""Build data/snapshot.json for the Push side.

    python -m finn.refresh            # last 30 days, with model enrichment if GEMINI_API_KEY is set
    python -m finn.refresh --days 10 --no-llm

Each source is fetched independently and its outcome recorded in the snapshot, so the app can
say exactly what it has and what it could not get. Nothing is ever filled in when a source fails.
"""
from __future__ import annotations
import argparse
import json
import sys
from datetime import date, datetime, timedelta, timezone
from . import classify, config, enrich, llm, results
from .sources import bse, prices, screener

IST = timezone(timedelta(hours=5, minutes=30))
ENRICH_DAYS = 10


def ttm_revenue(company: dict | None) -> float | None:
    q = ((company or {}).get("tables") or {}).get("quarters")
    row = q and (q["rows"].get("Sales") or q["rows"].get("Revenue"))
    if not row or len(row) < 4 or any(v is None for v in row[-4:]):
        return None
    return sum(row[-4:])


def run(days: int = 30, use_llm: bool = True, log=print) -> dict:
    now = datetime.now(IST).replace(tzinfo=None)
    start, end = date.today() - timedelta(days=days), date.today()
    status = {"prices": {"ok": [], "failed": {}}, "filings": {"ok": [], "failed": {}},
              "fundamentals": {"ok": [], "failed": {}}}
    px, filings, scr = {}, [], {}
    for c in config.PORTFOLIO:
        sym = c["symbol"]
        try:
            px[sym] = prices.history(sym)["rows"]
            status["prices"]["ok"].append(sym)
        except Exception as e:  # noqa: BLE001
            status["prices"]["failed"][sym] = str(e)[:200]
        try:
            scr[sym] = screener.company(sym)
            status["fundamentals"]["ok"].append(sym)
        except Exception as e:  # noqa: BLE001
            status["fundamentals"]["failed"][sym] = str(e)[:200]
        try:
            rows = bse.announcements(c["bse"], sym, c["name"], start, end)
            for f in rows:
                f.update(classify.classify(f, financial=bool(c.get("financial"))))
            filings.extend(rows)
            status["filings"]["ok"].append(sym)
            log(f"{sym:12} prices {'ok' if sym in px else 'FAILED'}  filings {len(rows)}")
        except Exception as e:  # noqa: BLE001
            status["filings"]["failed"][sym] = str(e)[:200]
            log(f"{sym:12} filings FAILED: {e}")

    cutoff = (now - timedelta(days=ENRICH_DAYS)).isoformat()
    todo = [f for f in filings if f["dt"] >= cutoff and
            (f["tier"] == "high" or f["category"] == "orders")]
    log(f"Enriching {len(todo)} filings ({'model on' if use_llm and llm.available() else 'rules only'})")
    for f in todo:
        c = config.by_symbol(f["symbol"]) or {}
        fin = bool(c.get("financial"))
        if f["category"] == "results":
            table = None
            if use_llm and f.get("pdf_url") and llm.available():
                table = results.from_filing(f["pdf_url"], f.get("pdf_url_alt"), fin)
            if table is None and f["symbol"] in scr:
                table = results.from_screener(scr[f["symbol"]], date.fromisoformat(f["dt"][:10]), fin)
            if table:
                f["results"] = table
                f["what"], f["why"], f["why_source"] = table["observation"], None, "figures"
            else:
                f["what"] = f.get("headline") or f["title"]
        elif use_llm and llm.available():
            f.update(enrich.summarise(f))
            f.update(classify.promote_order(f, f.get("amount_cr"), ttm_revenue(scr.get(f["symbol"]))))
        else:
            f.update({"what": f.get("headline") or f["title"],
                      "why": enrich.RULE_WHY.get(f["category"]), "why_source": "rule"})

    market_date = max((rows[-1]["date"] for rows in px.values()), default=None)
    snap = {"mode": "live", "generated_at": now.isoformat(timespec="minutes"),
            "market_date": market_date, "days": days,
            "companies": [{k: c.get(k) for k in ("symbol", "name", "sector", "financial")}
                          for c in config.PORTFOLIO],
            "prices": px, "filings": sorted(filings, key=lambda f: f["dt"], reverse=True),
            "status": status}
    return snap


def main() -> int:
    ap = argparse.ArgumentParser(description="Refresh FINN's portfolio snapshot")
    ap.add_argument("--days", type=int, default=30)
    ap.add_argument("--no-llm", action="store_true")
    a = ap.parse_args()
    snap = run(a.days, not a.no_llm)
    st = snap["status"]
    if not st["prices"]["ok"] and not st["filings"]["ok"]:
        print("\nEvery source failed, so no snapshot was written. Run `python -m finn.doctor`.")
        return 1
    config.SNAPSHOT.parent.mkdir(parents=True, exist_ok=True)
    config.SNAPSHOT.write_text(json.dumps(snap, ensure_ascii=False), encoding="utf-8")
    print(f"\nWrote {config.SNAPSHOT}: {len(snap['filings'])} filings, "
          f"prices for {len(snap['prices'])}/{len(config.PORTFOLIO)} companies, "
          f"market data to {snap['market_date']}.")
    for src, s in st.items():
        if s["failed"]:
            print(f"  {src}: failed for {', '.join(s['failed'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
