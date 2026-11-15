"""Builds the ILLUSTRATIVE demo dataset (data/demo/) and the Screener-shaped HTML test fixture.

Every company here is fictional and every number is invented. The app shows a banner whenever
this dataset is in use. It exists so the interface can be tried, and tested, without the network;
it runs through the same classify / results / alerts / research code as live data does.

    python scripts/make_demo.py
"""
from __future__ import annotations
import json
import random
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from finn import classify, research, results  # noqa: E402
from finn.sources import screener  # noqa: E402

ANCHOR = datetime(2026, 11, 13, 18, 30)
COMPANIES = [
    ("DEMOCEM", "Kaveri Cement", "Cement", False, 612.0),
    ("DEMOBANK", "Northgate Bank", "Banks", True, 1480.0),
    ("DEMOPHARM", "Sahyadri Labs", "Pharma", False, 2210.0),
    ("DEMOTECH", "Meridian Infosystems", "IT services", False, 3890.0),
    ("DEMOAUTO", "Vindhya Motors", "Autos", False, 945.0),
    ("DEMOFMCG", "Malabar Foods", "Consumer", False, 2675.0),
    ("DEMOINFRA", "Aravalli Engineering", "Engineering", False, 1320.0),
    ("DEMOPOWER", "Konkan Power", "Power", False, 284.0),
]
NAME = {s: n for s, n, *_ in COMPANIES}


def sessions(n: int, end: date) -> list[date]:
    out, d = [], end
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d -= timedelta(days=1)
    return out[::-1]


def prices() -> dict:
    rnd = random.Random(7)
    days = sessions(90, ANCHOR.date())
    shocks = {("DEMOCEM", "2026-11-13"): (6.2, 3.1), ("DEMOAUTO", "2026-11-13"): (-4.1, 2.4),
              ("DEMOPHARM", "2026-11-12"): (-2.2, 2.6), ("DEMOBANK", "2026-11-10"): (3.4, 1.9),
              ("DEMOTECH", "2026-11-09"): (-3.6, 2.2), ("DEMOPOWER", "2026-10-28"): (5.1, 3.4),
              ("DEMOFMCG", "2026-10-21"): (-3.2, 1.4)}
    out = {}
    for sym, _, _, _, last in COMPANIES:
        base_vol = rnd.randint(8, 60) * 100_000
        rets, vols = [], []
        for d in days:
            pct, mult = shocks.get((sym, d.isoformat()), (rnd.gauss(0.03, 1.05), rnd.uniform(0.7, 1.35)))
            rets.append(pct)
            vols.append(int(base_vol * mult))
        closes = [last]
        for r in reversed(rets[1:]):
            closes.append(closes[-1] / (1 + r / 100))
        closes.reverse()
        out[sym] = [{"date": d.isoformat(), "close": round(c, 2), "volume": v}
                    for d, c, v in zip(days, closes, vols)]
    return out


# ---- Kaveri Cement financials, used for both the Screener-shaped fixture and the results card
FY = [f"Mar {y}" for y in range(2017, 2027)]
SALES = [4100, 4520, 5010, 5230, 5080, 6240, 7350, 8120, 8890, 9760]
OPM = [19, 18, 17, 20, 22, 18, 15, 16, 17, 16]
INTEREST = [180, 190, 205, 210, 200, 230, 290, 340, 380, 420]
QCOLS = ["Sep 2023", "Dec 2023", "Mar 2024", "Jun 2024", "Sep 2024", "Dec 2024", "Mar 2025",
         "Jun 2025", "Sep 2025", "Dec 2025", "Mar 2026", "Jun 2026", "Sep 2026"]
QSALES = [1880, 1990, 2310, 2060, 2090, 2200, 2540, 2250, 2290, 2410, 2760, 2480, 2530]
QOPM = [15.8, 16.2, 16.9, 16.6, 17.0, 17.2, 17.4, 17.6, 17.5, 16.8, 16.2, 15.4, 14.6]


def pl_rows(sales, opm, interest):
    op = [round(s * m / 100) for s, m in zip(sales, opm)]
    oi = [round(s * 0.015) for s in sales]
    dep = [round(s * 0.06) for s in sales]
    pbt = [o + i - n - d for o, i, n, d in zip(op, oi, interest, dep)]
    npf = [round(p * 0.75) for p in pbt]
    return op, oi, dep, pbt, npf


