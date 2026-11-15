"""Pull: an on-demand research workspace for any Screener-listed ticker.

Two layers, kept apart on purpose:
  numbers  -> reported financials (standardised by Screener from company filings) and ratios
              calculated here in Python. Instant, free, no model.
  words    -> annual reports and earnings-call transcripts, read by a model that must quote.
              Every quote is checked against the page text before it is shown.
"""
from __future__ import annotations
import re
from concurrent.futures import ThreadPoolExecutor
from . import docs, llm, retrieval, util
from .sources import screener

AR_PAGES = 220  # the narrative sections sit at the front; statements come from the tables instead
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


# ----------------------------------------------------------------------------- numbers
def row(table: dict | None, *names: str) -> list | None:
    if not table:
        return None
    low = {k.lower(): v for k, v in table["rows"].items()}
    for n in names:
        for k, v in low.items():
            if k == n.lower() or k.startswith(n.lower()):
                return v
    return None


def cagr(series: list, years: int) -> float | None:
    vals = [v for v in series]
    if len(vals) <= years or vals[-1] is None or vals[-1 - years] is None:
        return None
    a, b = vals[-1 - years], vals[-1]
    if a <= 0 or b <= 0:
        return None
    return round(((b / a) ** (1 / years) - 1) * 100, 1)


def _last(series, n):
    return (series or [])[-n:]


def _div(a, b, scale=1.0, nd=2):
    if a is None or b is None or b == 0:
        return None
    return round(a / b * scale, nd)


