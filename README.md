# FINN

**Less noise. Better decisions.** A mobile-first investment agent for someone who follows 15 to 20
listed Indian companies and does not have time to read every filing.

Built for the ENAM AI Engineer Build Challenge (2027).

| Briefing | Watch | Promise Ledger |
|---|---|---|
| ![Briefing](docs/screens/briefing.png) | ![Watch](docs/screens/watch.png) | ![Promise Ledger](docs/screens/ledger.png) |

*Screenshots show the bundled illustrative dataset: fictional companies, invented figures.*

## What it does

**Push: the Briefing.** For a window you choose (24 hours by default), every exchange filing
across the portfolio is triaged into high attention, worth watching, or routine. The first screen
says how many things need you and shows the rest as a strip of ticks, so the filtering itself is
visible. Routine filings are folded away, never deleted.

* **Results** are read from the actual filing: Revenue, EBITDA, PBT, PAT against the previous
  quarter and the same quarter last year. The model reads the table; Python does the arithmetic.
* **Leadership changes** show the incoming person's background as disclosed in the filing.
* **Orders** are sized against trailing revenue; 1% or more becomes high attention.
* **Story threads** fold the three or four filings a company makes about one event into one card.
* **Unusual moves**: price beyond ±X% or volume above N× its average, with thresholds you set.
  Each move is checked against filings made before the close. If nothing explains it, FINN says so.

**Pull: Research.** Type any NSE symbol. FINN builds a workspace from the company's reported
financials, annual reports and earnings-call transcripts, and nothing else.

* **Promise Ledger**: what management explicitly promised on the last five calls, checked against
  what was then reported. Each promise carries the verbatim quote, the page, and a verdict.
* Snapshot, multi-year trajectory, balance sheet, cash quality: tables and charts with short
  readings computed from the numbers.
* Business summary, bull vs bear, and free questions, each tied to cited passages.

## Why you can trust what it shows

* Every quote a model returns is searched for in the source page before display. Quotes that are
  not there are dropped and counted (`finn/docs.py: find_quote`).
* Every bull or bear point must cite evidence that exists; points that do not are dropped.
* Figures are tagged reported or calculated. Interpretation is labelled as FINN's reading.
* Growth rates and ratios are computed in code, never by a model.
* When a source fails, the snapshot records it and the app shows a banner. Nothing is filled in.

## Run it

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env            # add GEMINI_API_KEY (free at aistudio.google.com); optional

python -m finn.doctor           # live check of Yahoo, Screener, BSE, transcripts and the model
python -m finn.refresh          # builds data/snapshot.json for the portfolio (last 30 days)
uvicorn finn.app:app --port 8000
```

Open http://localhost:8000 on a phone or a narrow browser window.

Without `data/snapshot.json` the app serves the illustrative dataset in `data/demo/` under a clear
banner. Without a model key, triage, alerts and financial tables work; document analysis says it
is off.

| Command | What it does |
|---|---|
| `python -m finn.refresh --days 10 --no-llm` | Refresh with rules only |
| `python -m finn.doctor TRENT` | Check every connector against one symbol |
| `pytest` | 76 unit, API and pipeline tests (no network needed) |
| `python tests/e2e.py http://localhost:8000` | Browser walk-through at 390px and 1280px (demo data) |
| `python scripts/make_demo.py` | Rebuild the illustrative dataset |
| `ruff check finn tests scripts` | Lint |

## Deploy

The app is one Python process serving the API and static files.

* **Render**: New > Web Service > connect the repo. `render.yaml` supplies the commands. Add
  `GEMINI_API_KEY` under Environment.
* **Anything with Docker** (Hugging Face Spaces, Fly, Railway): the `Dockerfile` is ready. On
  Spaces set `PORT=7860`.

Run `python -m finn.refresh` locally and commit `data/snapshot.json` before deploying. The Briefing
then never depends on a cloud host being able to reach BSE or Yahoo. Research runs live on the
host and caches every document and model answer on disk.

## Cost

Rules do the triage for free. The model is used in two tiers (`finn/llm.py`):

| Tier | Used for | Calls |
|---|---|---|
| bulk (flash-lite class) | Reading a results table, one-line summaries, pulling promises out of a transcript | One per high-attention filing; one per transcript |
| reason (flash class) | Judging promises against outcomes, bull vs bear, answering questions | One per company view, one per question |

Only the pages that hold the P&L are sent for a results filing. Every answer is cached by content,
so a document is paid for once. The Watch screen shows tokens used and calls served from cache.
Retrieval is BM25 rather than embeddings: no model call, no vector store, and enough for a handful
of documents per company.

## Layout

```
finn/
  sources/      prices.py (Yahoo), bse.py (announcements), screener.py (financials + document links)
  classify.py   triage rules, order materiality, date parsing
  alerts.py     price and volume alert engine, move explanation
  results.py    results extraction, EBITDA derivation, QoQ and YoY
  enrich.py     what happened / why it matters / person background
  briefing.py   threads and window assembly
  research.py   workspace numbers, Promise Ledger, business, bull vs bear, ask
  retrieval.py  BM25 over page-tagged chunks
  docs.py       document download, per-page text, quote grounding
  llm.py        Gemini client, two tiers, cache, usage ledger
  refresh.py    builds the portfolio snapshot     doctor.py  live connector check
  app.py        FastAPI: API + static frontend
web/            index.html, styles.css, app.js (no build step)
tests/          unit, API, faked end-to-end pipeline, browser walk-through
docs/           architecture.md, data-sources.md, build-history.md
```

## Known limitations

* **The live connectors were written and tested against recorded response shapes, not against the
  live sites**, because the build environment had no access to them. `python -m finn.doctor` is the
  first thing to run; see `docs/data-sources.md` for what to check if a line fails.
* Alerts are end of day and evaluated on refresh. There is no real-time push notification.
* Financial tables come from Screener's standardisation of company filings, not from parsing the
  statements in each annual report.
* The Promise Ledger can only check promises against numbers in the reported tables or against
  later calls. Promises about things like realisation per unit are marked as not checkable.
* Annual reports are read up to page 220, and scanned transcripts with no text layer are skipped.
* Background on executives comes from the filing only; there is no external profile lookup.
* Alert settings live in the browser (no accounts).
