"""HTTP API and static frontend.  Run:  uvicorn finn.app:app --port 8000"""
from __future__ import annotations
import json
from datetime import datetime, timedelta
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from . import alerts, briefing, classify, config, llm, research
from .sources import screener

app = FastAPI(title="FINN", docs_url=None, redoc_url=None)
WEB = config.ROOT / "web"
_snap_cache: dict = {"mtime": None, "data": None}


def snapshot() -> dict:
    """Live snapshot if one has been built, otherwise the labelled demo fixture."""
    path = config.SNAPSHOT if config.SNAPSHOT.exists() else config.DEMO_DIR / "snapshot.json"
    m = path.stat().st_mtime
    if _snap_cache["mtime"] != (str(path), m):
        _snap_cache.update(mtime=(str(path), m), data=json.loads(path.read_text(encoding="utf-8")))
    return _snap_cache["data"]


def demo_research(symbol: str) -> dict | None:
    p = config.DEMO_DIR / f"research_{symbol.upper()}.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def _settings(price: float, vol: float, lookback: int) -> dict:
    return {"price_pct": max(0.5, min(price, 20)), "volume_multiple": max(1.1, min(vol, 10)),
            "lookback": max(5, min(lookback, 60))}


@app.get("/api/status")
def status():
    s = snapshot()
    return {"mode": s["mode"], "generated_at": s["generated_at"], "market_date": s["market_date"],
            "companies": s["companies"], "source_status": s.get("status"),
            "llm": llm.available(), "usage": llm.usage_summary(),
            "models": {"bulk": config.MODEL_BULK, "reason": config.MODEL_REASON},
            "alertable": classify.ALERTABLE, "defaults": config.DEFAULT_ALERTS,
            "suggestions": (s.get("research_suggestions") or config.RESEARCH_SUGGESTIONS)}


@app.get("/api/briefing")
def get_briefing(hours: int = 24, start: str | None = None, end: str | None = None,
                 price: float = 3.0, vol: float = 2.0, lookback: int = 20, mute: str = ""):
    s = snapshot()
    anchor = datetime.fromisoformat(s["generated_at"])
    try:
        if start and end:
            a = datetime.fromisoformat(start)
            b = datetime.fromisoformat(end) + timedelta(hours=23, minutes=59)
        else:
            b, a = anchor, anchor - timedelta(hours=max(1, min(hours, 24 * 60)))
    except ValueError:
        raise HTTPException(400, "Dates must be YYYY-MM-DD") from None
    if a > b:
        raise HTTPException(400, "Start date is after end date")
    out = briefing.build(s, a, b, _settings(price, vol, lookback),
                         {m for m in mute.split(",") if m})
    for ev in out["moves"]:
        rows = s["prices"].get(ev["symbol"], [])
        upto = [r["close"] for r in rows if r["date"] <= ev["date"]][-30:]
        ev["spark"] = upto
    out["as_of"] = s["generated_at"]
    out["market_date"] = s["market_date"]
    return out


@app.get("/api/watch")
def watch(price: float = 3.0, vol: float = 2.0, lookback: int = 20):
    s = snapshot()
    st = _settings(price, vol, lookback)
    all_dates = sorted({r["date"] for rows in s["prices"].values() for r in rows})
    events = alerts.evaluate(s["prices"], st, all_dates[-30] if len(all_dates) >= 30 else (all_dates or [""])[0],
                             all_dates[-1] if all_dates else "")
    alerts.explain(events, s["filings"])
    names = {c["symbol"]: c for c in s["companies"]}
    for e in events:
        e["company"] = names.get(e["symbol"], {}).get("name", e["symbol"])
    table = []
    for c in s["companies"]:
        rows = s["prices"].get(c["symbol"])
        last = alerts.day_stats(rows, st["lookback"])[-1] if rows and len(rows) > 1 else None
        table.append({"symbol": c["symbol"], "name": c["name"], "sector": c.get("sector"),
                      "close": last and last["close"], "pct": last and last["pct"],
                      "vol_ratio": last and last["vol_ratio"], "date": last and last["date"],
                      "spark": [r["close"] for r in (rows or [])][-30:]})
    return {"settings": st, "events": events, "table": table, "sessions": min(30, len(all_dates))}


@app.get("/api/search")
def search(q: str = Query(min_length=1, max_length=40)):
    ql = q.strip().lower()
    s = snapshot()
    local = [{"name": c["name"], "symbol": c["symbol"], "in_portfolio": True}
             for c in s["companies"] if ql in c["name"].lower() or ql in c["symbol"].lower()]
    remote, note = [], None
    if s["mode"] != "demo" or not local:
        try:
            have = {c["symbol"] for c in local}
            remote = [r for r in screener.search(q) if r["symbol"] not in have][:6]
        except Exception:  # noqa: BLE001
            note = "Company search is unreachable right now. Enter the exact NSE symbol to open it."
            if ql.replace("&", "").replace("-", "").isalnum() and not local:
                remote = [{"name": f"Open {q.strip().upper()}", "symbol": q.strip().upper()}]
    return {"results": local + remote, "note": note}


def _guard(fn, *a):
    try:
        return fn(*a)
    except llm.LLMUnavailable as e:
        return {"available": False, "reason": f"Document analysis is unavailable: {e}", "needs_key": not llm.available()}
    except RuntimeError as e:
        raise HTTPException(404, str(e)) from None


@app.get("/api/research/{symbol}")
def get_research(symbol: str):
    d = demo_research(symbol)
    if d:
        return d["workspace"]
    return _guard(research.workspace, symbol)


@app.get("/api/research/{symbol}/{part}")
def get_research_part(symbol: str, part: str):
    if part not in ("ledger", "business", "case"):
        raise HTTPException(404, "Unknown section")
    d = demo_research(symbol)
    if d:
        return d[part]
    if not llm.available():
        return {"available": False, "needs_key": True,
                "reason": "Reading transcripts and annual reports needs a model key (GEMINI_API_KEY)."}
    return _guard(getattr(research, part), symbol)


class Question(BaseModel):
    question: str


@app.post("/api/research/{symbol}/ask")
def post_ask(symbol: str, body: Question):
    if demo_research(symbol):
        return {"found": False, "points": [], "searched": [],
                "note": "Questions run against a company's real documents, so they are switched off for the illustrative demo company."}
    if not llm.available():
        return {"found": False, "points": [], "searched": [],
                "note": "Answering from documents needs a model key (GEMINI_API_KEY)."}
    if len(body.question.strip()) < 4:
        raise HTTPException(400, "Ask a full question")
    return _guard(research.ask, symbol, body.question)


@app.exception_handler(Exception)
async def unhandled(_, exc):  # keep errors in the app's voice and out of the UI as stack traces
    return JSONResponse(status_code=500, content={"detail": f"{type(exc).__name__}: {str(exc)[:200]}"})


@app.get("/")
def index():
    return FileResponse(WEB / "index.html")


app.mount("/", StaticFiles(directory=WEB), name="web")
