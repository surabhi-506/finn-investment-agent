"""Primary-document store: download once, extract text per page, keep page numbers for citations."""
from __future__ import annotations
import io
import re
from bs4 import BeautifulSoup
from . import util

MAX_BYTES = 60 * 1024 * 1024


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip()


def pdf_pages(raw: bytes, max_pages: int | None = None) -> list[dict]:
    from pypdf import PdfReader
    reader = PdfReader(io.BytesIO(raw))
    pages = []
    for i, p in enumerate(reader.pages, start=1):
        if max_pages and i > max_pages:
            break
        try:
            txt = norm(p.extract_text() or "")
        except Exception:  # noqa: BLE001 - one unreadable page should not sink the document
            txt = ""
        pages.append({"page": i, "text": txt})
    return pages


def fetch_bytes(url: str) -> bytes:
    k = util.key("raw", url)
    p = util.cache_path("raw", k, "bin")
    if p.exists():
        return p.read_bytes()
    r = util.http_get(url, headers={"Referer": "https://www.bseindia.com/"}, timeout=60)
    if len(r.content) > MAX_BYTES:
        raise RuntimeError("document too large")
    p.write_bytes(r.content)
    return r.content


def get(url: str, alt_url: str | None = None, max_pages: int | None = None) -> dict:
    """{url, kind, pages:[{page,text}], chars}. Cached forever: filings do not change."""
    k = util.key("doc", url)
    hit = util.cache_get("docs", k)
    if hit:
        return hit
    try:
        raw = fetch_bytes(url)
    except Exception:
        if not alt_url:
            raise
        raw = fetch_bytes(alt_url)
    if raw[:5] == b"%PDF-" or url.lower().split("?")[0].endswith(".pdf"):
        kind, pages = "pdf", pdf_pages(raw, max_pages)
    else:
        soup = BeautifulSoup(raw, "html.parser")
        for t in soup(["script", "style", "nav", "footer"]):
            t.decompose()
        kind, pages = "html", [{"page": 1, "text": norm(soup.get_text(" "))}]
    doc = {"url": url, "kind": kind, "pages": pages, "chars": sum(len(p["text"]) for p in pages)}
    util.cache_put("docs", k, doc)
    return doc


def is_scanned(doc: dict) -> bool:
    """True when a PDF has pages but almost no extractable text (image-only filing)."""
    return doc["kind"] == "pdf" and bool(doc["pages"]) and doc["chars"] < 40 * len(doc["pages"])


def find_quote(doc: dict, quote: str, page_hint: int | None = None) -> int | None:
    """Grounding check. Returns the page that contains the quote, else None.

    Exact match on normalised lower-case text first. Failing that, a tolerant match: at least
    85% of the quote's 5-word shingles must appear on one page. That absorbs PDF line-break
    and punctuation noise but rejects paraphrase and invented quotes.
    """
    q = norm(quote).lower().strip("\"'“”‘’ ")
    if len(q) < 12:
        return None
    order = sorted(doc["pages"], key=lambda p: 0 if p["page"] == page_hint else 1)
    for p in order:
        if q in p["text"].lower():
            return p["page"]
    words = re.findall(r"[a-z0-9%.]+", q)
    if len(words) < 6:
        return None
    shingles = [" ".join(words[i:i + 5]) for i in range(len(words) - 4)]
    for p in order:
        flat = " ".join(re.findall(r"[a-z0-9%.]+", p["text"].lower()))
        hits = sum(1 for s in shingles if s in flat)
        if hits / len(shingles) >= 0.85:
            return p["page"]
    return None