def table(sec_id: str, cols: list[str], rows: dict) -> str:
    head = "".join(f"<th>{c}</th>" for c in cols)
    body = "".join(
        f'<tr><td class="text">{label}&nbsp;<span class="blue-icon">+</span></td>'
        + "".join(f"<td>{'' if v is None else f'{v:,}'}{'%' if label.endswith('%') and v is not None else ''}</td>" for v in vals)
        + "</tr>" for label, vals in rows.items())
    return (f'<section id="{sec_id}" class="card card-large"><div class="responsive-holder">'
            f'<table class="data-table"><thead><tr><th class="text"></th>{head}</tr></thead>'
            f"<tbody>{body}</tbody></table></div></section>")


def screener_html() -> str:
    op, oi, dep, pbt, npf = pl_rows(SALES, OPM, INTEREST)
    ttm_s, ttm_op = sum(QSALES[-4:]), round(sum(s * m / 100 for s, m in zip(QSALES[-4:], QOPM[-4:])))
    ttm_pbt = ttm_op + round(ttm_s * 0.015) - 430 - round(ttm_s * 0.06)
    pl = table("profit-loss", FY + ["TTM"], {
        "Sales": SALES + [ttm_s], "Expenses": [s - o for s, o in zip(SALES, op)] + [ttm_s - ttm_op],
        "Operating Profit": op + [ttm_op], "OPM %": OPM + [round(ttm_op / ttm_s * 100)],
        "Other Income": oi + [round(ttm_s * 0.015)], "Interest": INTEREST + [430],
        "Depreciation": dep + [round(ttm_s * 0.06)], "Profit before tax": pbt + [ttm_pbt],
        "Tax %": [25] * 11, "Net Profit": npf + [round(ttm_pbt * 0.75)]})
    qop = [round(s * m / 100) for s, m in zip(QSALES, QOPM)]
    qint = [78, 80, 84, 86, 88, 92, 95, 98, 102, 105, 108, 110, 112]
    qpbt = [o + round(s * 0.015) - i - round(s * 0.06) for o, s, i in zip(qop, QSALES, qint)]
    quarters = table("quarters", QCOLS, {
        "Sales": QSALES, "Expenses": [s - o for s, o in zip(QSALES, qop)], "Operating Profit": qop,
        "OPM %": [round(m) for m in QOPM], "Other Income": [round(s * 0.015) for s in QSALES],
        "Interest": qint, "Depreciation": [round(s * 0.06) for s in QSALES],
        "Profit before tax": qpbt, "Tax %": [25] * 13, "Net Profit": [round(p * 0.75) for p in qpbt]})
    reserves = [2900, 3260, 3640, 4080, 4560, 5040, 5490, 6010, 6650, 7400]
    debt = [1500, 1560, 1640, 1700, 1620, 1980, 2650, 3180, 3560, 3900]
    bs = table("balance-sheet", FY, {
        "Equity Capital": [190] * 10, "Reserves": reserves, "Borrowings": debt,
        "Other Liabilities": [1100 + 90 * i for i in range(10)],
        "Total Liabilities": [190 + r + d + 1100 + 90 * i for i, (r, d) in enumerate(zip(reserves, debt))]})
    conv = [0.98, 1.02, 0.95, 1.05, 1.1, 0.9, 0.78, 0.72, 0.66, 0.62]
    cfo = [round(n * c) for n, c in zip(npf, conv)]
    cf = table("cash-flow", FY, {
        "Cash from Operating Activity": cfo, "Cash from Investing Activity": [-round(c * 1.1) for c in cfo],
        "Cash from Financing Activity": [round(c * 0.15) for c in cfo], "Net Cash Flow": [round(c * 0.05) for c in cfo]})
    ratios = table("ratios", FY, {
        "Debtor Days": [28, 27, 29, 30, 31, 33, 35, 37, 39, 41],
        "Inventory Days": [55, 54, 56, 58, 57, 59, 60, 61, 62, 63],
        "Days Payable": [70, 71, 70, 69, 70, 69, 68, 67, 67, 66],
        "Cash Conversion Cycle": [13, 10, 15, 19, 18, 23, 27, 31, 34, 38],
        "ROCE %": [17, 17, 16, 18, 19, 17, 14, 13, 13, 12]})
    ars = "".join(f'<li><a href="https://example.invalid/demo/annual-report-{y}.pdf">Financial Year {y}'
                  f'<div class="ink-600 smaller">from bse</div></a></li>' for y in (2026, 2025, 2024))
    calls = "".join(
        f'<li class="flex flex-gap-8"><div class="ink-600 font-size-15">{lab}</div>'
        f'<a class="concall-link" href="https://example.invalid/demo/call-{lab.replace(" ", "-")}.pdf">Transcript</a>'
        f'<a class="concall-link" href="https://example.invalid/demo/ppt-{lab.replace(" ", "-")}.pdf">PPT</a></li>'
        for lab in ("Nov 2026", "Aug 2026", "May 2026", "Feb 2026", "Nov 2025"))
    return f"""<!doctype html><html><body>
<!-- ILLUSTRATIVE FIXTURE. Fictional company, invented numbers, laid out like a Screener.in
     company page so the parser can be tested offline. Not real data. -->
<div class="flex-row"><h1 class="margin-0">Kaveri Cement Ltd</h1></div>
<div class="company-links"><a href="https://www.bseindia.com/stock-share-price/x/y/599901/"><span class="ink-700 upper">BSE: 599901</span></a>
<a href="https://www.nseindia.com/get-quotes/equity?symbol=DEMOCEM"><span class="ink-700 upper">NSE : DEMOCEM</span></a></div>
<div class="company-profile"><div class="sub about"><p>Illustrative company used for testing.</p></div></div>
<ul id="top-ratios">
<li class="flex flex-space-between"><span class="name">Market Cap</span><span class="nowrap value">₹ <span class="number">11,628</span> Cr.</span></li>
<li class="flex flex-space-between"><span class="name">Current Price</span><span class="nowrap value">₹ <span class="number">612</span></span></li>
<li class="flex flex-space-between"><span class="name">High / Low</span><span class="nowrap value">₹ <span class="number">744</span> / <span class="number">521</span></span></li>
<li class="flex flex-space-between"><span class="name">Stock P/E</span><span class="nowrap value"><span class="number">19.4</span></span></li>
</ul>
{quarters}{pl}{bs}{cf}{ratios}
<section id="documents" class="card card-large"><div class="flex-row flex-gap-32">
<div class="documents annual-reports flex-column"><h3>Annual reports</h3><div class="show-more-box"><ul class="list-links">{ars}</ul></div></div>
<div class="documents concalls flex-column"><h3>Concalls</h3><div class="show-more-box"><ul class="list-links">{calls}</ul></div></div>
</div></section></body></html>"""


