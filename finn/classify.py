"""Transparent, rule-based triage of exchange filings. No model involved.

Each rule is (category, label, tier, pattern, reason). The first match wins, so the order is
the policy: noise filters first, then the things an investor acts on, then the middle ground.
The reason string is shown in the app so the investor can see why a filing landed where it did.
"""
from __future__ import annotations
import re
from datetime import date

HIGH, WATCH, ROUTINE = "high", "watch", "routine"

SENIOR = (r"managing director|\bmd\b|chief executive|\bceo\b|\bcfo\b|chief financial|chairman|"
          r"chairperson|whole[- ]?time director|executive director|statutory auditor|\bkmp\b|"
          r"key managerial")

_TOP = r"managing director|chief executive|\bceo\b|\bcfo\b|chief financial|chairman|chairperson|auditor"

RULES: list[tuple[str, str, str, str, str]] = [
    # --- noise that happens to contain trigger words -------------------------------------
    ("admin", "Trading window", ROUTINE, r"trading window", "Standard pre-results trading window notice"),
    ("admin", "Newspaper notice", ROUTINE, r"newspaper (publication|advertisement)|copy of newspaper", "Statutory newspaper notice"),
    ("admin", "Share certificates", ROUTINE, r"(loss|duplicate) (of )?share certificate|issue of duplicate", "Share certificate housekeeping"),
    ("admin", "Compliance certificate", ROUTINE, r"regulation 74\s*\(5\)|reg\.? ?74|compliance certificate|regulation 40\s*\(9\)|regulation 7\s*\(3\)|investor complaints|corporate governance report", "Periodic compliance filing"),
    ("admin", "Employee stock options", ROUTINE, r"\besop|\besos\b|employee stock|grant of (stock )?options|allotment of .*equity shares.*(scheme|plan)", "Employee stock option housekeeping"),
    ("admin", "Investor meeting schedule", ROUTINE, r"(analyst|investor|institutional).{0,40}(meet|call|conference).{0,40}(intimation|schedule)|schedule of (analyst|investor)|intimation of (analyst|investor)", "Schedule of investor meetings, no new information"),
    ("admin", "Call recording", ROUTINE, r"audio|video recording|webcast", "Recording link for a call"),
    ("admin", "Shareholder meeting", ROUTINE, r"postal ballot|scrutini[sz]er|voting results|\bagm\b|\begm\b|annual general meeting|notice of .*meeting of (shareholders|members)", "Shareholder meeting procedure"),
    ("material", "Earnings call transcript", WATCH, r"transcript", "Transcript of the earnings call; feeds research"),
    ("material", "Investor presentation", WATCH, r"investor presentation|presentation", "Management's presentation to investors"),
    ("calendar", "Board meeting date", WATCH, r"board meeting intimation|intimation (of|for|regarding) .*board meeting|notice of board meeting|prior intimation", "Sets the date for results or another board decision"),
    # --- disclosures about holdings, before M&A so 'acquisition of shares' does not misfire -
    ("holding", "Insider or promoter dealing", WATCH, r"regulation 29|reg\.? ?29|\bsast\b|insider trading|regulation 7\s*\(2\)|pledge|encumbrance|substantial acquisition of shares", "Insider, promoter or large-holder dealing disclosure"),
    ("holding", "Shareholding pattern", WATCH, r"shareholding pattern", "Quarterly ownership snapshot"),
    # --- what an investor acts on ----------------------------------------------------------
    ("results", "Results", HIGH, r"financial results?|unaudited .*results|audited .*results|quarterly results|results for the (quarter|half|year)", "Quarterly or annual results"),
    ("mna", "M&A", HIGH, r"acquisition|to acquire|acquires|amalgamation|merger|demerger|scheme of arrangement|slump sale|divest|disinvest|sale of (stake|undertaking|subsidiary|business)|joint venture|open offer|strategic (investment|stake)", "Changes what the company owns"),
    ("management", "Leadership change", HIGH, rf"(resign|appoint|cessation|retire|step(s|ping)? down|change in).{{0,120}}({SENIOR})|({SENIOR}).{{0,120}}(resign|appoint|cessation|retire|step(s|ping)? down)", "Change at CEO, CFO, chair, board-executive or auditor level"),
    ("management", "Board or management change", WATCH, r"resignation|appointment|cessation|change in director|change in management|senior management", "Change below the top executive level"),
    ("orders", "Large order", HIGH, r"(large|major|mega|significant|ultra).{0,30}(order|contract)", "Order flagged by the company as large"),
    ("orders", "Order or contract", WATCH, r"award of (order|contract)|receipt of (order|contract)|bagging|\bbags\b|wins? .*order|letter of (award|intent|acceptance)|work order|purchase order|new order|order (win|inflow)", "New order; raised to high attention when its value is 1% or more of trailing revenue"),
    ("capital", "Fundraising or buyback", HIGH, r"\bqip\b|qualified institutions? placement|preferential (issue|allotment)|rights issue|raising of funds|fund ?rais|buy[- ]?back|issue of (ncd|debentures|bonds)|non[- ]convertible debentures", "Changes the share count or the balance sheet"),
    ("capex", "Capacity or capex", HIGH, r"capacity (expansion|addition)|capex|capital expenditure|new (plant|facility|unit)|greenfield|brownfield|commission(ed|ing)|commencement of commercial production", "Capital committed to future capacity"),
    ("regulatory", "Regulatory or legal", HIGH, r"usfda|form 483|warning letter|sebi (order|notice)|\bnclt\b|\bcci\b|search (and|&) seizure|show cause|insolvency|fraud|default (on|in) ", "Regulatory or legal development that can change the thesis"),
    ("regulatory", "Tax or penalty order", WATCH, r"penalt|\bgst\b|income tax|tax demand|demand order|\bfine\b|litigation|arbitration|dispute", "Tax or penalty order; usually small against profit, check the amount"),
    ("rating", "Rating downgrade", HIGH, r"rating.{0,40}downgrad|downgrad.{0,40}rating", "Credit rating cut"),
    ("rating", "Credit rating", WATCH, r"credit rating|rating (action|rationale|update)", "Credit rating action"),
    ("payout", "Dividend or share action", WATCH, r"dividend|bonus (issue|shares)|stock split|sub[- ]?division|record date|book closure", "Shareholder payout or share action"),
    ("material", "Annual report", WATCH, r"annual report|business responsibility|\bbrsr\b", "Annual report published"),
    ("update", "Company update", WATCH, r"press release|media release|update on|business update|monthly (business|sales|production)", "Company-issued update"),
]
_COMPILED = [(c, lab, t, re.compile(p, re.I), r) for c, lab, t, p, r in RULES]

