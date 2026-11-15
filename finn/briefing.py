"""Assemble the briefing for a time window from the snapshot: threads, tiers, moves, calendar."""
from __future__ import annotations
from datetime import datetime, timedelta
from . import alerts, classify

THREADABLE = {"results", "mna", "management", "orders", "capital", "capex", "regulatory"}


def thread(filings: list[dict]) -> list[dict]:
    """Collapse filings about the same event (same company, same category, within 48 hours)
    into one item. The lead is the enriched filing if there is one, else the earliest."""
    out: list[dict] = []
    open_threads: dict[tuple, dict] = {}
    for f in sorted(filings, key=lambda x: x["dt"]):
        k = (f["symbol"], f["category"])
        lead = open_threads.get(k)
        if (f["category"] in THREADABLE and lead is not None and
                datetime.fromisoformat(f["dt"]) - datetime.fromisoformat(lead["_last"]) <= timedelta(hours=48)):
            richer = _rich(f) > _rich(lead)
            if richer:
                keep = {"related": lead["related"] + [_ref(lead)], "_last": f["dt"]}
                out.remove(lead)
                lead = {**f, **keep}
                out.append(lead)
                open_threads[k] = lead
            else:
                lead["related"].append(_ref(f))
                lead["_last"] = f["dt"]
            if f["tier"] == "high":
                lead["tier"] = "high"
            continue
        item = {**f, "related": [], "_last": f["dt"]}
        out.append(item)
        open_threads[k] = item
    for i in out:
        i.pop("_last", None)
    return out


def _rich(f: dict) -> int:
    return (2 if f.get("results") else 0) + (1 if f.get("why_source") == "filing" else 0) + (1 if f.get("person") else 0)


def _ref(f: dict) -> dict:
    return {"title": f["title"], "dt": f["dt"], "pdf_url": f.get("pdf_url")}


def build(snap: dict, start: datetime, end: datetime, settings: dict, muted: set[str]) -> dict:
    s_iso, e_iso = start.isoformat(timespec="minutes"), end.isoformat(timespec="minutes")
    in_window = [f for f in snap["filings"] if s_iso <= f["dt"] <= e_iso]
    items = thread(in_window)
    for i in items:
        if i["tier"] == "high" and i["category"] in muted:
            i["tier"], i["muted"] = "routine", True
    items.sort(key=lambda x: x["dt"], reverse=True)
    high = [i for i in items if i["tier"] == "high"]
    watch = [i for i in items if i["tier"] == "watch" and i["category"] != "calendar"]
    routine = [i for i in items if i["tier"] == "routine"]

    events = alerts.evaluate(snap["prices"], settings, s_iso[:10], e_iso[:10])
    alerts.explain(events, snap["filings"])
    names = {c["symbol"]: c["name"] for c in snap["companies"]}
    for ev in events:
        ev["company"] = names.get(ev["symbol"], ev["symbol"])

    upcoming = []
    for f in snap["filings"]:
        if f["category"] != "calendar":
            continue
        d = classify.find_date(f.get("headline") or "") or classify.find_date(f["title"])
        if d and d.isoformat() >= e_iso[:10]:
            upcoming.append({"symbol": f["symbol"], "company": f["company"], "date": d.isoformat(),
                             "title": f["title"], "pdf_url": f.get("pdf_url")})
    seen, cal = set(), []
    for u in sorted(upcoming, key=lambda u: u["date"]):
        if (u["symbol"], u["date"]) not in seen:
            seen.add((u["symbol"], u["date"]))
            cal.append(u)

    return {"window": {"start": s_iso, "end": e_iso},
            "counts": {"filings": len(in_window), "high": len(high), "watch": len(watch),
                       "routine": len(routine), "moves": len(events),
                       "unexplained": sum(1 for e in events if not e["explained_by"])},
            "high": high, "watch": watch, "routine": routine, "moves": events, "upcoming": cal[:8]}