def workspace(symbol: str) -> dict:
    c = screener.company(symbol)
    t = c["tables"]
    pl, bs, cf, rt, q = t.get("pl"), t.get("bs"), t.get("cf"), t.get("ratios"), t.get("quarters")
    src = {"label": f"Reported financials, {c['basis']} (Screener.in)", "url": c["url"]}
    financial = row(pl, "Sales") is None and row(pl, "Revenue") is not None

    # --- annual P&L, with the TTM column split off
    cols = list(pl["cols"]) if pl else []
    has_ttm = bool(cols) and cols[-1].upper() == "TTM"
    fy = cols[:-1] if has_ttm else cols
    cut = lambda s: None if s is None else (s[:-1] if has_ttm else s)  # noqa: E731
    sales_all = row(pl, "Sales", "Revenue")
    op_all = row(pl, "Operating Profit", "Financing Profit")
    np_all = row(pl, "Net Profit")
    sales, op, np_ = cut(sales_all), cut(op_all), cut(np_all)
    opm = [_div(o, s, 100, 1) for o, s in zip(op or [], sales or [])]
    n = min(8, len(fy))
    traj = {"years": _last(fy, n), "sales": _last(sales, n), "op_profit": _last(op, n),
            "opm": _last(opm, n), "net_profit": _last(np_, n),
            "cagr": {"sales_3y": cagr(sales or [], 3), "sales_5y": cagr(sales or [], 5),
                     "profit_3y": cagr(np_ or [], 3), "profit_5y": cagr(np_ or [], 5)},
            "op_label": "Financing profit" if financial else "Operating profit"}
    traj["reading"] = _read_trajectory(traj)

    # --- balance sheet
    bcols = bs["cols"] if bs else []
    eq, res = row(bs, "Equity Capital"), row(bs, "Reserves")
    debt = row(bs, "Borrowings", "Borrowing")
    worth = [None if a is None or b is None else a + b for a, b in zip(eq or [], res or [])]
    de = [_div(d, w) for d, w in zip(debt or [], worth)]
    m = min(6, len(bcols))
    bal = {"years": _last(bcols, m), "borrowings": _last(debt, m), "net_worth": _last(worth, m),
           "debt_equity": _last(de, m), "financial": financial,
           "working_capital": {k: _last(row(rt, lab), m) for k, lab in (
               ("debtor_days", "Debtor Days"), ("inventory_days", "Inventory Days"),
               ("payable_days", "Days Payable"), ("cash_cycle", "Cash Conversion Cycle"))},
           "wc_years": _last(rt["cols"], m) if rt else []}
    bal["reading"] = _read_balance(bal)

    # --- cash quality: operating cash flow against reported profit, year by year
    ccols = cf["cols"] if cf else []
    cfo = row(cf, "Cash from Operating Activity")
    np_by_year = dict(zip(fy, np_ or []))
    k = min(6, len(ccols))
    years = _last(ccols, k)
    cfo_k = _last(cfo, k)
    pat_k = [np_by_year.get(y) for y in years]
    conv = [_div(a, b, 100, 0) if (b or 0) > 0 else None for a, b in zip(cfo_k or [], pat_k)]
    pairs = [(a, b) for a, b in zip(cfo_k or [], pat_k) if a is not None and b is not None][-5:]
    cum = {"cfo": round(sum(a for a, _ in pairs)), "pat": round(sum(b for _, b in pairs)),
           "years": len(pairs)} if pairs else None
    if cum:
        cum["ratio"] = _div(cum["cfo"], cum["pat"], 100, 0) if cum["pat"] > 0 else None
    cash = {"years": years, "cfo": cfo_k, "pat": pat_k, "conversion": conv, "cumulative": cum,
            "financial": financial}
    cash["reading"] = _read_cash(cash)

    # --- snapshot: latest numbers at a glance
    period = "TTM" if has_ttm else (fy[-1] if fy else "")
    pick = lambda s: None if not s else s[-1]  # noqa: E731
    snap = [
        {"label": "Revenue", "value": pick(sales_all), "unit": "cr", "period": period, "kind": "reported"},
        {"label": traj["op_label"] + " margin", "value": _div(pick(op_all), pick(sales_all), 100, 1),
         "unit": "%", "period": period, "kind": "calculated"},
        {"label": "Net profit", "value": pick(np_all), "unit": "cr", "period": period, "kind": "reported"},
        {"label": "ROCE", "value": pick(row(rt, "ROCE")), "unit": "%",
         "period": rt["cols"][-1] if rt else "", "kind": "reported"},
        {"label": "Debt to equity", "value": pick(de), "unit": "x",
         "period": bcols[-1] if bcols else "", "kind": "calculated"},
        {"label": "Cash conversion", "value": cum and cum.get("ratio"), "unit": "%",
         "period": f"{cum['years']}y cumulative" if cum else "", "kind": "calculated"},
    ]
    if financial:
        snap = [s for s in snap if s["label"] not in ("Debt to equity", "Cash conversion", "ROCE")]

    quarters = None
    if q:
        j = min(8, len(q["cols"]))
        qs, qo, qn = row(q, "Sales", "Revenue"), row(q, "Operating Profit", "Financing Profit"), row(q, "Net Profit")
        quarters = {"cols": _last(q["cols"], j), "sales": _last(qs, j), "op_profit": _last(qo, j),
                    "opm": [_div(a, b, 100, 1) for a, b in zip(_last(qo, j) or [], _last(qs, j) or [])],
                    "pbt": _last(row(q, "Profit before tax"), j), "net_profit": _last(qn, j)}

    calls = transcripts(c)
    return {"symbol": c.get("symbol", symbol.upper()), "name": c["name"], "basis": c["basis"],
            "financial": financial, "source": src, "market": {
                k: c["ratios_top"].get(k) for k in ("Market Cap", "Current Price", "Stock P/E")},
            "snapshot": snap, "trajectory": traj, "balance": bal, "cash": cash, "quarters": quarters,
            "documents": {"annual_reports": c["annual_reports"][:3],
                          "transcripts": [{"label": x["label"], "url": x["transcript"]} for x in calls[:6]]},
            "llm": llm.available()}


def _read_trajectory(t: dict) -> list[str]:
    out, c = [], t["cagr"]
    if c["sales_5y"] is not None and c["profit_5y"] is not None:
        rel = "faster than" if c["profit_5y"] > c["sales_5y"] + 1 else "slower than" if c["profit_5y"] < c["sales_5y"] - 1 else "in line with"
        out.append(f"Over five years revenue compounded at {c['sales_5y']}% and net profit at {c['profit_5y']}%, profit {rel} sales.")
    elif c["sales_3y"] is not None:
        out.append(f"Over three years revenue compounded at {c['sales_3y']}%.")
    if c["sales_3y"] is not None and c["sales_5y"] is not None and abs(c["sales_3y"] - c["sales_5y"]) >= 3:
        out.append(f"Growth has {'accelerated' if c['sales_3y'] > c['sales_5y'] else 'slowed'}: {c['sales_3y']}% a year over the last three.")
    m = [v for v in t["opm"] if v is not None]
    if len(m) >= 4:
        d = round(m[-1] - m[-4], 1)
        if abs(d) >= 1:
            out.append(f"{t['op_label']} margin has {'expanded' if d > 0 else 'compressed'} {abs(d)} points in three years, to {m[-1]}%.")
        else:
            out.append(f"{t['op_label']} margin is stable near {m[-1]}%.")
    return out