def filing(sym, when, title, cat="Company Update", sub="", headline="", **extra) -> dict:
    f = {"id": f"demo-{sym}-{when}", "symbol": sym, "company": NAME[sym], "exchange": "BSE",
         "dt": when, "title": title, "headline": headline or title, "bse_category": cat,
         "bse_subcategory": sub, "pdf_url": None, "pdf_url_alt": None}
    fin = next(c[3] for c in COMPANIES if c[0] == sym)
    f.update(classify.classify(f, financial=fin))
    f.update(extra)
    return f


def filings() -> list[dict]:
    q = lambda i: {"revenue": QSALES[i], "other_income": round(QSALES[i] * 0.015),  # noqa: E731
                   "finance_costs": [78, 80, 84, 86, 88, 92, 95, 98, 102, 105, 108, 110, 112][i],
                   "depreciation": round(QSALES[i] * 0.06)}
    def col(i, label):
        c = q(i)
        op = round(QSALES[i] * QOPM[i] / 100)
        pbt = op + c["other_income"] - c["finance_costs"] - c["depreciation"]
        return {**c, "label": label, "pbt_before_exceptional": pbt, "pbt": pbt, "pat": round(pbt * 0.75)}
    cem = results.from_extraction({"basis": "consolidated", "unit": "crore", "is_financial": False,
                                   "current": col(-1, "Quarter ended 30 Sep 2026"),
                                   "previous": col(-2, "Quarter ended 30 Jun 2026"),
                                   "year_ago": col(-5, "Quarter ended 30 Sep 2025")})
    bank = results.from_extraction({"basis": "standalone", "unit": "crore", "is_financial": True,
        "current": {"label": "Quarter ended 30 Sep 2026", "revenue": 6420, "pbt": 1310, "pat": 982},
        "previous": {"label": "Quarter ended 30 Jun 2026", "revenue": 6190, "pbt": 1248, "pat": 936},
        "year_ago": {"label": "Quarter ended 30 Sep 2025", "revenue": 5610, "pbt": 1105, "pat": 829}}, True)
    order = filing("DEMOINFRA", "2026-11-13T10:05", "Award of order for 400 kV transmission line package",
                   what="Won a 400 kV transmission line package worth Rs 1,850 crore, to be executed over 30 months.",
                   why="The order equals 11.6% of trailing revenue and extends the order book into FY29.",
                   why_source="filing", amount_cr=1850.0)
    order.update(classify.promote_order(order, 1850.0, 15950.0))
    F = filing
    return [
        F("DEMOCEM", "2026-11-13T13:40", "Outcome of Board Meeting: Unaudited Financial Results for the quarter ended September 30, 2026",
          "Result", "Financial Results", results=cem, what=cem["observation"], why=None, why_source="figures"),
        F("DEMOCEM", "2026-11-13T14:05", "Press Release on Financial Results for Q2 FY27", "Result"),
        F("DEMOCEM", "2026-11-13T14:20", "Investor Presentation for Q2 FY27"),
        F("DEMOBANK", "2026-11-13T12:10", "Appointment of Chief Financial Officer",
          what="The board appointed Anita Deshmukh as Chief Financial Officer from 1 December 2026, succeeding R. Venkataraman, who retires on 30 November.",
          why="A planned handover at retirement, with an internal successor from treasury, points to continuity rather than a change of course.",
          why_source="filing",
          person={"name": "Anita Deshmukh", "role": "Chief Financial Officer", "change": "appointed",
                  "effective": "1 December 2026", "replaces": "R. Venkataraman",
                  "background": "Chartered accountant with 24 years in banking. Head of treasury at the bank since 2021; earlier led balance sheet management and investor relations.",
                  "prior_roles": ["Head of Treasury, Northgate Bank", "Head of Investor Relations, Northgate Bank"]}),
        order,
        F("DEMOTECH", "2026-11-13T09:20", "Board Meeting Intimation for considering interim dividend",
          headline="Meeting of the Board of Directors is scheduled on 20 November 2026 to consider an interim dividend."),
        F("DEMOFMCG", "2026-11-13T11:30", "Intimation of Record Date for Interim Dividend"),
        F("DEMOPOWER", "2026-11-13T14:15", "Receipt of GST demand order", headline="GST demand order of Rs 3.2 crore received; the company will appeal."),
        F("DEMOAUTO", "2026-11-13T17:05", "Monthly business update for October 2026"),
        F("DEMOFMCG", "2026-11-13T13:00", "Credit Rating reaffirmed"),
        F("DEMOCEM", "2026-11-13T10:30", "Closure of Trading Window"),
        F("DEMOBANK", "2026-11-13T09:05", "Newspaper Publication of Financial Results"),
        F("DEMOPHARM", "2026-11-13T09:40", "Intimation of Loss of Share Certificate"),
        F("DEMOPHARM", "2026-11-13T15:10", "Schedule of Analyst / Institutional Investor Meet - Intimation"),
        F("DEMOTECH", "2026-11-13T12:45", "Allotment of equity shares under Employee Stock Option Scheme"),
        F("DEMOAUTO", "2026-11-13T11:00", "Certificate under Regulation 74(5) of SEBI (DP) Regulations"),
        F("DEMOFMCG", "2026-11-13T16:40", "Audio recording of earnings call"),
        F("DEMOINFRA", "2026-11-13T15:55", "Intimation of Loss of Share Certificate"),
        F("DEMOPOWER", "2026-11-13T10:50", "Postal Ballot - Scrutinizer's Report"),
        F("DEMOBANK", "2026-11-13T16:30", "Allotment of equity shares under ESOP"),
        F("DEMOTECH", "2026-11-13T17:20", "Newspaper Advertisement regarding record date"),
        F("DEMOINFRA", "2026-11-13T09:30", "Closure of Trading Window"),
        F("DEMOAUTO", "2026-11-13T14:40", "Statement of Investor Complaints"),
        F("DEMOPHARM", "2026-11-12T11:10", "Update on USFDA inspection at the Baddi facility",
          what="The USFDA closed its inspection of the Baddi formulations plant with four Form 483 observations, none relating to data integrity.",
          why="Baddi supplies US generics; observations must be resolved before pending product approvals from the site can proceed.",
          why_source="filing"),
        F("DEMOPHARM", "2026-11-12T10:00", "Closure of Trading Window"),
        F("DEMOAUTO", "2026-11-12T12:30", "Disclosures under Reg. 29(2) of SEBI (SAST) Regulations"),
        F("DEMOBANK", "2026-11-10T11:00", "Audited Financial Results for the quarter and half year ended September 30, 2026",
          "Result", "Financial Results", results=bank, what=bank["observation"], why=None, why_source="figures"),
        F("DEMOBANK", "2026-11-11T19:00", "Transcript of Earnings Call for Q2 FY27"),
        F("DEMOTECH", "2026-11-09T08:45", "Acquisition of 100% stake in a data engineering firm",
          what="Agreed to buy all of a Pune data engineering firm for Rs 640 crore in cash, closing expected by January 2027.",
          why="The price is about 5% of net worth and is paid from cash on hand, so no dilution; the test is whether it lifts growth.",
          why_source="filing", amount_cr=640.0),
        F("DEMOPOWER", "2026-11-06T13:20", "Commissioning of 300 MW solar capacity",
          what="Commissioned 300 MW of solar capacity in Rajasthan, taking operating renewable capacity to 2.1 GW.",
          why="New capacity starts contributing to revenue from this quarter under a 25 year purchase agreement.",
          why_source="filing"),
        F("DEMOFMCG", "2026-11-05T15:00", "Appointment of Independent Director"),
        F("DEMOAUTO", "2026-10-30T16:10", "Unaudited Financial Results for the quarter ended September 30, 2026", "Result",
          what="Results filed. Figures have not been extracted for this filing."),
        F("DEMOINFRA", "2026-10-28T11:00", "Investor Presentation"),
    ]


