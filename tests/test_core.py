"""Unit tests for the parts where a silent error would mislead an investor:
classification, alert arithmetic, results arithmetic, parsers and quote grounding."""
import json
from datetime import date, datetime
from pathlib import Path
import pytest
from finn import alerts, briefing, classify, docs, enrich, llm, research, results, retrieval, util
from finn.sources import bse, prices, screener

FIX = Path(__file__).parent / "fixtures"


# ---------------------------------------------------------------- classification
@pytest.mark.parametrize("title,tier,category", [
    ("Outcome of Board Meeting - Unaudited Financial Results for quarter ended Sep 30, 2026", "high", "results"),
    ("Board Meeting Intimation for considering financial results", "watch", "calendar"),
    ("Newspaper Publication of Financial Results", "routine", "admin"),
    ("Transcript of earnings call on financial results", "watch", "material"),
    ("Closure of Trading Window", "routine", "admin"),
    ("Appointment of Mr X as Chief Financial Officer", "high", "management"),
    ("Resignation of Managing Director & CEO", "high", "management"),
    ("Resignation of Independent Director", "watch", "management"),
    ("Appointment of Non-Executive Director", "watch", "management"),
    ("Resignation of Statutory Auditor", "high", "management"),
    ("Announcement under Regulation 30 (LODR)-Acquisition", "high", "mna"),
    ("Disclosures under Reg. 29(2) of SEBI (SAST) Regulations - acquisition of shares", "watch", "holding"),
    ("Award of order for supply of transformers", "watch", "orders"),
    ("Company bags major order from NHAI", "high", "orders"),
    ("Qualified Institutions Placement - opening of issue", "high", "capital"),
    ("Update on USFDA inspection", "high", "regulatory"),
    ("Receipt of GST demand order", "watch", "regulatory"),
    ("Refinement of policy terms", "watch", "other"),
    ("Intimation of Loss of Share Certificate", "routine", "admin"),
    ("Allotment of equity shares under ESOP scheme", "routine", "admin"),
])
def test_classify(title, tier, category):
    c = classify.classify({"title": title})
    assert (c["tier"], c["category"]) == (tier, category), c
    assert c["rule"]  # every decision carries its reason


def test_bse_result_category_wins_but_not_for_notices():
    assert classify.classify({"title": "Q2 numbers", "bse_category": "Result"})["category"] == "results"
    assert classify.classify({"title": "Closure of Trading Window", "bse_category": "Result"})["tier"] == "routine"


def test_lender_debt_issue_is_not_high():
    f = {"title": "Allotment of Non-Convertible Debentures"}
    assert classify.classify(f)["tier"] == "high"
    assert classify.classify(f, financial=True)["tier"] == "watch"


def test_order_materiality():
    base = classify.classify({"title": "Award of order"})
    big = classify.promote_order(base, 500, 10000)
    small = classify.promote_order(base, 50, 10000)
    assert big["tier"] == "high" and big["order_share_pct"] == 5.0
    assert small["tier"] == "watch" and small["order_share_pct"] == 0.5
    assert classify.promote_order(base, None, 10000) == base


@pytest.mark.parametrize("text,expected", [
    ("Board meeting on 20 November 2026 to consider results", date(2026, 11, 20)),
    ("scheduled on November 3, 2026", date(2026, 11, 3)),
    ("to be held on 05/02/2027", date(2027, 2, 5)),
    ("meeting on 14th Nov, 2026", date(2026, 11, 14)),
    ("no date here", None), ("on 31/02/2026", None),
])
def test_find_date(text, expected):
    assert classify.find_date(text) == expected


# ---------------------------------------------------------------- alerts
def _series(closes, vols):
    return [{"date": f"2026-01-{i + 1:02d}", "close": c, "volume": v} for i, (c, v) in enumerate(zip(closes, vols))]


