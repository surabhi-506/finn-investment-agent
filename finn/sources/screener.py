"""Screener.in company page: standardised financial tables plus links to the primary documents
(annual reports and concall transcripts, which point at BSE or the company's own site).

parse_company() is pure (HTML in, dict out) so it can be tested without the network.
"""
from __future__ import annotations
import re
from bs4 import BeautifulSoup
from .. import util

BASE = "https://www.screener.in"
SECTIONS = {"quarters": "quarters", "profit-loss": "pl", "balance-sheet": "bs",
            "cash-flow": "cf", "ratios": "ratios"}


def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").replace("\xa0", " ")).strip().rstrip("+").strip()


def _table(section) -> dict | None:
    t = section.find("table") if section else None
    if not t:
        return None
    head = [_clean(th.get_text()) for th in (t.find("thead") or t).find_all("th")]
    cols = [h for h in head[1:] if h]
    rows = {}
    for tr in (t.find("tbody") or t).find_all("tr"):
        tds = tr.find_all("td")
        if len(tds) < 2:
            continue
        label = _clean(tds[0].get_text())
        if not label or label.lower().startswith("raw pdf"):
            continue
        rows[label] = [util.to_num(_clean(td.get_text())) for td in tds[1:1 + len(cols)]]
    return {"cols": cols, "rows": rows} if cols and rows else None


def _doc_list(soup, title_re: str):
    """Find the list under a documents sub-heading such as 'Annual reports' or 'Concalls'."""
    for h in soup.find_all(["h3", "h2", "h4"]):
        if re.search(title_re, h.get_text(), re.I):
            box = h.find_parent("div")
            ul = (box.find("ul") if box else None) or h.find_next("ul")
            if ul:
                return ul
    return None


def parse_company(html: str, url: str = "") -> dict:
    soup = BeautifulSoup(html, "html.parser")
    h1 = soup.find("h1")
    out = {"name": _clean(h1.get_text()) if h1 else "", "url": url, "bse": None, "nse": None,
           "basis": "consolidated" if "/consolidated" in url else "standalone",
           "about": "", "ratios_top": {}, "tables": {}, "annual_reports": [], "concalls": []}

    for a in soup.find_all("a", href=True):
        txt = _clean(a.get_text())
        m = re.match(r"BSE:\s*(\d{6})", txt)
        if m:
            out["bse"] = m.group(1)
        m = re.match(r"NSE\s*:\s*([A-Z0-9&\-]+)", txt)
        if m:
            out["nse"] = m.group(1)

    about = soup.select_one(".company-profile .about") or soup.select_one(".about")
    if about:
        out["about"] = _clean(about.get_text())

    for li in soup.select("#top-ratios li"):
        name = li.select_one(".name")
        nums = [util.to_num(_clean(n.get_text())) for n in li.select(".number")]
        if name and nums:
            out["ratios_top"][_clean(name.get_text())] = nums[0] if len(nums) == 1 else nums

    for sec_id, k in SECTIONS.items():
        t = _table(soup.find(id=sec_id))
        if t:
            out["tables"][k] = t

    ul = _doc_list(soup, r"annual\s+reports")
    if ul:
        for a in ul.find_all("a", href=True):
            label = re.sub(r"\s*from\s+\w+$", "", _clean(a.get_text(" ")))
            m = re.search(r"(20\d\d)", label)
            out["annual_reports"].append({"label": label, "year": int(m.group(1)) if m else None,
                                          "url": a["href"]})
    ul = _doc_list(soup, r"concalls?")
    if ul:
        for li in ul.find_all("li"):
            m = re.search(r"([A-Z][a-z]{2})\w*\s+(20\d\d)", _clean(li.get_text(" ")))
            links = {_clean(a.get_text()).lower(): a["href"] for a in li.find_all("a", href=True)}
            if m:
                out["concalls"].append({"label": f"{m.group(1)} {m.group(2)}",
                                        "transcript": links.get("transcript"),
                                        "ppt": links.get("ppt"), "notes": links.get("notes")})
    return out


def _has_numbers(c: dict) -> bool:
    q = c["tables"].get("quarters") or c["tables"].get("pl")
    return bool(q and any(v is not None for row in q["rows"].values() for v in row))


def company(symbol: str, ttl: float = 12 * 3600) -> dict:
    """Consolidated page when it has data, otherwise standalone. Raises if the symbol is unknown."""
    sym = symbol.upper().strip()
    k = util.key("scr", sym)
    hit = util.cache_get("screener", k, ttl)
    if hit:
        return hit
    last = None
    for path in (f"/company/{sym}/consolidated/", f"/company/{sym}/"):
        try:
            r = util.http_get(BASE + path, tries=2)
            c = parse_company(r.text, BASE + path)
            if c["name"] and _has_numbers(c):
                c["symbol"] = sym
                util.cache_put("screener", k, c)
                return c
        except Exception as e:  # noqa: BLE001 - fall through to the standalone page
            last = e
    raise RuntimeError(f"No Screener data for {sym}" + (f" ({last})" if last else ""))


def search(q: str) -> list[dict]:
    """Company search. Returns [{name, symbol}] ; symbol is taken from the company URL."""
    r = util.http_get(BASE + "/api/company/search/", params={"q": q}, tries=2)
    out = []
    for it in r.json():
        m = re.search(r"/company/([^/]+)/", it.get("url") or "")
        if m:
            out.append({"name": it.get("name") or m.group(1), "symbol": m.group(1).upper()})
    return out
