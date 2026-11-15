"""One cheap model call per high-attention filing: what happened, why it matters, and, for
leadership changes, the incoming person's background as disclosed in the filing itself.

Listed companies must attach a brief profile when they appoint a director or key manager, so the
filing is a better source for a bio than scraping LinkedIn (which blocks automated access).
"""
from __future__ import annotations
import re
from . import docs, llm

PROMPT = """Summarise one Indian stock-exchange filing for a professional investor.
Use ONLY the filing text below. If the text does not state something, use null. Do not add
background knowledge about the company or its people.

Return JSON:
{"what": "what actually happened, concrete, with figures and dates if stated; max 30 words",
 "why": "why an investor might care, tied to a fact in this filing; max 28 words; null if the filing gives no basis",
 "amount_cr": value of the deal, order or fundraise in Rs crore if stated, else null,
 "person": null, or for an appointment/resignation/retirement:
   {"name": "...", "role": "role they are taking or leaving", "change": "appointed|resigned|retired|other",
    "effective": "date as written or null", "replaces": "name of predecessor or null",
    "background": "career background from the profile in the filing, max 60 words, or null",
    "prior_roles": ["previous employer or role", "..."]}}

Do not repeat the filing title as the summary. No adjectives the filing does not support.

CATEGORY: {category}
TITLE: {title}
FILING TEXT:
{text}
"""

RULE_WHY = {
    "mna": "Deal size against the balance sheet and how it is funded decide whether this matters.",
    "management": "A change at the top can shift strategy and capital allocation; check the reason and the successor.",
    "orders": "Order inflow adds revenue visibility; size against annual revenue is what counts.",
    "capital": "Changes the share count or leverage; check pricing, dilution and use of funds.",
    "capex": "Capital committed now shapes capacity and returns two to three years out.",
    "regulatory": "Regulatory outcomes can interrupt operations or cash flows; check scope and amount.",
    "rating": "A rating change moves borrowing costs and signals balance-sheet direction.",
}


def summarise(filing: dict) -> dict:
    """Returns {what, why, why_source, amount_cr, person}. Never raises: without a model or a
    readable document it falls back to the exchange's own headline text and a category rule."""
    fallback = {"what": filing.get("headline") or filing["title"],
                "why": RULE_WHY.get(filing.get("category")), "why_source": "rule",
                "amount_cr": None, "person": None}
    if not filing.get("pdf_url"):
        return fallback
    try:
        doc = docs.get(filing["pdf_url"], filing.get("pdf_url_alt"))
        text = "\n".join(p["text"] for p in doc["pages"][:4])[:10000]
        prompt = (PROMPT.replace("{category}", filing.get("label", ""))
                  .replace("{title}", filing["title"]))
        if docs.is_scanned(doc):
            raw = docs.fetch_bytes(filing["pdf_url"])
            if len(raw) > 8 * 1024 * 1024:
                return fallback
            data = llm.ask_json(prompt.replace("{text}", "(see attached PDF)"), tier="bulk",
                                purpose="summary", pdf=raw)
            text = ""
        else:
            data = llm.ask_json(prompt.replace("{text}", text), tier="bulk", purpose="summary")
    except Exception:  # noqa: BLE001
        return fallback
    person = data.get("person") if isinstance(data.get("person"), dict) else None
    if person and text and not name_in_text(person.get("name", ""), text):
        person = None  # the model named someone the filing does not mention
    amt = data.get("amount_cr")
    return {"what": (data.get("what") or fallback["what"]).strip(),
            "why": (data.get("why") or fallback["why"]),
            "why_source": "filing" if data.get("why") else "rule",
            "amount_cr": float(amt) if isinstance(amt, (int, float)) and amt > 0 else None,
            "person": person}


def name_in_text(name: str, text: str) -> bool:
    parts = [w for w in re.findall(r"[A-Za-z]{3,}", name) if w.lower() not in {"shri", "smt", "mrs", "the"}]
    low = text.lower()
    return bool(parts) and all(w.lower() in low for w in parts)