def test_day_stats_definitions():
    rows = _series([100, 100, 100, 100, 105], [10, 20, 30, 40, 90])
    s = alerts.day_stats(rows, lookback=3)
    assert s[-1]["pct"] == 5.0
    assert s[-1]["avg_volume"] == 30 and s[-1]["vol_ratio"] == 3.0  # mean(20,30,40), day excluded
    assert s[0]["vol_ratio"] is None  # not enough history yet


def test_evaluate_thresholds_and_kinds():
    px = {"A": _series([100, 100, 100, 100, 105], [10, 20, 30, 40, 90]),
          "B": _series([100, 100, 100, 100, 101], [10, 10, 10, 10, 10]),
          "C": _series([100, 100, 100, 100, 96], [10, 10, 10, 10, 11])}
    ev = alerts.evaluate(px, {"price_pct": 3, "volume_multiple": 2, "lookback": 3}, "2026-01-05", "2026-01-05")
    assert {(e["symbol"], e["kind"]) for e in ev} == {("A", "both"), ("C", "price")}
    assert alerts.evaluate(px, {"price_pct": 6, "volume_multiple": 4, "lookback": 3}, "2026-01-01", "2026-01-31") == []


def test_explain_uses_market_hours():
    ev = [{"symbol": "A", "date": "2026-01-05"}, {"symbol": "B", "date": "2026-01-05"}, {"symbol": "C", "date": "2026-01-05"}]
    f = lambda sym, dt, tier="high", cat="results": {"id": sym, "symbol": sym, "dt": dt, "tier": tier,  # noqa: E731
                                                     "category": cat, "label": "x", "title": "t"}
    filings = [f("A", "2026-01-05T11:00"), f("B", "2026-01-05T17:00"), f("C", "2026-01-05T10:00", "routine", "admin")]
    out = alerts.explain(ev, filings)
    assert out[0]["explained_by"]["id"] == "A"
    assert out[1]["explained_by"] is None  # filed after the close
    assert out[2]["explained_by"] is None  # routine paperwork explains nothing


# ---------------------------------------------------------------- results
EXTRACT = {"basis": "consolidated", "unit": "lakh", "is_financial": False,
           "current": {"label": "Quarter ended 30 Sep 2026", "revenue": 250000, "other_income": 4000, "finance_costs": 11000,
                       "depreciation": 15000, "pbt_before_exceptional": 14000, "pbt": 12000, "pat": 9000},
           "previous": {"label": "Quarter ended 30 Jun 2026", "revenue": 240000, "other_income": 4000, "finance_costs": 11000,
                        "depreciation": 15000, "pbt_before_exceptional": 16000, "pbt": 16000, "pat": 12000},
           "year_ago": {"label": "Quarter ended 30 Sep 2025", "revenue": 200000, "other_income": 3000, "finance_costs": 10000,
                        "depreciation": 14000, "pbt_before_exceptional": 20000, "pbt": 20000, "pat": 15000}}


def test_results_units_ebitda_and_growth():
    t = results.from_extraction(EXTRACT)
    r = {x["metric"]: x for x in t["rows"]}
    assert r["Revenue"]["cur"] == 2500.0 and t["unit"] == "Rs crore"  # lakh -> crore
    assert r["EBITDA"]["cur"] == 360.0 and r["EBITDA"]["kind"] == "calculated"  # 140 + 110 + 150 - 40
    assert r["Revenue"]["yoy_pct"] == 25.0 and r["Revenue"]["qoq_pct"] == 4.2
    assert r["PAT"]["yoy_pct"] == -40.0
    assert t["ebitda_margin"]["current"] == 14.4 and t["ebitda_margin"]["year_ago"] == 20.5
    assert "narrowed" in t["observation"] and "despite higher revenue" in t["observation"]


def test_results_lender_has_no_ebitda():
    t = results.from_extraction({"unit": "crore", "is_financial": True,
                                 "current": {"revenue": 100, "pbt": 20, "pat": 15},
                                 "previous": {"revenue": 95, "pbt": 19, "pat": 14},
                                 "year_ago": {"revenue": 80, "pbt": 15, "pat": 11}})
    e = t["rows"][1]
    assert e["cur"] is None and "lender" in e["note"]


