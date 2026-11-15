"""Corporate announcements from BSE's public JSON feed (the one behind bseindia.com).

BSE rather than NSE: NSE gates its API behind short-lived cookies and blocks most server IPs.
The same filings are made to both exchanges, so nothing is lost for large caps.
"""
from __future__ import annotations
from datetime import date, datetime
from .. import util

API = "https://api.bseindia.com/BseIndiaAPI/api/AnnSubCategoryGetData/w"
ATTACH = "https://www.bseindia.com/xml-data/corpfiling/AttachLive/{name}"
ATTACH_OLD = "https://www.bseindia.com/xml-data/corpfiling/AttachHis/{name}"
HEADERS = {"Referer": "https://www.bseindia.com/", "Origin": "https://www.bseindia.com",
           "Accept": "application/json, text/plain, */*"}


def normalise(row: dict, symbol: str, company: str) -> dict | None:
    """One raw BSE row -> FINN filing record. Returns None for rows without a usable timestamp."""
    raw_dt = row.get("DissemDT") or row.get("NEWS_DT") or row.get("DT_TM")
    if not raw_dt:
        return None
    try:
        dt = datetime.fromisoformat(str(raw_dt)[:19])
    except ValueError:
        return None
    att = (row.get("ATTACHMENTNAME") or "").strip()
    return {
        "id": str(row.get("NEWSID") or util.key(symbol, str(raw_dt), row.get("NEWSSUB") or "")),
        "symbol": symbol,
        "company": company,
        "exchange": "BSE",
        "dt": dt.isoformat(timespec="minutes"),
        "title": " ".join((row.get("NEWSSUB") or "").split()),
        "headline": " ".join((row.get("HEADLINE") or "").split()),
        "bse_category": (row.get("CATEGORYNAME") or "").strip(),
        "bse_subcategory": (row.get("SUBCATNAME") or "").strip(),
        "pdf_url": ATTACH.format(name=att) if att else None,
        "pdf_url_alt": ATTACH_OLD.format(name=att) if att else None,
    }


def announcements(scrip: str, symbol: str, company: str, start: date, end: date,
                  max_pages: int = 6) -> list[dict]:
    """All filings for one scrip in [start, end], newest first. Raises on transport failure."""
    out, seen = [], set()
    for page in range(1, max_pages + 1):
        params = {"pageno": page, "strCat": "-1", "strPrevDate": start.strftime("%Y%m%d"),
                  "strScrip": scrip, "strSearch": "P", "strToDate": end.strftime("%Y%m%d"),
                  "strType": "C", "subcategory": "-1"}
        data = util.http_get(API, headers=HEADERS, params=params).json()
        rows = data.get("Table") or []
        for r in rows:
            rec = normalise(r, symbol, company)
            if rec and rec["id"] not in seen:
                seen.add(rec["id"])
                out.append(rec)
        total = ((data.get("Table1") or [{}])[0] or {}).get("ROWCNT") or 0
        if not rows or len(out) >= int(total or 0):
            break
    out.sort(key=lambda r: r["dt"], reverse=True)
    return out
