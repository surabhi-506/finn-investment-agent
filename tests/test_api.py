"""API tests against the bundled illustrative dataset (no network, no model)."""
import pytest
from fastapi.testclient import TestClient
from finn import app as finn_app, config


@pytest.fixture()
def client(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "SNAPSHOT", tmp_path / "absent.json")  # force the demo dataset
    monkeypatch.setattr(config, "GEMINI_KEY", "")
    return TestClient(finn_app.app)


def test_status_reports_demo_mode(client):
    s = client.get("/api/status").json()
    assert s["mode"] == "demo" and len(s["companies"]) == 8 and s["llm"] is False


def test_briefing_default_window(client):
    b = client.get("/api/briefing").json()
    k = b["counts"]
    assert k["high"] == 3 and k["filings"] == k["high"] + k["watch"] + k["routine"] + sum(len(i["related"]) for i in b["high"]) + 1
    res = next(i for i in b["high"] if i.get("results"))
    assert res["results"]["rows"][0]["yoy_pct"] == 10.5 and len(res["related"]) == 1
    assert any(m["explained_by"] is None for m in b["moves"])
    assert b["upcoming"][0]["date"] == "2026-11-20"


def test_briefing_windows_and_validation(client):
    wide = client.get("/api/briefing?hours=168").json()
    assert wide["counts"]["filings"] > client.get("/api/briefing?hours=24").json()["counts"]["filings"]
    custom = client.get("/api/briefing?start=2026-11-09&end=2026-11-10").json()
    assert {i["symbol"] for i in custom["high"]} == {"DEMOTECH", "DEMOBANK"}
    assert client.get("/api/briefing?start=2026-11-12&end=2026-11-01").status_code == 400
    assert client.get("/api/briefing?start=nope&end=2026-11-01").status_code == 400


def test_thresholds_change_alerts(client):
    loose = client.get("/api/watch?price=2&vol=1.5").json()
    tight = client.get("/api/watch?price=6&vol=5").json()
    assert len(loose["events"]) > len(tight["events"]) >= 1
    assert len(loose["table"]) == 8 and loose["settings"]["lookback"] == 20


def test_mute_moves_category_out_of_high(client):
    b = client.get("/api/briefing?mute=results,orders").json()
    assert {i["category"] for i in b["high"]} == {"management"}


def test_research_demo_and_honest_gaps(client):
    w = client.get("/api/research/DEMOCEM").json()
    assert w["name"] == "Kaveri Cement Ltd" and w["snapshot"][0]["value"] == 10180
    led = client.get("/api/research/DEMOCEM/ledger").json()
    assert led["score"]["assessable"] == 4 and all(i["quote"] and i["page"] for i in led["items"])
    assert client.get("/api/research/DEMOCEM/nonsense").status_code == 404
    ask = client.post("/api/research/DEMOCEM/ask", json={"question": "What about margins?"}).json()
    assert ask["found"] is False and ask["note"]


def test_no_model_key_is_stated_not_faked(client):
    r = client.get("/api/research/SOMECO/ledger").json()
    assert r["available"] is False and r["needs_key"] is True


def test_search_local(client):
    r = client.get("/api/search?q=kaveri").json()
    assert r["results"][0]["symbol"] == "DEMOCEM"


def test_frontend_served(client):
    assert "FINN" in client.get("/").text and client.get("/app.js").status_code == 200