def test_results_rejects_bad_extractions():
    assert results.from_extraction({"unit": "parsecs", "current": {"revenue": 1, "pat": 1}}) is None
    assert results.from_extraction({"unit": "crore", "current": {"revenue": None, "pat": 1}}) is None
    bad = json.loads(json.dumps(EXTRACT)); bad["current"]["pat"] = 9_000_000  # column or unit mix-up
    assert results.from_extraction(bad) is None


def test_missing_metric_is_stated_not_invented():
    d = json.loads(json.dumps(EXTRACT)); d["current"]["depreciation"] = None
    row = results.from_extraction(d)["rows"][1]
    assert row["cur"] is None and row["qoq_pct"] is None and row["note"] == "Not available in the source"


def test_pct_change_edge_cases():
    assert util.pct_change(110, 100) == 10.0
    assert util.pct_change(50, -10) is None and util.pct_change(5, 0) is None and util.pct_change(None, 3) is None


@pytest.mark.parametrize("filed,label", [(date(2026, 11, 13), "Sep 2026"), (date(2026, 1, 20), "Dec 2025"),
                                         (date(2026, 5, 2), "Mar 2026"), (date(2026, 7, 31), "Jun 2026")])
def test_expected_quarter(filed, label):
    assert results.expected_quarter(filed) == label


def _company():
    c = screener.parse_company((FIX / "screener_demo.html").read_text(encoding="utf-8"), "https://www.screener.in/company/DEMOCEM/consolidated/")
    c["symbol"] = "DEMOCEM"
    return c


def test_screener_fallback_only_when_quarter_matches():
    c = _company()
    t = results.from_screener(c, date(2026, 11, 13))
    assert t["source"] == "screener" and t["rows"][0]["cur"] == 2530 and t["rows"][0]["yoy_pct"] == 10.5
    assert results.from_screener(c, date(2027, 2, 10)) is None  # table does not carry Dec 2026 yet


# ---------------------------------------------------------------- parsers
def test_screener_parser():
    c = _company()
    assert c["name"] == "Kaveri Cement Ltd" and c["bse"] == "599901" and c["nse"] == "DEMOCEM"
    assert c["basis"] == "consolidated"
    assert set(c["tables"]) == {"quarters", "pl", "bs", "cf", "ratios"}
    assert c["tables"]["pl"]["cols"][-1] == "TTM" and c["tables"]["pl"]["rows"]["Sales"][-2] == 9760
    assert c["tables"]["pl"]["rows"]["OPM %"][0] == 19
    assert c["ratios_top"]["Market Cap"] == 11628 and c["ratios_top"]["High / Low"] == [744, 521]
    assert [a["year"] for a in c["annual_reports"]] == [2026, 2025, 2024]
    assert c["annual_reports"][0]["label"] == "Financial Year 2026"
    assert c["concalls"][0]["label"] == "Nov 2026" and c["concalls"][0]["transcript"].endswith("call-Nov-2026.pdf")
    assert len(research.transcripts(c)) == 5


def test_bse_normalise():
    row = {"NEWSID": "abc", "NEWSSUB": "Reliance  Industries Ltd - 500325 - Outcome of Board Meeting", "HEADLINE": "Results",
           "NEWS_DT": "2026-10-17T19:42:11.53", "CATEGORYNAME": "Result", "SUBCATNAME": "Financial Results",
           "ATTACHMENTNAME": "x1.pdf"}
    f = bse.normalise(row, "RELIANCE", "Reliance Industries")
    assert f["dt"] == "2026-10-17T19:42" and f["pdf_url"].endswith("/AttachLive/x1.pdf") and "  " not in f["title"]
    assert bse.normalise({"NEWSSUB": "no date"}, "X", "X") is None
    assert bse.normalise({**row, "ATTACHMENTNAME": ""}, "X", "X")["pdf_url"] is None


