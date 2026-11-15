"""End-to-end run of the live code paths with the network and the model replaced by fakes.

This does not prove the real sources still answer the way they did (python -m finn.doctor does
that); it proves that, given responses of the documented shape, refresh and research run from
fetch to finished output, and that ungrounded model output is discarded on the way.
"""
import io
from datetime import datetime, timedelta
from pathlib import Path
import pytest
from finn import config, llm, refresh, research, util

pytest.importorskip("reportlab")
FIX = Path(__file__).parent / "fixtures"
TODAY = datetime.now()
GOOD = "We are confident that revenue for the full year will cross nine thousand five hundred crores."
FAKE = "We guarantee that profit will triple next year without any doubt whatsoever in any scenario."


def pdf(pages: list[list[str]]) -> bytes:
    from reportlab.pdfgen import canvas
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    for lines in pages:
        for i, line in enumerate(lines):
            c.drawString(40, 780 - 16 * i, line)
        c.showPage()
    c.save()
    return buf.getvalue()


class Resp:
    def __init__(self, *, json=None, text="", content=b""):
        self._json, self.text, self.content, self.status_code = json, text, content, 200

    def json(self):
        return self._json


@pytest.fixture()
def world(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "CACHE", tmp_path / "cache")
    monkeypatch.setattr(config, "LEDGER", tmp_path / "ledger.jsonl")
    monkeypatch.setattr(config, "GEMINI_KEY", "test-key")
    monkeypatch.setattr(config, "PORTFOLIO", [{"symbol": "DEMOCEM", "name": "Kaveri Cement", "sector": "Cement", "bse": "599901"}])
    html = (FIX / "screener_demo.html").read_text(encoding="utf-8")
    ts = int((TODAY - timedelta(days=40)).timestamp())
    chart = {"chart": {"result": [{"timestamp": [ts + 86400 * i for i in range(40)],
                                   "indicators": {"quote": [{"close": [100 + i for i in range(40)], "volume": [1000] * 39 + [5000]}]}}]}}
    stamp = (TODAY - timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M:%S")
    ann = {"Table": [
        {"NEWSID": "n1", "NEWSSUB": "Outcome of Board Meeting - Unaudited Financial Results", "HEADLINE": "Results",
         "NEWS_DT": stamp, "CATEGORYNAME": "Result", "SUBCATNAME": "Financial Results", "ATTACHMENTNAME": "res.pdf"},
        {"NEWSID": "n2", "NEWSSUB": "Appointment of Chief Financial Officer", "HEADLINE": "Change in KMP",
         "NEWS_DT": stamp, "CATEGORYNAME": "Company Update", "ATTACHMENTNAME": "cfo.pdf"},
        {"NEWSID": "n3", "NEWSSUB": "Closure of Trading Window", "NEWS_DT": stamp, "CATEGORYNAME": "Company Update", "ATTACHMENTNAME": ""},
    ], "Table1": [{"ROWCNT": 3}]}
    transcript = pdf([["Kaveri Cement earnings call transcript. Moderator: welcome everyone to the call today."] * 30,
                      ["Managing Director: " + GOOD[:GOOD.index("the full")], GOOD[GOOD.index("the full"):], "Analyst: thank you, and what about fuel costs going forward?"] * 12])

    def fake_get(url, headers=None, params=None, timeout=25, tries=3):
        if "finance.yahoo.com" in url:
            return Resp(json=chart)
        if "AnnSubCategoryGetData" in url:
            return Resp(json=ann)
        if "screener.in/company" in url:
            return Resp(text=html)
        if url.endswith("res.pdf"):
            return Resp(content=pdf([["Statement of consolidated financial results", "Revenue from operations 2530 2480 2290",
                                      "Profit before tax 143 160 196"]]))
        if url.endswith("cfo.pdf"):
            return Resp(content=pdf([["The Board appointed Ms Anita Deshmukh as Chief Financial Officer.",
                                      "Brief profile: chartered accountant with 24 years in banking."]]))
        if "/call-" in url:
            return Resp(content=transcript)
        raise RuntimeError(f"404 from {url}")  # annual report and anything else: unreachable

    calls = []

    def fake_llm(prompt, *, tier="bulk", purpose="", system="", pdf=None, max_out=8192):
        calls.append((purpose, tier))
        if purpose == "results":
            assert "[page 1]" in prompt and "Revenue from operations 2530" in prompt
            col = lambda r, p: {"label": "Q", "revenue": r, "other_income": 38, "finance_costs": 112,  # noqa: E731
                                "depreciation": 152, "pbt_before_exceptional": p, "pbt": p, "pat": round(p * .75)}
            return {"basis": "consolidated", "unit": "crore", "is_financial": False,
                    "current": col(2530, 143), "previous": col(2480, 160), "year_ago": col(2290, 196)}
        if purpose == "summary":
            return {"what": "Anita Deshmukh appointed CFO.", "why": "Planned succession.", "amount_cr": None,
                    "person": {"name": "Anita Deshmukh", "role": "CFO", "change": "appointed", "background": "24 years in banking."}}
        if purpose == "ledger-extract":
            return {"statements": [{"quote": GOOD, "page": 2, "speaker": "MD", "metric": "revenue",
                                    "target": "FY26 revenue above Rs 9,500 crore", "period": "FY26", "kind": "guidance"},
                                   {"quote": FAKE, "page": 2, "speaker": "MD", "metric": "profit",
                                    "target": "Profit to triple", "period": "FY27", "kind": "guidance"}]}
        if purpose == "ledger-assess":
            assert "REPORTED FINANCIALS" in prompt and "Mar 2026 | 9760" in prompt and FAKE not in prompt
            ids = [ln.split(" |")[0] for ln in prompt.split("STATEMENTS:")[1].splitlines() if ln.startswith("S")]
            return {"assessments": [{"id": i, "verdict": "delivered", "outcome": "FY26 revenue was 9,760."} for i in ids]}
        if purpose == "case":
            return {"bull": [{"point": "Guidance met.", "evidence": ["S1"]}, {"point": "Made up.", "evidence": ["Z9"]}],
                    "bear": [{"point": "Cash conversion is weak.", "evidence": ["F1"]}]}
        if purpose == "business":
            return {"summary": "Makes cement.", "segments": [], "quotes": [{"quote": "this sentence is not in any excerpt at all", "ref": "E1"}]}
        if purpose == "ask":
            import re
            first = re.search(r"\[(E\d+)\]", prompt).group(1)
            return {"found": True, "points": [{"kind": "management", "text": "Targets Rs 9,500 crore.", "cites": [first, "E999"]},
                                              {"kind": "reported", "text": "No support.", "cites": []}]}
        raise AssertionError(purpose)

    monkeypatch.setattr(util, "http_get", fake_get)
    monkeypatch.setattr(llm, "ask_json", fake_llm)
    return calls


def test_refresh_end_to_end(world):
    snap = refresh.run(days=5, log=lambda *_: None)
    assert snap["mode"] == "live" and snap["status"]["filings"]["failed"] == {} and len(snap["prices"]["DEMOCEM"]) == 40
    f = {x["id"]: x for x in snap["filings"]}
    assert f["n1"]["tier"] == "high" and f["n1"]["results"]["source"] == "filing"
    assert f["n1"]["results"]["rows"][0]["yoy_pct"] == 10.5 and f["n1"]["results"]["rows"][1]["cur"] == 369.0
    assert f["n2"]["person"]["name"] == "Anita Deshmukh" and f["n2"]["why_source"] == "filing"
    assert f["n3"]["tier"] == "routine" and "what" not in f["n3"]  # routine filings cost nothing
    assert sorted(p for p, _ in world) == ["results", "summary"] and all(t == "bulk" for _, t in world)


def test_refresh_without_model_degrades_honestly(world, monkeypatch):
    monkeypatch.setattr(config, "GEMINI_KEY", "")
    snap = refresh.run(days=5, log=lambda *_: None)
    f = {x["id"]: x for x in snap["filings"]}
    assert world == []  # no model calls at all
    assert f["n2"]["why_source"] == "rule" and f["n2"].get("person") is None
    # Screener's table does not yet carry this quarter relative to today's date, so no figures are shown
    assert "results" not in f["n1"] or f["n1"]["results"]["source"] == "screener"


def test_ledger_drops_ungrounded_quotes_and_routes_models(world):
    led = research.ledger("DEMOCEM")
    assert led["available"] and led["dropped_ungrounded"] == 5  # the invented quote, once per transcript
    assert len(led["items"]) == 5 and all(i["quote"] == GOOD and i["page"] == 2 for i in led["items"])
    assert led["score"]["delivered"] == 5
    tiers = dict(world)
    assert tiers["ledger-extract"] == "bulk" and tiers["ledger-assess"] == "reason"
    n = len(world)
    assert research.ledger("DEMOCEM") == led and len(world) == n  # second call is served from cache


def test_case_business_ask_validate_evidence(world):
    c = research.case("DEMOCEM")
    assert [p["point"] for p in c["bull"]] == ["Guidance met."]  # the point citing unknown evidence is gone
    assert c["bear"][0]["evidence"][0]["kind"] == "fact"
    b = research.business("DEMOCEM")
    assert b["summary"] == "Makes cement." and b["cites"] == []  # quote not found in the excerpt
    a = research.ask("DEMOCEM", "What revenue does management expect?")
    assert a["found"] and len(a["points"]) == 1 and len(a["points"][0]["cites"]) == 1 and a["points"][0]["cites"][0]["page"]
    assert a["searched"] and all(s.startswith("Earnings call") for s in a["searched"])  # annual report was unreachable