def _read_balance(b: dict) -> list[str]:
    out = []
    de = [v for v in b["debt_equity"] if v is not None]
    if b["financial"]:
        return ["Leverage ratios are not read the usual way for a lender; borrowings are its raw material."]
    if len(de) >= 2:
        if de[-1] < 0.05:
            out.append("The balance sheet carries almost no debt.")
        else:
            trend = "rising" if de[-1] > de[0] + 0.1 else "falling" if de[-1] < de[0] - 0.1 else "steady"
            out.append(f"Debt to equity is {de[-1]}x, {trend} from {de[0]}x.")
    cc = [v for v in (b["working_capital"].get("cash_cycle") or []) if v is not None]
    if len(cc) >= 2:
        d = round(cc[-1] - cc[0])
        if abs(d) >= 5:
            out.append(f"The cash conversion cycle has {'lengthened' if d > 0 else 'shortened'} by {abs(d)} days to {round(cc[-1])}.")
        else:
            out.append(f"The cash conversion cycle is steady at about {round(cc[-1])} days.")
    return out


def _read_cash(c: dict) -> list[str]:
    if c["financial"]:
        return ["Operating cash flow of a lender moves with loan growth, so cash conversion is not a quality test here."]
    cum = c["cumulative"]
    if not cum or cum.get("ratio") is None:
        return []
    r = cum["ratio"]
    verdict = ("Profits are converting to cash." if r >= 90 else
               "A meaningful share of profit is not arriving as cash." if r < 70 else
               "Cash conversion is adequate, not strong.")
    return [f"Over {cum['years']} years, operating cash flow was {r:.0f}% of net profit. {verdict}"]


# ----------------------------------------------------------------------------- documents
def _call_key(label: str) -> int:
    m = re.match(r"([A-Za-z]{3})\s+(\d{4})", label or "")
    return int(m.group(2)) * 12 + MONTHS.index(m.group(1).title()) if m and m.group(1).title() in MONTHS else 0


def transcripts(company: dict) -> list[dict]:
    calls = [x for x in company.get("concalls", []) if x.get("transcript")]
    return sorted(calls, key=lambda x: _call_key(x["label"]), reverse=True)


def _load(calls: list[dict]) -> list[tuple[dict, dict]]:
    """Download and parse transcripts in parallel; a transcript that fails is skipped, not faked."""
    def one(call):
        try:
            return call, docs.get(call["transcript"])
        except Exception:  # noqa: BLE001
            return call, None
    with ThreadPoolExecutor(max_workers=4) as ex:
        return [(c, d) for c, d in ex.map(one, calls) if d and d["chars"] > 2000]


def _doc_text(doc: dict, limit: int = 110000) -> str:
    return "\n".join(f"[page {p['page']}] {p['text']}" for p in doc["pages"])[:limit]


def _fin_block(ws: dict) -> str:
    """The only numbers the reasoning model is allowed to use."""
    lines = [f"REPORTED FINANCIALS ({ws['basis']}, Rs crore)"]
    q = ws["quarters"]
    if q:
        lines.append("Quarter | Revenue | Operating profit | OPM % | PBT | Net profit")
        for i, c in enumerate(q["cols"]):
            lines.append(" | ".join(str(x) for x in (
                c, q["sales"][i] if q["sales"] else None, q["op_profit"][i] if q["op_profit"] else None,
                q["opm"][i] if q["opm"] else None, q["pbt"][i] if q["pbt"] else None,
                q["net_profit"][i] if q["net_profit"] else None)))
        yoy = []
        for i in range(4, len(q["cols"])):
            g = util.pct_change(q["sales"][i], q["sales"][i - 4]) if q["sales"] else None
            if g is not None:
                yoy.append(f"{q['cols'][i]}: {g}%")
        if yoy:
            lines.append("Revenue growth YoY (calculated): " + ", ".join(yoy))
    t = ws["trajectory"]
    lines.append("Year | Revenue | Operating profit | OPM % | Net profit")
    for i, y in enumerate(t["years"]):
        lines.append(" | ".join(str(x) for x in (y, t["sales"][i], t["op_profit"][i] if t["op_profit"] else None,
                                                  t["opm"][i] if t["opm"] else None,
                                                  t["net_profit"][i] if t["net_profit"] else None)))
    for i in range(1, len(t["years"])):
        g = util.pct_change(t["sales"][i], t["sales"][i - 1])
        if g is not None:
            lines.append(f"Revenue growth {t['years'][i]}: {g}% (calculated)")
    return "\n".join(lines)