def test_yahoo_chart_parse_drops_gaps():
    payload = {"chart": {"result": [{"timestamp": [1794200000, 1794286400, 1794372800],
                                     "indicators": {"quote": [{"close": [100.123, None, 102.5], "volume": [10, 20, 30]}]}}]}}
    rows = prices.parse_chart(payload)
    assert [r["close"] for r in rows] == [100.12, 102.5] and rows[0]["volume"] == 10
    assert prices.parse_chart({"chart": {"result": None}}) == []


@pytest.mark.parametrize("raw,val", [("1,23,456.7", 123456.7), ("12%", 12.0), ("(45)", -45.0), ("", None), ("n/a", None), ("-3.5", -3.5)])
def test_to_num(raw, val):
    assert util.to_num(raw) == val


# ---------------------------------------------------------------- grounding
DOC = {"kind": "pdf", "pages": [
    {"page": 1, "text": "Good afternoon and welcome to the Q2 earnings call."},
    {"page": 2, "text": "We expect revenue growth of 12 to 14 percent in FY27, with EBITDA margin of around 18 percent."}]}


def test_quote_must_exist_in_document():
    assert docs.find_quote(DOC, "We expect revenue growth of 12 to 14 percent in FY27") == 2
    assert docs.find_quote(DOC, "we expect  revenue growth of 12 to 14 percent in FY27, with EBITDA margin of around 18 percent") == 2
    assert docs.find_quote(DOC, "We expect revenue growth of 20 to 25 percent in FY27 and margins above 22 percent") is None
    assert docs.find_quote(DOC, "margins") is None  # too short to count as evidence


def test_person_must_be_named_in_filing():
    assert enrich.name_in_text("Mr. Anita Deshmukh", "the Board appointed Ms Anita R Deshmukh as CFO")
    assert not enrich.name_in_text("Rahul Mehta", "the Board appointed Ms Anita Deshmukh as CFO")


def test_summarise_falls_back_without_model_or_document():
    f = {"title": "Acquisition of stake", "headline": "Company to acquire 51% of X", "category": "mna", "pdf_url": None}
    s = enrich.summarise(f)
    assert s["what"] == "Company to acquire 51% of X" and s["why_source"] == "rule" and s["person"] is None


def test_llm_json_parsing():
    assert llm.parse_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert llm.parse_json('Here you go: {"a": [1, 2]} thanks') == {"a": [1, 2]}


def test_retrieval_ranks_relevant_chunk_first():
    chunks = retrieval.chunk(DOC, "Call")
    top = retrieval.rank("what margin does management expect", chunks, k=1)
    assert top and top[0]["page"] == 2
    assert retrieval.rank("zebra", chunks) == []


# ---------------------------------------------------------------- research numbers
def test_workspace_numbers(monkeypatch):
    monkeypatch.setattr(screener, "company", lambda s, ttl=0: _company())
    w = research.workspace("DEMOCEM")
    snap = {s["label"]: s for s in w["snapshot"]}
    assert snap["Revenue"]["value"] == 10180 and snap["Revenue"]["period"] == "TTM"
    assert w["trajectory"]["years"][-1] == "Mar 2026" and "TTM" not in w["trajectory"]["years"]
    assert w["trajectory"]["cagr"]["sales_3y"] == 9.9  # (9760/7350)^(1/3)-1
    assert w["balance"]["debt_equity"][-1] == 0.51  # 3900 / (190 + 7400)
    assert w["cash"]["cumulative"]["years"] == 5 and w["cash"]["conversion"][-1] == 62
    assert not w["financial"] and len(w["documents"]["transcripts"]) == 5


def test_cagr_guards():
    assert research.cagr([100, 121], 2) is None  # not enough years
    assert research.cagr([100, 110, 121], 2) == 10.0
    assert research.cagr([-5, 10, 20], 2) is None and research.cagr([100, None, None], 2) is None


def test_ledger_score():
    items = [{"verdict": v} for v in ("delivered", "partly", "missed", "missed", "too_early", "not_measurable")]
    s = research.score(items)
    assert (s["assessable"], s["kept"], s["pct"], s["open"]) == (4, 1.5, 38, 1)
    assert research.score([{"verdict": "too_early"}])["pct"] is None


