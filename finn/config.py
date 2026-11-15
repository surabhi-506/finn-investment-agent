"""Static configuration. Everything an operator may want to change lives here or in env vars."""
from __future__ import annotations
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Minimal .env loader (no dependency): KEY=value lines, existing environment wins.
_env = ROOT / ".env"
if _env.exists():
    for _line in _env.read_text(encoding="utf-8-sig").splitlines():
        if "=" in _line and not _line.lstrip().startswith("#"):
            _k, _v = _line.split("=", 1)
            os.environ.setdefault(_k.strip(), _v.strip().strip('"').strip("'"))
DATA = Path(os.environ.get("FINN_DATA_DIR", ROOT / "data"))
CACHE = DATA / "cache"
SNAPSHOT = DATA / "snapshot.json"
DEMO_DIR = ROOT / "data" / "demo"
LEDGER = DATA / "llm_ledger.jsonl"

# Demo portfolio. bse is the BSE scrip code used by the announcements connector.
# `financial` marks lenders, where EBITDA is not a meaningful measure.
PORTFOLIO = [
    {"symbol": "RELIANCE", "name": "Reliance Industries", "sector": "Energy & retail", "bse": "500325"},
    {"symbol": "HDFCBANK", "name": "HDFC Bank", "sector": "Banks", "bse": "500180", "financial": True},
    {"symbol": "ICICIBANK", "name": "ICICI Bank", "sector": "Banks", "bse": "532174", "financial": True},
    {"symbol": "SBIN", "name": "State Bank of India", "sector": "Banks", "bse": "500112", "financial": True},
    {"symbol": "INFY", "name": "Infosys", "sector": "IT services", "bse": "500209"},
    {"symbol": "TCS", "name": "Tata Consultancy Services", "sector": "IT services", "bse": "532540"},
    {"symbol": "LT", "name": "Larsen & Toubro", "sector": "Engineering", "bse": "500510"},
    {"symbol": "BHARTIARTL", "name": "Bharti Airtel", "sector": "Telecom", "bse": "532454"},
    {"symbol": "SUNPHARMA", "name": "Sun Pharmaceutical", "sector": "Pharma", "bse": "524715"},
    {"symbol": "TITAN", "name": "Titan Company", "sector": "Consumer", "bse": "500114"},
    {"symbol": "MARUTI", "name": "Maruti Suzuki", "sector": "Autos", "bse": "532500"},
    {"symbol": "NTPC", "name": "NTPC", "sector": "Power", "bse": "532555"},
    {"symbol": "ONGC", "name": "ONGC", "sector": "Oil & gas", "bse": "500312"},
    {"symbol": "ITC", "name": "ITC", "sector": "Consumer", "bse": "500875"},
    {"symbol": "HINDUNILVR", "name": "Hindustan Unilever", "sector": "Consumer", "bse": "500696"},
    {"symbol": "ULTRACEMCO", "name": "UltraTech Cement", "sector": "Cement", "bse": "532538"},
    {"symbol": "ASIANPAINT", "name": "Asian Paints", "sector": "Consumer", "bse": "500820"},
    {"symbol": "POWERGRID", "name": "Power Grid Corporation", "sector": "Power", "bse": "532898"},
]

# Suggested tickers for the research demo. Research itself accepts any Screener-listed symbol.
RESEARCH_SUGGESTIONS = ["TRENT", "POLYCAB", "PERSISTENT", "DIVISLAB"]

DEFAULT_ALERTS = {"price_pct": 3.0, "volume_multiple": 2.0, "lookback": 20}

# Model routing. Names are env-configurable because free-tier line-ups change;
# llm.py falls back to whatever flash-lite / flash model the key can see.
MODEL_BULK = os.environ.get("FINN_MODEL_BULK", "gemini-2.5-flash-lite")
MODEL_REASON = os.environ.get("FINN_MODEL_REASON", "gemini-2.5-flash")
GEMINI_KEY = os.environ.get("GEMINI_API_KEY", "")

# Optional: price per million tokens, "in,out", to turn token counts into money in the usage panel.
PRICE_BULK = os.environ.get("FINN_PRICE_BULK", "")
PRICE_REASON = os.environ.get("FINN_PRICE_REASON", "")

USER_AGENT = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")


def by_symbol(symbol: str) -> dict | None:
    s = symbol.upper()
    return next((c for c in PORTFOLIO if c["symbol"] == s), None)
