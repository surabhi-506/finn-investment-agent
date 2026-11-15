# Data sources

| Need | Source | Module | Notes |
|---|---|---|---|
| End-of-day price and volume | Yahoo Finance chart endpoint, then `yfinance`, `.NS` then `.BO` | `finn/sources/prices.py` | 6 months daily, cached 6 hours |
| Corporate announcements | BSE announcements JSON feed (the one behind bseindia.com) | `finn/sources/bse.py` | Per scrip code, paginated; PDF link per filing |
| Reported financials | Screener.in company page | `finn/sources/screener.py` | Quarterly, P&L, balance sheet, cash flow, ratios |
| Annual reports, call transcripts | Links on the Screener page (they point to BSE or the company site) | `finn/docs.py` | Downloaded once, text kept per page |

## Why BSE and not NSE

NSE's API sits behind short-lived cookies and refuses most server IPs. Large caps file the same
disclosures on both exchanges, and BSE's feed returns its own category labels, which gives the
classifier a head start. The connector is one module; an NSE connector returning the same record
shape could be added beside it.

## Status of each connector

These were written from the known shape of each source and tested against recorded-shape
fixtures and fakes (`tests/test_core.py`, `tests/test_pipeline.py`). The environment the code was
written in could not reach any of these sites, so **none has been run against the live service
yet**. Run:

```bash
python -m finn.doctor          # or: python -m finn.doctor TRENT
```

If a line fails:

* **Prices**: Yahoo sometimes rate limits. Wait and retry; the `yfinance` fallback is automatic.
* **Announcements (BSE)**: a 403 usually means the `Referer` header or the IP is being refused.
  Try from a home connection. If the JSON keys have changed, `bse.normalise` is the one place
  to adjust (`NEWSSUB`, `HEADLINE`, `NEWS_DT`, `CATEGORYNAME`, `ATTACHMENTNAME`).
* **Fundamentals (Screener)**: if tables come back empty, the page markup has moved. The parser
  looks for `section#quarters`, `#profit-loss`, `#balance-sheet`, `#cash-flow`, `#ratios`, each
  with one `table`, and for lists under the headings "Annual reports" and "Concalls". The fixture
  `tests/fixtures/screener_demo.html` shows the structure it expects.
* **Model**: check the key. Model names are discovered automatically if the defaults are retired.

## Integrity rules in code

* A failed source is recorded per company in `snapshot.status` and shown as a banner.
* If every source fails, `finn.refresh` writes nothing and exits non-zero.
* Results from Screener are used only when its latest column is the quarter the filing reports.
* Consolidated figures are preferred and the basis is displayed; the two are never mixed.
* `data/demo/` is fictional. The app labels it on every screen, and its "documents" have no links.

## Terms of use

These are public pages fetched at low volume with caching, for a prototype. A production system
should license exchange data or use an official feed.
