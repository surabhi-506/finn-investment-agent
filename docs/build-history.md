# AI build history

This is a written index of how FINN was built with AI tools. It is a companion to the actual
conversation, not a replacement for it: the full transcript should be shared from the chat itself
(Share button in claude.ai) and that link added to the covering email.

## Tool used

| Tool | Used for |
|---|---|
| Claude (claude.ai chat with a code workspace), model Claude Fable 5.2 | Understanding the brief, research on data sources, product ideas, and building, testing and documenting the whole repository |

No other coding agent or LLM was used for the build. The app itself calls Gemini at run time.

## How the conversation went

1. **Understanding the brief.** I asked for the task in plain words, whether stock-market
   knowledge was needed, and what "build an app and deploy it" meant in practice.
2. **Research.** Claude searched for workable data routes and reported: BSE over NSE for filings
   (NSE blocks scripted access), Screener as the door to transcripts and annual reports, Gemini
   flash models on the free tier, and that one results PDF already carries all three periods.
3. **Ideas.** A menu of features with effort ratings. The ones kept: unexplained-move detector,
   story threads, order materiality, Promise Ledger with a kept/missed score, tracking open
   commitments, a usage meter.
4. **Master prompt.** I wrote a long build specification (product direction, integrity rules,
   deliverables) and asked Claude to execute it end to end.
5. **Build.** In one session Claude wrote the backend, frontend, tests and docs in this repo.

## Engineering decisions made during the build

* Checked the workspace first and found that Yahoo, BSE, NSE, Screener, Gemini and Vercel were
  all unreachable from it, and that the GitHub token was invalid. Decision: say so immediately,
  build against documented response shapes, ship a clearly labelled fictional dataset for UI work,
  and add `python -m finn.doctor` so the live connectors can be verified in one command.
* FastAPI plus a no-build static frontend instead of Next.js: one process, one deploy, Python end
  to end for the data work.
* Precompute Push into a snapshot; keep Pull live with a disk cache.
* Rule-based triage with a visible reason per filing; models only on filings already judged
  worth reading.
* Model extracts figures, Python computes growth and EBITDA; EBITDA omitted for lenders.
* Quotes verified against page text; ungrounded statements dropped and counted in the UI.
* BM25 retrieval instead of embeddings.
* Demo data uses invented company names and DEMO-prefixed symbols so nothing can be mistaken for
  a real filing or price.

## Model routing and cost

* bulk tier: results table extraction (only the P&L pages are sent), filing summaries, promise
  extraction per transcript.
* reason tier: one assessment call per Promise Ledger, bull vs bear, questions.
* Every response cached by prompt hash; usage logged to `data/llm_ledger.jsonl` and shown in the app.

## Bugs found by testing during the build

| Found by | Bug | Fix |
|---|---|---|
| Unit test | Retrieval crashed on documents without a URL | Tolerate a missing URL |
| Screenshot review | Chart labels clipped; balance sheet table overflowed at 390px; tag column squeezed text | New chart geometry; shorter labels; tags moved onto their own line |
| Browser walk-through | Evidence sheet showed a blank title because a spread overwrote the citation type | Fixed property order |
| Browser walk-through | Unknown ticker took many seconds to fail because 404s were retried | Retry only transient errors |
| Faked pipeline test | With no model key, refresh still downloaded filings it could not analyse | Skip enrichment downloads without a key |
| Demo data review | A filing published after market close was treated as explaining that day's move | Explanation window now ends at 15:30 |

## Verification actually run

* `pytest`: 76 passed (classification, alert maths, results maths, parsers, grounding, API on
  demo data, and the live code paths end to end with network and model replaced by fakes).
* `python tests/e2e.py`: passed at 390px and 1280px on the demo dataset (window selector, routine
  fold, thresholds persisting, muting, search, ledger, evidence sheet, tracking, unknown ticker).
* `ruff check`: clean.
* **Not run:** anything against the live Yahoo, BSE, Screener or Gemini services, and no
  deployment. Both were blocked in the build environment.

## Later sessions

Add entries here for anything done after this point (fixes after the first live `finn.doctor`
run, deployment), with the share link for each conversation.