# ----------------------------------------------------------------------------- Promise Ledger
EXTRACT = """This is the transcript of an Indian listed company's earnings call ({label}).
List what MANAGEMENT explicitly said about the FUTURE that can later be checked against results.

Include only statements with a checkable target: a number, a range, a direction with a period
("margins will improve in H2"), a dated milestone ("plant commissions by March"), or a capex
or capacity figure. Exclude general optimism, descriptions of the past, and anything said by
analysts. At most 8, the most concrete first. If there are none, return an empty list.

For each: copy the sentence VERBATIM from the transcript (max 45 words, no paraphrase, no
ellipsis) and give the page number from the nearest [page N] marker before it.

Return JSON: {{"statements": [{{"quote": "...", "page": N, "speaker": "name or role",
 "metric": "revenue|margin|profit|capex|capacity|volume|other",
 "target": "what was promised, in under 14 words", "period": "when it should show, e.g. FY26 or Q3 FY26",
 "kind": "guidance|expectation"}}]}}

TRANSCRIPT:
{text}
"""

ASSESS = """You are checking what a company's management said on earnings calls against what the
company then reported. Use ONLY the reported financials and later-call excerpts given below.
Do not use any outside knowledge of the company.

For each statement decide:
- "delivered": the reported number or later disclosure meets the target
- "partly": directionally right but short of the stated target, or met late
- "missed": the reported number contradicts it
- "too_early": the period it refers to is not yet in the reported figures
- "not_measurable": the supplied data cannot confirm or refute it (say what would)
Compare like with like: same metric, same period. Never force a verdict; when in doubt use
"not_measurable". In "outcome" state the actual figures you relied on (max 30 words). If a
later call revised the target, say so in the outcome.

Return JSON: {{"assessments": [{{"id": "S1", "verdict": "...", "outcome": "..."}}]}}

{fin}

STATEMENTS:
{statements}
"""


def ledger(symbol: str) -> dict:
    """Promise Ledger: what management said on the last calls, checked against what followed."""
    ws = workspace(symbol)
    c = screener.company(symbol)
    calls = transcripts(c)[:5]
    if not calls:
        return {"available": False, "reason": "No earnings-call transcripts are linked for this company."}
    ck = util.key("ledger", symbol.upper(), *[x["transcript"] for x in calls],
                  (ws["quarters"] or {}).get("cols", [""])[-1])
    hit = util.cache_get("ledger", ck)
    if hit:
        return hit
    loaded = _load(calls)
    if not loaded:
        return {"available": False, "reason": "The transcripts could not be downloaded or contain no text."}

    def extract(pair):
        call, doc = pair
        data = llm.ask_json(EXTRACT.format(label=call["label"], text=_doc_text(doc)),
                            tier="bulk", purpose="ledger-extract")
        return call, doc, (data.get("statements") or [])[:8]

    with ThreadPoolExecutor(max_workers=3) as ex:
        extracted = list(ex.map(extract, loaded))

    items, dropped = [], 0
    chunks_by_call = {call["label"]: retrieval.chunk(doc, call["label"]) for call, doc, _ in extracted}
    for call, doc, stmts in extracted:
        for s in stmts:
            page = docs.find_quote(doc, s.get("quote", ""), s.get("page"))
            if page is None:
                dropped += 1  # quote not found in the transcript: never shown
                continue
            later = [ch for lab, chs in chunks_by_call.items()
                     if _call_key(lab) > _call_key(call["label"]) for ch in chs]
            hits = retrieval.rank(f"{s.get('target', '')} {s.get('metric', '')}", later, k=2)
            items.append({"id": f"S{len(items) + 1}", "call": call["label"], "url": call["transcript"],
                          "page": page, "quote": docs.norm(s["quote"]), "speaker": s.get("speaker") or "Management",
                          "metric": s.get("metric") or "other", "target": s.get("target") or "",
                          "period": s.get("period") or "", "kind": s.get("kind") or "expectation",
                          "later": [{"call": h["doc"], "page": h["page"], "url": h["url"],
                                     "text": h["text"][:420]} for h in hits]})
    if items:
        block = "\n".join(
            f"{i['id']} | call: {i['call']} | target: {i['target']} | period: {i['period']} | "
            f"quote: \"{i['quote']}\""
            + "".join(f"\n    later call {x['call']} p{x['page']}: {x['text']}" for x in i["later"])
            for i in items)
        data = llm.ask_json(ASSESS.format(fin=_fin_block(ws), statements=block),
                            tier="reason", purpose="ledger-assess")
        verdicts = {a.get("id"): a for a in data.get("assessments", [])}
        for i in items:
            a = verdicts.get(i["id"], {})
            v = a.get("verdict")
            i["verdict"] = v if v in ("delivered", "partly", "missed", "too_early", "not_measurable") else "not_measurable"
            i["outcome"] = a.get("outcome") or "No assessment returned."
    out = {"available": True, "items": items, "score": score(items), "dropped_ungrounded": dropped,
           "calls_used": [c_["label"] for c_, _, _ in extracted],
           "financials": ws["source"]}
    util.cache_put("ledger", ck, out)
    return out