# ---------------------------------------------------------------- briefing assembly
def _f(i, sym, cat, dt, tier="high", **kw):
    return {"id": str(i), "symbol": sym, "company": sym, "category": cat, "tier": tier, "dt": dt,
            "title": f"t{i}", "label": cat, "rule": "r", **kw}


def test_threads_group_same_event():
    fs = [_f(1, "A", "results", "2026-01-05T13:00", results={"x": 1}), _f(2, "A", "results", "2026-01-05T14:00"),
          _f(3, "A", "results", "2026-01-09T14:00"), _f(4, "B", "results", "2026-01-05T14:00"),
          _f(5, "A", "admin", "2026-01-05T15:00", "routine"), _f(6, "A", "admin", "2026-01-05T16:00", "routine")]
    out = briefing.thread(fs)
    lead = next(i for i in out if i["id"] == "1")
    assert [r["title"] for r in lead["related"]] == ["t2"]
    assert {i["id"] for i in out} == {"1", "3", "4", "5", "6"}  # later results and routine items stay separate


def test_thread_promotes_richer_filing_to_lead():
    out = briefing.thread([_f(1, "A", "mna", "2026-01-05T10:00"), _f(2, "A", "mna", "2026-01-05T12:00", why_source="filing")])
    assert len(out) == 1 and out[0]["id"] == "2" and out[0]["related"][0]["title"] == "t1"


def test_briefing_window_and_mute():
    snap = {"companies": [{"symbol": "A", "name": "Alpha"}], "prices": {"A": _series([100, 100, 100, 100, 105], [1, 1, 1, 1, 1])},
            "filings": [_f(1, "A", "results", "2026-01-05T11:00"), _f(2, "A", "mna", "2026-01-02T11:00"),
                        _f(3, "A", "calendar", "2026-01-05T09:00", "watch", headline="Board meeting on 12 January 2026")]}
    st = {"price_pct": 3, "volume_multiple": 2, "lookback": 3}
    b = briefing.build(snap, datetime(2026, 1, 4, 18), datetime(2026, 1, 5, 18), st, set())
    assert b["counts"]["high"] == 1 and b["counts"]["filings"] == 2
    assert b["moves"][0]["explained_by"]["id"] == "1" and b["upcoming"][0]["date"] == "2026-01-12"
    muted = briefing.build(snap, datetime(2026, 1, 4, 18), datetime(2026, 1, 5, 18), st, {"results"})
    assert muted["counts"]["high"] == 0 and muted["routine"][0]["muted"] is True


# ---------------------------------------------------------------- real PDF round trip
def test_pdf_text_pages_and_results_page_selection(tmp_path):
    pytest.importorskip("reportlab")
    from reportlab.pdfgen import canvas
    buf = tmp_path / "r.pdf"
    c = canvas.Canvas(str(buf))
    c.drawString(72, 720, "Covering letter to the exchange. Regulation 33 outcome of board meeting.")
    c.showPage()
    for i, line in enumerate(["Statement of consolidated financial results", "Revenue from operations 2,530 2,480 2,290",
                              "Finance costs 112 110 102", "Profit before tax 143 160 196"]):
        c.drawString(72, 720 - 18 * i, line)
    c.showPage()
    c.save()
    pages = docs.pdf_pages(buf.read_bytes())
    doc = {"kind": "pdf", "pages": pages, "chars": sum(len(p["text"]) for p in pages)}
    assert len(pages) == 2 and not docs.is_scanned(doc)
    text = results._relevant_text(doc)
    assert text.startswith("[page 2]") and "Covering letter" not in text  # only the P&L page is sent to the model
    assert docs.find_quote(doc, "Revenue from operations 2,530 2,480 2,290") == 2
    assert docs.pdf_pages(buf.read_bytes(), max_pages=1)[-1]["page"] == 1
