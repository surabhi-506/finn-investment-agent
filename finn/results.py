"""Quarterly results: pull the headline numbers out of the actual filing, then do the arithmetic
in Python. The model only reads the table; it never computes a growth rate.

EBITDA is rarely printed in Indian results tables, so it is derived and labelled as calculated:
    EBITDA = profit before exceptional items and tax + finance costs + depreciation - other income
For lenders EBITDA is not a meaningful measure and is left out on purpose.
"""
from __future__ import annotations
import re
from datetime import date
from . import docs, llm, util

TO_CRORE = {"crore": 1, "crores": 1, "cr": 1, "lakh": 0.01, "lakhs": 0.01, "lac": 0.01, "lacs": 0.01,
            "million": 0.1, "millions": 0.1, "mn": 0.1, "billion": 100, "bn": 100,
            "thousand": 0.0001, "thousands": 0.0001, "rupees": 1e-7}
FIELDS = ["revenue", "other_income", "finance_costs", "depreciation",
          "pbt_before_exceptional", "pbt", "pat"]

PROMPT = """You are reading the financial results table from an Indian listed company's stock
exchange filing. Extract figures exactly as printed. Do not calculate, estimate or infer.

Rules:
- If both consolidated and standalone statements are present, use CONSOLIDATED for every figure.
  Never mix the two.
- Use the three-month (quarter) columns only: the latest quarter, the immediately preceding
  quarter, and the same quarter of the previous year. Ignore half-year, nine-month and
  full-year columns.
- revenue = "Revenue from operations". For a bank or NBFC use "Total income" and set
  is_financial true.
- pbt_before_exceptional = profit before exceptional items and tax, if that line exists.
- pbt = profit before tax (after exceptional items). pat = net profit for the period after tax
  (before other comprehensive income; total, including minority share).
- Use null for anything not printed. Numbers only, negative for losses, no commas.

Return JSON:
{"basis": "consolidated" or "standalone", "unit": "crore|lakh|million|billion|thousand",
 "is_financial": true/false,
 "current":  {"label": "e.g. Quarter ended 30 Sep 2026", "revenue": n, "other_income": n,
              "finance_costs": n, "depreciation": n, "pbt_before_exceptional": n, "pbt": n, "pat": n},
 "previous": {same keys}, "year_ago": {same keys}}

FILING TEXT:
"""


def _relevant_text(doc: dict, limit: int = 24000) -> str:
    """Only the pages that hold the P&L table, so the bulk model reads a few pages, not forty."""
    hits = [p for p in doc["pages"]
            if re.search(r"profit before tax|profit/?\(?loss\)? before", p["text"], re.I)
            and re.search(r"revenue from operations|total income|interest earned", p["text"], re.I)]
    hits = hits or doc["pages"][:6]
    return "\n\n".join(f"[page {p['page']}]\n{p['text']}" for p in hits)[:limit]


def ebitda(col: dict) -> float | None:
    base = col.get("pbt_before_exceptional")
    if base is None:
        base = col.get("pbt")
    fin, dep = col.get("finance_costs"), col.get("depreciation")
    if base is None or fin is None or dep is None:
        return None
    return base + fin + dep - (col.get("other_income") or 0)


def build(cols: dict, *, basis: str, source: str, is_financial: bool, labels: dict,
          ebitda_kind: str = "calculated") -> dict:
    """cols = {current|previous|year_ago: {revenue, ebitda, pbt, pat}} in Rs crore -> table."""
    rows = []
    for metric, name in (("revenue", "Revenue"), ("ebitda", "EBITDA"), ("pbt", "PBT"), ("pat", "PAT")):
        cur, prev, yoy = (cols[c].get(metric) for c in ("current", "previous", "year_ago"))
        row = {"metric": name, "cur": _r(cur), "prev": _r(prev), "yoy": _r(yoy),
               "qoq_pct": util.pct_change(cur, prev), "yoy_pct": util.pct_change(cur, yoy),
               "kind": ebitda_kind if metric == "ebitda" else "reported"}
        if metric == "ebitda" and is_financial:
            row["note"] = "Not meaningful for a lender"
        elif cur is None:
            row["note"] = "Not available in the source"
        rows.append(row)
    margin = {c: _margin(cols[c]) for c in ("current", "previous", "year_ago")}
    out = {"basis": basis, "unit": "Rs crore", "source": source, "is_financial": is_financial,
           "labels": labels, "rows": rows, "ebitda_margin": margin}
    out["observation"] = observe(out)
    return out


def _r(v):
    return None if v is None else round(v, 1)


def _margin(col: dict) -> float | None:
    if col.get("ebitda") is None or not col.get("revenue"):
        return None
    return round(col["ebitda"] / col["revenue"] * 100, 1)