def score(items: list[dict]) -> dict:
    pts = {"delivered": 1.0, "partly": 0.5, "missed": 0.0}
    done = [i for i in items if i.get("verdict") in pts]
    kept = sum(pts[i["verdict"]] for i in done)
    return {"assessable": len(done), "kept": kept,
            "delivered": sum(1 for i in done if i["verdict"] == "delivered"),
            "partly": sum(1 for i in done if i["verdict"] == "partly"),
            "missed": sum(1 for i in done if i["verdict"] == "missed"),
            "open": sum(1 for i in items if i.get("verdict") == "too_early"),
            "pct": round(kept / len(done) * 100) if done else None}


# ----------------------------------------------------------------------------- business, case, ask
BUSINESS = """From the excerpts of this company's own annual report and earnings call below,
describe the business. Use ONLY these excerpts; if they do not say, leave it out.

Return JSON: {{"summary": "what the company does and how it earns, max 45 words",
 "segments": [{{"name": "...", "detail": "max 16 words", "share": "revenue share as written, or null"}}],
 "quotes": [{{"quote": "verbatim sentence supporting the summary, max 40 words", "ref": "E1"}}]}}

EXCERPTS:
{excerpts}
"""


def _corpus(symbol: str, n_calls: int = 4, with_ar: bool = True) -> list[dict]:
    c = screener.company(symbol)
    chunks = []
    for call, doc in _load(transcripts(c)[:n_calls]):
        chunks += retrieval.chunk(doc, f"Earnings call, {call['label']}")
    if with_ar and c["annual_reports"]:
        ar = c["annual_reports"][0]
        try:
            chunks += retrieval.chunk(docs.get(ar["url"], max_pages=AR_PAGES), f"Annual report {ar.get('year') or ''}".strip())
        except Exception:  # noqa: BLE001 - large or unreachable report: transcripts still answer
            pass
    for i, ch in enumerate(chunks, start=1):
        ch["id"] = f"E{i}"
    return chunks


def _excerpts(chunks: list[dict]) -> str:
    return "\n\n".join(f"[{c['id']}] {c['doc']}, page {c['page']}:\n{c['text']}" for c in chunks)


def _cite(c: dict) -> dict:
    return {"id": c["id"], "doc": c["doc"], "page": c["page"], "url": c["url"], "text": c["text"][:500]}


def business(symbol: str) -> dict:
    ck = util.key("business", symbol.upper())
    hit = util.cache_get("business", ck, ttl=30 * 86400)
    if hit:
        return hit
    corpus = _corpus(symbol, n_calls=1)
    top = retrieval.rank("business overview segments products revenue mix customers markets share of revenue",
                         corpus, k=8)
    if not top:
        return {"available": False, "reason": "No annual report or transcript text could be read."}
    data = llm.ask_json(BUSINESS.format(excerpts=_excerpts(top)), tier="bulk", purpose="business")
    by_id = {c["id"]: c for c in top}
    cites = []
    for qt in data.get("quotes") or []:
        src = by_id.get(qt.get("ref"))
        if src and docs.find_quote({"pages": [{"page": src["page"], "text": src["text"]}]}, qt.get("quote", "")):
            cites.append({**_cite(src), "quote": qt["quote"]})
    out = {"available": True, "summary": data.get("summary") or "", "segments": data.get("segments") or [],
           "cites": cites}
    util.cache_put("business", ck, out)
    return out


