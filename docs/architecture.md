# Architecture

```
                 laptop or scheduled job                         one web process
  ┌────────────────────────────────────────────┐      ┌─────────────────────────────────┐
  │ python -m finn.refresh                     │      │ FastAPI (finn/app.py)           │
  │   Yahoo prices ─┐                          │      │   /api/briefing  window + rules │
  │   BSE filings  ─┼─ classify ─ enrich ──────┼──►   │   /api/watch     alert engine   │
  │   Screener     ─┘   (rules)   (bulk model) │ snapshot.json                          │
  └────────────────────────────────────────────┘      │   /api/research/SYM   live      │
                                                      │     Screener tables ─ numbers   │
            data/cache/  (documents, model answers) ◄─┤     transcripts, AR ─ model     │
                                                      │   /  static web/ (no build)     │
                                                      └─────────────────────────────────┘
```

## Decisions

**Push is precomputed, Pull is live.** The Briefing reads a snapshot built by `finn.refresh`.
Exchange sites often refuse cloud IPs, so a demo that fetched BSE at request time could fail in
front of a reviewer. Research must work on a ticker nobody picked, so it runs live and caches.

**Rules before models.** Triage is a readable, ordered rule list (`classify.py`). It is free,
instant, and each decision carries a reason the investor can read. The model is only asked to
read documents that have already been judged worth reading.

**The model reads; code computes.** Extraction returns raw figures. Units, EBITDA, growth rates,
margins, CAGR and ratios are computed and unit tested in Python.

**Grounding is enforced, not requested.** Prompts ask for verbatim quotes with page numbers; then
`docs.find_quote` checks each quote against the page text (exact, then 85% of five-word shingles).
Failures are dropped and counted in the UI. Evidence ids on bull and bear points are validated
the same way. A named person must appear in the filing text.

**Two model tiers.** `bulk` for long-input, low-reasoning work; `reason` for judgment. Model names
are environment variables, and if a name has been retired the client lists the models the key can
see and picks the newest of the right class.

**BM25, not embeddings.** A company's corpus is five transcripts and one annual report, and
questions share vocabulary with the text. BM25 needs no model call and no store.

**No frontend build.** Three views in plain JavaScript and one stylesheet. Fewer moving parts to
break before a deadline, and the page is small on a phone connection.

**Settings in the browser.** Thresholds and muted categories are stored in localStorage and sent
with each request; the alert maths runs on the server so it is the same code the tests cover.

## Data shapes

A filing after classification and enrichment:

```json
{"id": "...", "symbol": "TITAN", "company": "Titan Company", "dt": "2026-11-13T13:40",
 "title": "...", "pdf_url": "...", "category": "results", "label": "Results", "tier": "high",
 "rule": "Quarterly or annual results",
 "what": "...", "why": "...", "why_source": "filing | rule | figures",
 "results": {"basis": "consolidated", "source": "filing | screener", "rows": [...]},
 "person": {...}, "amount_cr": 1850.0, "order_share_pct": 11.6}
```

`snapshot.json` holds companies, 6 months of daily prices, 30 days of filings, and a per-source
status block listing every company a source failed for.

## What I would build next

1. A scheduled refresh with push notifications (Telegram or web push) for high-attention items.
2. "What they stopped talking about": topics that fade from one call to the next.
3. Learning from the investor: muting and tracking as signals to re-rank filings.
4. Parsing statements straight from annual report PDFs, to drop the dependency on Screener.
5. Embedding retrieval once the corpus spans many companies.