def demo_research() -> dict:
    html = screener_html()
    (ROOT / "tests" / "fixtures" / "screener_demo.html").write_text(html, encoding="utf-8")
    comp = screener.parse_company(html, "https://www.screener.in/company/DEMOCEM/consolidated/")
    comp["symbol"] = "DEMOCEM"
    real = screener.company
    screener.company = lambda s, ttl=0: comp  # demo only: route the workspace builder at the fixture
    try:
        ws = research.workspace("DEMOCEM")
    finally:
        screener.company = real
    ws["source"] = {"label": "Illustrative financials, consolidated", "url": None}
    ws["llm"] = True
    for d in ws["documents"]["annual_reports"] + ws["documents"]["transcripts"]:
        d["url"] = None

    def S(i, call, page, quote, speaker, metric, target, period, verdict, outcome, later=None):
        return {"id": f"S{i}", "call": call, "url": None, "page": page, "quote": quote, "speaker": speaker,
                "metric": metric, "target": target, "period": period, "kind": "guidance",
                "verdict": verdict, "outcome": outcome, "later": later or []}
    items = [
        S(1, "Nov 2025", 6, "We are confident that revenue for the full year will cross nine thousand five hundred crores.",
          "Managing Director", "revenue", "FY26 revenue above Rs 9,500 crore", "FY26", "delivered",
          "FY26 revenue was Rs 9,760 crore, up 9.8% from Rs 8,890 crore."),
        S(2, "Nov 2025", 9, "EBITDA margin should be back at eighteen percent by the fourth quarter as fuel costs ease.",
          "Chief Financial Officer", "margin", "Operating margin back to 18% by Q4 FY26", "Q4 FY26", "missed",
          "Operating margin for the March 2026 quarter was 16.2%, down from 17.5% when the statement was made."),
        S(3, "Feb 2026", 4, "Line 3 at Kalaburagi will be commissioned by the end of March, within the capex of twelve hundred crores.",
          "Managing Director", "capacity", "Line 3 commissioned by March 2026, capex Rs 1,200 crore", "Q4 FY26", "partly",
          "On the August 2026 call management moved commissioning to December 2026 and capex to Rs 1,340 crore.",
          [{"call": "Aug 2026", "page": 5, "url": None,
            "text": "On Line 3, the revised schedule is commissioning by December. The overall outlay will be about thirteen hundred and forty crores on account of the changes to the preheater."}]),
        S(4, "May 2026", 7, "For FY27 we are guiding for volume growth of ten to twelve percent.",
          "Managing Director", "volume", "FY27 volume growth of 10 to 12%", "FY27", "too_early",
          "FY27 is not complete. First-half revenue is up 10.4% on the same half last year."),
        S(5, "Aug 2026", 8, "Margins have bottomed out in the first quarter and you will see a sequential improvement in Q2.",
          "Chief Financial Officer", "margin", "Operating margin to improve in Q2 FY27 over Q1", "Q2 FY27", "missed",
          "Operating margin fell to 14.6% in the September 2026 quarter from 15.4% in June 2026."),
        S(6, "Aug 2026", 11, "We have taken a price increase of fifteen rupees a bag across the southern markets in July.",
          "Head of Marketing", "other", "Price increase of Rs 15 a bag in southern markets", "Q2 FY27", "not_measurable",
          "Realisation per bag is not in the reported financials supplied. A disclosed realisation figure would confirm it."),
        S(7, "Nov 2026", 5, "Net debt will peak this year and we expect to bring it down from FY28 as Line 3 starts generating cash.",
          "Chief Financial Officer", "other", "Net debt to peak in FY27 and fall from FY28", "FY28", "too_early",
          "Borrowings stood at Rs 3,900 crore at March 2026, up from Rs 3,560 crore. The stated period has not begun."),
    ]
    ledger = {"available": True, "items": items, "score": research.score(items), "dropped_ungrounded": 1,
              "calls_used": ["Nov 2026", "Aug 2026", "May 2026", "Feb 2026", "Nov 2025"],
              "financials": ws["source"]}
    business = {"available": True,
                "summary": "Makes and sells grey cement and clinker in southern and western India from four integrated plants, with a smaller ready-mix concrete business.",
                "segments": [{"name": "Cement", "detail": "Trade and institutional sales across five states", "share": "91%"},
                             {"name": "Ready-mix concrete", "detail": "Thirty-eight plants in six cities", "share": "9%"}],
                "cites": [{"id": "E3", "doc": "Annual report 2026", "page": 42, "url": None,
                           "quote": "Cement accounted for 91% of consolidated revenue, with ready-mix concrete contributing the balance.",
                           "text": ""}]}
    facts = ws["trajectory"]["reading"] + ws["balance"]["reading"] + ws["cash"]["reading"]
    F = lambda i: {"id": f"F{i + 1}", "kind": "fact", "text": facts[i]}  # noqa: E731
    St = lambda n: {"id": items[n]["id"], "kind": "statement", "text": items[n]["target"],  # noqa: E731
                    "quote": items[n]["quote"], "call": items[n]["call"], "page": items[n]["page"],
                    "url": None, "verdict": items[n]["verdict"], "outcome": items[n]["outcome"]}
    case = {"available": True,
            "bull": [{"point": "Revenue targets are being met: FY26 crossed the guided level and first-half FY27 is on pace.",
                      "evidence": [St(0), St(3)]},
                     {"point": "Line 3 adds capacity from December, which supports the volume guidance.", "evidence": [St(2)]}],
            "bear": [{"point": "Management has called a margin recovery twice and missed both times.", "evidence": [St(1), St(4)]},
                     {"point": "Less of each rupee of profit is arriving as cash while debt keeps rising.",
                      "evidence": [F(len(facts) - 1), F(len(ws["trajectory"]["reading"]))]},
                     {"point": "Line 3 is nine months late and 12% over budget.", "evidence": [St(2)]}]}
    return {"workspace": ws, "ledger": ledger, "business": business, "case": case}


def main() -> None:
    out = ROOT / "data" / "demo"
    out.mkdir(parents=True, exist_ok=True)
    px = prices()
    snap = {"mode": "demo", "generated_at": ANCHOR.isoformat(timespec="minutes"),
            "market_date": ANCHOR.date().isoformat(), "days": 30,
            "companies": [{"symbol": s, "name": n, "sector": sec, "financial": fin}
                          for s, n, sec, fin, _ in COMPANIES],
            "prices": px, "filings": sorted(filings(), key=lambda f: f["dt"], reverse=True),
            "research_suggestions": ["DEMOCEM"], "status": None}
    (out / "snapshot.json").write_text(json.dumps(snap, indent=1), encoding="utf-8")
    (out / "research_DEMOCEM.json").write_text(json.dumps(demo_research(), indent=1), encoding="utf-8")
    print(f"demo: {len(snap['filings'])} filings, {len(px)} price series")


if __name__ == "__main__":
    main()