def observe(t: dict) -> str:
    """Two short sentences, each one a direct reading of the table. Nothing is asserted that
    the figures do not show."""
    rows = {r["metric"]: r for r in t["rows"]}
    rev, pat = rows["Revenue"], rows["PAT"]
    parts = []
    if rev["yoy_pct"] is not None:
        s = f"Revenue {_dir(rev['yoy_pct'])} {abs(rev['yoy_pct'])}% YoY"
        if rev["qoq_pct"] is not None:
            same = (rev["qoq_pct"] > 0) == (rev["yoy_pct"] > 0) and rev["qoq_pct"] != 0
            s += (f" and {abs(rev['qoq_pct'])}% QoQ" if same
                  else f" but {_dir(rev['qoq_pct'])} {abs(rev['qoq_pct'])}% QoQ")
        parts.append(s + ".")
    m = t["ebitda_margin"]
    if m["current"] is not None and m["year_ago"] is not None:
        bps = round((m["current"] - m["year_ago"]) * 100)
        if abs(bps) >= 20:
            parts.append(f"EBITDA margin {'widened' if bps > 0 else 'narrowed'} to {m['current']}% "
                         f"from {m['year_ago']}% a year ago.")
            if bps <= -50 and (rev["yoy_pct"] or 0) > 0:
                parts.append("Sales growth has not carried through to operating profit.")
        else:
            parts.append(f"EBITDA margin was steady at {m['current']}%.")
    if pat["yoy_pct"] is not None and rev["yoy_pct"] is not None:
        if pat["yoy_pct"] < 0 < rev["yoy_pct"]:
            parts.append(f"PAT fell {abs(pat['yoy_pct'])}% YoY despite higher revenue.")
        elif pat["yoy_pct"] - rev["yoy_pct"] >= 5:
            parts.append(f"PAT grew faster than revenue, up {pat['yoy_pct']}% YoY.")
        elif len(parts) < 2:
            parts.append(f"PAT {_dir(pat['yoy_pct'])} {abs(pat['yoy_pct'])}% YoY.")
    return " ".join(parts)


def _dir(p: float) -> str:
    return "rose" if p > 0 else "fell" if p < 0 else "was flat at"


def from_filing(pdf_url: str, alt_url: str | None = None, financial_hint: bool = False) -> dict | None:
    """Read the results PDF. Returns None when the model is unavailable or the extraction
    fails its sanity checks; the caller then falls back and says so."""
    try:
        doc = docs.get(pdf_url, alt_url)
        if docs.is_scanned(doc):
            raw = docs.fetch_bytes(pdf_url)
            if len(raw) > 12 * 1024 * 1024:
                return None
            data = llm.ask_json(PROMPT + "(see attached PDF)", tier="bulk", purpose="results", pdf=raw)
        else:
            data = llm.ask_json(PROMPT + _relevant_text(doc), tier="bulk", purpose="results")
    except Exception:  # noqa: BLE001 - any failure here means "no first cut", never a guess
        return None
    return from_extraction(data, financial_hint)


def from_extraction(data: dict, financial_hint: bool = False) -> dict | None:
    k = TO_CRORE.get(str(data.get("unit", "")).lower().strip())
    cur = data.get("current") or {}
    if k is None or util.to_num(cur.get("revenue")) in (None, 0) or util.to_num(cur.get("pat")) is None:
        return None
    fin = bool(data.get("is_financial")) or financial_hint
    cols, labels = {}, {}
    for name in ("current", "previous", "year_ago"):
        raw = data.get(name) or {}
        col = {f: (None if util.to_num(raw.get(f)) is None else util.to_num(raw.get(f)) * k) for f in FIELDS}
        col["ebitda"] = None if fin else ebitda(col)
        cols[name], labels[name] = col, raw.get("label") or ""
    c = cols["current"]
    if abs(c["pat"]) > abs(c["revenue"]) * 1.5:  # unit or column mix-up
        return None
    return build(cols, basis=data.get("basis") or "as filed", source="filing",
                 is_financial=fin, labels=labels)


QUARTER_ENDS = {3: "Mar", 6: "Jun", 9: "Sep", 12: "Dec"}


def expected_quarter(filed: date) -> str:
    """Label of the latest quarter that had ended before the filing date, e.g. 'Sep 2026'."""
    y, m = filed.year, filed.month
    q = ((m - 1) // 3) * 3  # last completed quarter-end month, 0 means December of last year
    return f"Dec {y - 1}" if q == 0 else f"{QUARTER_ENDS[q]} {y}"


def from_screener(company: dict, filed: date, financial: bool = False) -> dict | None:
    """Fallback: Screener's standardised quarterly table. Used only when it already carries the
    quarter this filing reports, so stale numbers are never shown against a new filing."""
    q = (company.get("tables") or {}).get("quarters")
    if not q or len(q["cols"]) < 5 or q["cols"][-1] != expected_quarter(filed):
        return None
    rows = q["rows"]
    rev = rows.get("Sales") or rows.get("Revenue")
    op = None if financial else rows.get("Operating Profit")
    pbt, pat = rows.get("Profit before tax"), rows.get("Net Profit")
    if not rev or not pat:
        return None
    idx = {"current": -1, "previous": -2, "year_ago": -5}
    cols = {n: {"revenue": rev[i], "ebitda": op[i] if op else None,
                "pbt": pbt[i] if pbt else None, "pat": pat[i]} for n, i in idx.items()}
    labels = {n: q["cols"][i] for n, i in idx.items()}
    return build(cols, basis=company.get("basis", ""), source="screener", is_financial=financial,
                 labels=labels, ebitda_kind="reported")