CASE = """Write a tight bull case and bear case for this company, for a professional investor.
Use ONLY the evidence listed. Every point must name the evidence ids it rests on (F = reported
financial fact, S = management statement with its outcome). No point without evidence, no
outside knowledge, no price targets. Three points each at most, max 24 words per point.

Return JSON: {{"bull": [{{"point": "...", "evidence": ["F2", "S4"]}}], "bear": [...]}}

EVIDENCE:
{evidence}
"""


def case(symbol: str) -> dict:
    ws = workspace(symbol)
    led = ledger(symbol) if llm.available() else {"available": False}
    facts = []
    for line in ws["trajectory"]["reading"] + ws["balance"]["reading"] + ws["cash"]["reading"]:
        facts.append({"id": f"F{len(facts) + 1}", "text": line, "kind": "fact"})
    ev = {f["id"]: f for f in facts}
    lines = [f"{f['id']}: {f['text']}" for f in facts]
    for i in (led.get("items") or []):
        ev[i["id"]] = {"id": i["id"], "kind": "statement", "text": i["target"], "quote": i["quote"],
                       "call": i["call"], "page": i["page"], "url": i["url"],
                       "verdict": i["verdict"], "outcome": i["outcome"]}
        lines.append(f"{i['id']}: management ({i['call']}) said: {i['target']} -> {i['verdict']}: {i['outcome']}")
    if not lines:
        return {"available": False, "reason": "Not enough evidence to argue either side."}
    ck = util.key("case", symbol.upper(), *lines)
    hit = util.cache_get("case", ck)
    if hit:
        return hit
    data = llm.ask_json(CASE.format(evidence="\n".join(lines)), tier="reason", purpose="case")

    def clean(points):
        out = []
        for p in points or []:
            ids = [e for e in (p.get("evidence") or []) if e in ev]
            if p.get("point") and ids:  # a point with no valid evidence is dropped
                out.append({"point": p["point"], "evidence": [ev[e] for e in ids]})
        return out[:3]

    out = {"available": True, "bull": clean(data.get("bull")), "bear": clean(data.get("bear"))}
    util.cache_put("case", ck, out)
    return out


ASK = """Answer the investor's question about this company using ONLY the excerpts and reported
financials below. Do not use outside knowledge. If they do not contain the answer, set "found"
to false and say what is missing.

Break the answer into short points (max 4, max 32 words each). Label each point:
 "management" = something management said (cite the excerpt),
 "reported"   = a reported or calculated figure from the financials (cite "FIN"),
 "reading"    = your own interpretation connecting the two (cite what it rests on).

Return JSON: {{"found": true/false, "points": [{{"kind": "...", "text": "...", "cites": ["E3", "FIN"]}}]}}

QUESTION: {question}

{fin}

EXCERPTS:
{excerpts}
"""


def ask(symbol: str, question: str) -> dict:
    ws = workspace(symbol)
    corpus = _corpus(symbol)
    top = retrieval.rank(question, corpus, k=8)
    data = llm.ask_json(ASK.format(question=question.strip()[:400], fin=_fin_block(ws),
                                   excerpts=_excerpts(top) or "(none retrieved)"),
                        tier="reason", purpose="ask")
    by_id = {c["id"]: _cite(c) for c in top}
    by_id["FIN"] = {"id": "FIN", "doc": ws["source"]["label"], "page": None, "url": ws["source"]["url"], "text": ""}
    points = []
    for p in data.get("points") or []:
        cites = [by_id[c] for c in (p.get("cites") or []) if c in by_id]
        kind = p.get("kind") if p.get("kind") in ("management", "reported", "reading") else "reading"
        if p.get("text") and (cites or not data.get("found", True)):
            points.append({"kind": kind, "text": p["text"], "cites": cites})
    return {"found": bool(data.get("found")) and bool(points), "points": points,
            "searched": sorted({c["doc"] for c in corpus})}