# Categories an investor can mute in settings.
ALERTABLE = {"results": "Results", "management": "Leadership changes", "mna": "M&A",
             "orders": "Orders and contracts", "capital": "Fundraising and buybacks",
             "capex": "Capacity and capex", "regulatory": "Regulatory and legal"}

ORDER_MATERIALITY_PCT = 1.0


def classify(filing: dict, financial: bool = False) -> dict:
    text = " | ".join(filter(None, [filing.get("title"), filing.get("bse_subcategory"),
                                    filing.get("bse_category")]))
    if (filing.get("bse_category") or "").strip().lower() == "result" and not re.search(
            r"trading window|intimation|newspaper", text, re.I):
        return {"category": "results", "label": "Results", "tier": HIGH,
                "rule": "Filed under BSE's Result category"}
    for cat, label, tier, rx, reason in _COMPILED:
        if rx.search(text):
            if financial and cat == "capital" and re.search(r"ncd|debenture|bond", text, re.I):
                return {"category": cat, "label": "Debt issue", "tier": WATCH,
                        "rule": "Debt issuance is ordinary funding for a lender"}
            if (cat == "management" and tier == HIGH
                    and re.search(r"independent|non[- ]?executive", text, re.I)
                    and not re.search(_TOP, text, re.I)):
                return {"category": cat, "label": "Board change", "tier": WATCH,
                        "rule": "Change among independent or non-executive directors"}
            return {"category": cat, "label": label, "tier": tier, "rule": reason}
    return {"category": "other", "label": "Unclassified", "tier": WATCH,
            "rule": "No rule matched; shown rather than hidden so nothing material is buried"}


def promote_order(cls: dict, amount_cr: float | None, ttm_revenue_cr: float | None) -> dict:
    """Materiality test for orders: value as a share of trailing twelve-month revenue."""
    if cls["category"] != "orders" or not amount_cr or not ttm_revenue_cr or ttm_revenue_cr <= 0:
        return cls
    share = amount_cr / ttm_revenue_cr * 100
    out = dict(cls)
    out["order_share_pct"] = round(share, 1)
    if share >= ORDER_MATERIALITY_PCT:
        out.update(tier=HIGH, label="Large order",
                   rule=f"Order value is {share:.1f}% of trailing revenue (threshold {ORDER_MATERIALITY_PCT:.0f}%)")
    else:
        out["rule"] = f"Order value is {share:.1f}% of trailing revenue, below the {ORDER_MATERIALITY_PCT:.0f}% threshold"
    return out


_MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], start=1)}


def find_date(text: str) -> date | None:
    """First explicit calendar date in a filing headline, e.g. the board meeting date."""
    t = text or ""
    m = re.search(r"(\d{1,2})(?:st|nd|rd|th)?[\s,]+([A-Za-z]{3})[a-z]*[\s,]+(20\d\d)", t)
    if m and m.group(2).lower() in _MONTHS:
        return _safe(int(m.group(3)), _MONTHS[m.group(2).lower()], int(m.group(1)))
    m = re.search(r"([A-Za-z]{3})[a-z]*\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(20\d\d)", t)
    if m and m.group(1).lower() in _MONTHS:
        return _safe(int(m.group(3)), _MONTHS[m.group(1).lower()], int(m.group(2)))
    m = re.search(r"\b(\d{1,2})[/\-.](\d{1,2})[/\-.](20\d\d)\b", t)
    if m:
        return _safe(int(m.group(3)), int(m.group(2)), int(m.group(1)))
    return None


def _safe(y: int, mo: int, d: int) -> date | None:
    try:
        return date(y, mo, d)
    except ValueError:
        return None
