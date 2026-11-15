"""Live self-check of every external dependency.   python -m finn.doctor [SYMBOL]

Run this first on a new machine or host. Each line is one connector hitting the real source.
"""
from __future__ import annotations
import sys
from datetime import date, timedelta
from . import config, docs, llm
from .sources import bse, prices, screener


def check(name: str, fn) -> bool:
    try:
        print(f"PASS  {name}: {fn()}")
        return True
    except Exception as e:  # noqa: BLE001
        print(f"FAIL  {name}: {type(e).__name__}: {str(e)[:300]}")
        return False


def main() -> int:
    sym = (sys.argv[1] if len(sys.argv) > 1 else "TCS").upper()
    seed = config.by_symbol(sym) or {}
    state: dict = {}

    def px():
        h = prices.history(sym, ttl=0)
        return f"{len(h['rows'])} sessions via {h['source']}, last {h['rows'][-1]}"

    def scr():
        c = state["c"] = screener.company(sym, ttl=0)
        return (f"{c['name']} ({c['basis']}), BSE {c['bse']}, tables {sorted(c['tables'])}, "
                f"{len(c['annual_reports'])} annual reports, "
                f"{sum(1 for x in c['concalls'] if x['transcript'])} transcripts")

    def ann():
        code = seed.get("bse") or state.get("c", {}).get("bse")
        if not code:
            raise RuntimeError("no BSE scrip code (Screener check must pass first)")
        rows = bse.announcements(code, sym, sym, date.today() - timedelta(days=30), date.today())
        return f"{len(rows)} filings in 30 days; latest: {rows[0]['dt']} {rows[0]['title'][:70]}" if rows else "0 filings"

    def transcript():
        calls = [x for x in state["c"]["concalls"] if x["transcript"]]
        d = docs.get(calls[0]["transcript"])
        return f"{calls[0]['label']}: {len(d['pages'])} pages, {d['chars']} characters of text"

    def model(tier):
        return lambda: f"{llm.ask_json('Return JSON {\"ok\": true}', tier=tier, purpose='doctor')} via {llm._model(tier)}"

    ok = [check("Prices (Yahoo Finance)", px), check("Fundamentals (Screener.in)", scr),
          check("Announcements (BSE)", ann)]
    if "c" in state:
        ok.append(check("Transcript download and text", transcript))
    if llm.available():
        ok += [check("Model, bulk tier", model("bulk")), check("Model, reasoning tier", model("reason"))]
    else:
        print("SKIP  Model: GEMINI_API_KEY is not set (FINN still runs, without document analysis)")
    return 0 if all(ok) else 1


if __name__ == "__main__":
    sys.exit(main())
