# Covering email (draft, not sent)

**To:** assessment@enam.com
**Subject:** IIT Delhi – AI Engineer - 2027

Fill the three bracketed links before sending. Only send once `python -m finn.doctor` passes and
the deployed link opens on your phone. If you change what works or what does not, change the
"left out" paragraph to match.

---

Hello,

Here is my submission for the FINN build challenge.

**Links**
* Prototype (open on a phone): [DEPLOYED LINK]
* Repository: [GITHUB LINK]
* AI build history: [CLAUDE CONVERSATION SHARE LINK], with a written index in `docs/build-history.md`

**What I built**

FINN has two screens that matter. The Briefing opens with one sentence, for example "3 developments worth your attention", and a strip of ticks showing how many filings were set aside. Results filings come with Revenue, EBITDA, PBT and PAT against last quarter and last year. Leadership changes come with the background of the person. Price and volume alerts use thresholds the investor sets, and each move is checked against filings: when nothing explains a move, FINN says that plainly.

Research works on any NSE symbol. Its centre is the Promise Ledger: what management explicitly promised on the last five earnings calls, set against what the company then reported, with a verdict and a kept or missed score.

**Decisions I would defend**

1. Rules before models. Triage is an ordered rule list, so every filing carries a readable reason for where it landed and costs nothing to sort. Models only read documents that already passed the filter.
2. The model reads and the code computes. Figures are extracted as printed, then growth rates, EBITDA and ratios are calculated and unit tested in Python. EBITDA is left out for banks because it means little there.
3. Grounding is enforced. Every quote the model returns is searched for in the source page. Quotes that are not found are dropped, and the screen shows how many were dropped.
4. Two model tiers with a cache. A small model does extraction and a stronger one judges promises against outcomes. Every answer is cached, so a document is paid for once. The Watch screen shows tokens used.
5. BSE instead of NSE for filings, because NSE blocks scripted access. Push is precomputed into a snapshot so the demo does not depend on a cloud host reaching the exchange. Pull runs live.

**What I left out on purpose**

Real time notifications (alerts are end of day), voice, user accounts, and five of the eight research outputs as model written text. Financial tables come from Screener rather than my own parsing of annual report statements. Executive background comes only from the filing, not LinkedIn.

**Where I would take it next**

A scheduled refresh with Telegram or web push for high attention items, a view of topics management has stopped talking about from one call to the next, and re-ranking that learns from what the investor mutes and tracks.

I built this with Claude as a coding partner and the full conversation is linked above, including the points where tests caught bugs.

Thank you for the challenge.

Surabhi
B.Tech Chemical Engineering, IIT Delhi
